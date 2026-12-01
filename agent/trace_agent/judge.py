"""Judge agent: a different model with a fresh context reviews verified findings.

Its verdict is one input to the scorer, never the final grade. When it names a testable
missed alternative, the pipeline runs one extra investigator round (max 3 tool calls).
"""

from __future__ import annotations

import json
import re

from pydantic import ValidationError

from .llm import LLM
from .loop import load_prompt
from .schema import Findings, JudgeVerdict
from .tools.context import ToolContext


def run_judge(llm: LLM, ctx: ToolContext, briefing: str, findings: Findings) -> JudgeVerdict | None:
    cited = sorted({eid for h in findings.hypotheses for ev in h.evidence for eid in ev.event_ids})
    events = [ctx.store.get_event(i) for i in cited]
    evidence_lines = [f"- {e.event_id} {e.ts.isoformat()} {e.source}/{e.entity_id} {e.event_type} {e.payload}" for e in events if e]
    user = (
        f"{briefing}\n\n## Findings\n{findings.model_dump_json(indent=2)}\n\n"
        f"## Cited evidence events\n" + "\n".join(evidence_lines)
    )
    resp = llm.chat([{"role": "system", "content": load_prompt("judge")}, {"role": "user", "content": user}])
    text = resp.content or ""
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        return JudgeVerdict.model_validate(json.loads(match.group(0)))
    except (json.JSONDecodeError, ValidationError):
        return None
