"""End-to-end run for one incident."""

from __future__ import annotations

from .briefing import build_briefing
from .judge import run_judge
from .library import Library
from .llm import LLM
from .loop import investigate
from .schema import Incident, LabeledIncident, Report
from .scorer import score
from .store import Store
from .tools.context import ToolContext
from .trajectory import Trajectory
from .verifier import verify


def run_incident(
    incident: Incident,
    store: Store,
    investigator: LLM,
    *,
    judge: LLM | None = None,
    library: Library | None = None,
    history: list[LabeledIncident] | None = None,
    max_tool_calls: int = 12,
    save_dir: str | None = "runs",
) -> tuple[Report, Trajectory]:
    library = library or Library.load()
    ctx = ToolContext(store=store, incident=incident, library=library, history=history or [])
    traj = Trajectory(incident.incident_id, meta={"investigator": investigator.model, "judge": judge.model if judge else None})

    briefing = build_briefing(ctx)
    traj.log("briefing", text=briefing)

    findings = investigate(ctx, investigator, briefing, traj, max_tool_calls=max_tool_calls)
    findings, vlog = verify(findings, ctx)
    traj.log("verified", findings=findings.model_dump(mode="json"), verifier_log=vlog)

    verdict = run_judge(judge, ctx, briefing, findings) if judge else None
    traj.log("judge", verdict=verdict.model_dump() if verdict else None)
    # TODO: if verdict.missed_alternative is testable, run one extra investigator round (max 3 tool calls).

    ranking, close = score(findings, library, judge=verdict)
    report = Report(incident_id=incident.incident_id, ranking=ranking, findings=findings, judge=verdict,
                    verifier_log=vlog, close_call=close)
    traj.log("report", report=report.model_dump(mode="json"))
    if save_dir:
        traj.save(save_dir)
    return report, traj
