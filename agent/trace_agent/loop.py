"""Investigator loop: model picks tests, tools return facts, ends with submit_findings.

The loop runs over a plain JSON-serializable state dict (messages, budget counters), so a
run can pause on ask_user, be checkpointed to disk, and resume later with the user's answer.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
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

ASK_USER_SCHEMA = {
    "name": "ask_user",
    "description": "Pause the run and ask the operator one clarifying question. Allowed once per run, "
    "only when the top two hypotheses are close and one human-known fact would separate them.",
    "parameters": {
        "type": "object",
        "properties": {"question": {"type": "string"}},
        "required": ["question"],
    },
}

MAX_NUDGES = 2


class InvestigationError(RuntimeError):
    pass


@dataclass
class Paused:
    """The model asked the user a question; state resumes the loop after an answer."""

    question: str
    state: dict[str, Any]  # JSON-serializable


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
    allow_ask_user: bool = True,
) -> Findings | Paused:
    state: dict[str, Any] = {
        "messages": [
            {"role": "system", "content": load_prompt("investigator")},
            {"role": "user", "content": briefing + (f"\n\n{extra_instruction}" if extra_instruction else "")},
        ],
        "calls": 0,
        "nudges": 0,
        "asked_user": False,
        "pending_call_id": None,
    }
    return _drive(ctx, llm, state, trajectory, max_tool_calls=max_tool_calls, allow_ask_user=allow_ask_user)


def resume_investigation(
    ctx: ToolContext,
    llm: LLM,
    state: dict[str, Any],
    answer: str,
    trajectory: Trajectory,
    *,
    max_tool_calls: int = 12,
) -> Findings | Paused:
    pending = state.get("pending_call_id")
    if not pending:
        raise InvestigationError("state has no pending ask_user call to answer")
    result = ToolResult(tool="ask_user", data={"answer": answer})
    state["messages"].append(_tool_msg(pending, result))
    state["pending_call_id"] = None
    trajectory.log("ask_user_answered", answer=answer)
    return _drive(ctx, llm, state, trajectory, max_tool_calls=max_tool_calls, allow_ask_user=True)


def _drive(
    ctx: ToolContext,
    llm: LLM,
    state: dict[str, Any],
    trajectory: Trajectory,
    *,
    max_tool_calls: int,
    allow_ask_user: bool,
) -> Findings | Paused:
    messages = state["messages"]
    tools = tool_schemas() + [SUBMIT_SCHEMA] + ([ASK_USER_SCHEMA] if allow_ask_user else [])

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
            state["nudges"] += 1
            if state["nudges"] > MAX_NUDGES:
                raise InvestigationError("model stopped without calling submit_findings")
            messages.append({"role": "user", "content": "Call a tool or submit_findings."})
            continue

        ask: Any = None  # answer ask_user last, after every other call has a response
        for tc in resp.tool_calls:
            if tc.name == "submit_findings":
                try:
                    findings = Findings.model_validate({"incident_id": ctx.incident.incident_id, **tc.arguments})
                except ValidationError as exc:
                    result = ToolResult(tool=tc.name, ok=False, error=f"invalid findings: {exc.errors()[:3]}")
                    messages.append(_tool_msg(tc.id, result))
                    continue
                trajectory.log("findings_submitted", findings=findings.model_dump(mode="json"), tool_calls_used=state["calls"])
                return findings

            if tc.name == "ask_user":
                if not allow_ask_user or state["asked_user"]:
                    result = ToolResult(tool=tc.name, ok=False,
                                        error="ask_user not available; one question per run, continue with tools")
                    messages.append(_tool_msg(tc.id, result))
                else:
                    ask = tc
                continue

            if state["calls"] >= max_tool_calls:
                result = ToolResult(tool=tc.name, ok=False, error="tool budget exhausted; call submit_findings now")
            else:
                result = run_tool(tc.name, ctx, tc.arguments)
                state["calls"] += 1
            trajectory.log("tool_result", tool=tc.name, args=tc.arguments, result=result.model_dump(mode="json"))
            messages.append(_tool_msg(tc.id, result))

        if ask is not None:
            question = str(ask.arguments.get("question", "")).strip() or "(no question text)"
            state["asked_user"] = True
            state["pending_call_id"] = ask.id
            trajectory.log("ask_user", question=question)
            return Paused(question=question, state=state)


def _tool_msg(call_id: str, result: ToolResult) -> dict[str, Any]:
    return {"role": "tool", "tool_call_id": call_id, "content": result.model_dump_json()}
