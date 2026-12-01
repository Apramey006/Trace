from __future__ import annotations

from trace_agent.schema import GroundTruth, Report


def summarize(results: list[tuple[Report, GroundTruth]]) -> dict[str, float]:
    n = len(results) or 1
    top1 = sum(1 for r, t in results if r.ranking and r.ranking[0].id == t.cause_id)
    top3 = sum(1 for r, t in results if t.cause_id in [c.id for c in r.ranking[:3]])
    cited = sum(len(ev.event_ids) for r, _ in results for h in r.findings.hypotheses for ev in h.evidence)
    stripped = sum(len(r.verifier_log) for r, _ in results)
    return {
        "n": len(results),
        "top1": round(top1 / n, 3),
        "top3": round(top3 / n, 3),
        "verified_citations": cited,
        "verifier_strips_per_run": round(stripped / n, 2),
        # TODO: citation precision against the true cause, correct abstention, tokens, latency.
    }
