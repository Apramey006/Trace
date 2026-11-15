"""Baseline to beat: the same model given raw window logs, with no tools, library or verifier.

The model sees every event in the incident window as plain text and the candidate cause ids,
and returns a ranking. The gap between this and run_eval is the evidence that TRACE is not a
wrapper. This file deliberately breaks the no-raw-logs rule: it is the control condition, not
part of the product pipeline.

python -m evals.baseline --model <litellm-model-id> [--set train|holdout|all]
"""

from __future__ import annotations

import argparse
import json
import re

from trace_agent.library import Library
from trace_agent.llm import LLM, LiteLLMClient
from trace_agent.schema import Findings, RankedCause, Report
from trace_agent.sim import Scenario, benchmark

from .metrics import summarize

MAX_LINES = 600

SYSTEM = (
    "You are diagnosing a warehouse robotics incident from raw logs. "
    "Reply with JSON only: {\"ranking\": [\"<cause_id>\", ...]} listing the candidate cause ids "
    "from most to least likely."
)


def dump_raw(sc: Scenario) -> str:
    inc = sc.incident
    events = sc.store.query_events(start=inc.window_start, end=inc.window_end, limit=10_000)
    lines = [
        f"{e.ts.isoformat()} {e.source} {e.entity_id} {e.event_type} {json.dumps(e.payload, default=str)}"
        for e in events
    ]
    clipped = lines[:MAX_LINES]
    note = f"\n... {len(lines) - MAX_LINES} more lines truncated" if len(lines) > MAX_LINES else ""
    return "\n".join(clipped) + note


def run_baseline_incident(sc: Scenario, llm: LLM, library: Library) -> Report:
    inc = sc.incident
    candidates = [m.id for m in library.candidates(inc.symptom)]
    user = (
        f"Incident: symptom={inc.symptom} primary_entity={inc.primary_entity} zone={inc.zone}\n"
        f"Window: {inc.window_start.isoformat()} to {inc.window_end.isoformat()}\n"
        f"Candidate cause ids: {candidates}\n\n"
        f"Raw logs:\n{dump_raw(sc)}"
    )
    resp = llm.chat([{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}])
    ranking: list[RankedCause] = []
    match = re.search(r"\{.*\}", resp.content or "", re.DOTALL)
    if match:
        try:
            ids = json.loads(match.group(0)).get("ranking", [])
            ids = [i for i in ids if i in candidates]
            ranking = [RankedCause(id=i, score=float(len(ids) - n), label="Weak") for n, i in enumerate(ids)]
        except (json.JSONDecodeError, TypeError, AttributeError):
            pass
    return Report(
        incident_id=inc.incident_id,
        ranking=ranking,
        findings=Findings(incident_id=inc.incident_id, hypotheses=[]),
    )


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True)
    p.add_argument("--set", choices=["train", "holdout", "all"], default="train")
    args = p.parse_args()

    llm = LiteLLMClient(args.model)
    library = Library.load()
    train, holdout = benchmark()
    scenarios = {"train": train, "holdout": holdout, "all": train + holdout}[args.set]

    results = []
    for sc in scenarios:
        try:
            report = run_baseline_incident(sc, llm, library)
        except Exception as exc:
            print(f"{sc.incident.incident_id}: failed ({exc})")
            continue
        top = report.ranking[0].id if report.ranking else None
        print(f"{sc.incident.incident_id}: truth={sc.truth.cause_id} top={top}")
        results.append((report, sc.truth))

    print(json.dumps(summarize(results), indent=2))


if __name__ == "__main__":
    main()
