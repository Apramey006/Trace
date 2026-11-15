"""Investigator loop: model picks tests, tools return facts, ends with submit_findings."""

from __future__ import annotations

import json
from importlib import resources
from typing import Any

from pydantic import ValidationError

from .llm import LLM
from .schema import Findings, ToolResult
from .tools import ToolContext, run_tool, tool_schemas
from .trajectory import Trajectory

SUBMIT_SCHEMA = {
    "name": "submit_findings",
    "description": "Submit your final findings. Ends the investigation.",
    "parameters": Findings.model_json_schema(),
}

MAX_NUDGES = 2


class InvestigationError(RuntimeError):
    pass


def load_prompt(name: str) -> str:
    return resources.files("trace_agent.prompts").joinpath(f"{name}.md").read_text()


def investigate(
    ctx: ToolContext,
    llm: LLM,
    briefing: str,
    trajectory: Trajectory,
    *,
    max_tool_calls: int = 12,
    extra_instruction: str | None = None,
) -> Findings:
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": load_prompt("investigator")},
        {"role": "user", "content": briefing + (f"\n\n{extra_instruction}" if extra_instruction else "")},
    ]
    tools = tool_schemas() + [SUBMIT_SCHEMA]
    calls = nudges = 0

    while True:
        resp = llm.chat(messages, tools=tools)
        trajectory.log("model_turn", content=resp.content, tool_calls=[tc.__dict__ for tc in resp.tool_calls], usage=resp.usage)
        messages.append({
            "role": "assistant",
            "content": resp.content,
            "tool_calls": [
                {"id": tc.id, "type": "function", "function": {"name": tc.name, "arguments": json.dumps(tc.arguments)}}
                for tc in resp.tool_calls
            ] or None,
        })

        if not resp.tool_calls:
            nudges += 1
            if nudges > MAX_NUDGES:
                raise InvestigationError("model stopped without calling submit_findings")
            messages.append({"role": "user", "content": "Call a tool or submit_findings."})
            continue

        for tc in resp.tool_calls:
            if tc.name == "submit_findings":
                try:
                    findings = Findings.model_validate({"incident_id": ctx.incident.incident_id, **tc.arguments})
                except ValidationError as exc:
                    result = ToolResult(tool=tc.name, ok=False, error=f"invalid findings: {exc.errors()[:3]}")
                    messages.append(_tool_msg(tc.id, result))
                    continue
                trajectory.log("findings_submitted", findings=findings.model_dump(mode="json"), tool_calls_used=calls)
                return findings

            if calls >= max_tool_calls:
                result = ToolResult(tool=tc.name, ok=False, error="tool budget exhausted; call submit_findings now")
            else:
                result = run_tool(tc.name, ctx, tc.arguments)
                calls += 1
            trajectory.log("tool_result", tool=tc.name, args=tc.arguments, result=result.model_dump(mode="json"))
            messages.append(_tool_msg(tc.id, result))


def _tool_msg(call_id: str, result: ToolResult) -> dict[str, Any]:
    return {"role": "tool", "tool_call_id": call_id, "content": result.model_dump_json()}
