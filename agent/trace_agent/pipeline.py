"""End-to-end run for one incident, including pause/resume and the judge's extra round."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .briefing import build_briefing
from .judge import run_judge
from .library import Library
from .llm import LLM
from .loop import InvestigationError, Paused, investigate, resume_investigation
from .schema import (Findings, HypothesisStatus, Incident, JudgeVerdict, LabeledIncident,
                     RankedCause, RecommendedAction, Report)
from .scorer import score
from .store import Store
from .tools.context import ToolContext
from .trajectory import Trajectory
from .verifier import verify

EXTRA_ROUND_CALLS = 3


@dataclass
class PausedRun:
    """The investigator asked the user a question; resume with resume_incident()."""

    question: str
    checkpoint_path: Path
    trajectory: Trajectory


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
) -> tuple[Report, Trajectory] | PausedRun:
    library = library or Library.load()
    ctx = ToolContext(store=store, incident=incident, library=library, history=history or [])
    traj = Trajectory(incident.incident_id, meta={"investigator": investigator.model, "judge": judge.model if judge else None})

    briefing = build_briefing(ctx)
    traj.log("briefing", text=briefing)

    outcome = investigate(ctx, investigator, briefing, traj, max_tool_calls=max_tool_calls)
    if isinstance(outcome, Paused):
        return _checkpoint(outcome, ctx, briefing, traj, save_dir)
    return _finish(outcome, ctx, briefing, traj, investigator, judge, save_dir)


def resume_incident(
    checkpoint_path: str | Path,
    answer: str,
    store: Store,
    investigator: LLM,
    *,
    judge: LLM | None = None,
    library: Library | None = None,
    history: list[LabeledIncident] | None = None,
    max_tool_calls: int = 12,
    save_dir: str | None = "runs",
) -> tuple[Report, Trajectory] | PausedRun:
    """Continue a paused run with the user's answer. Store and models are reattached by the caller."""
    cp = json.loads(Path(checkpoint_path).read_text())
    incident = Incident.model_validate(cp["incident"])
    library = library or Library.load()
    ctx = ToolContext(store=store, incident=incident, library=library, history=history or [],
                      seen_event_ids=set(cp["seen_event_ids"]))
    traj = Trajectory(incident.incident_id, run_id=cp["run_id"], records=cp["trajectory"])
    briefing = cp["briefing"]

    outcome = resume_investigation(ctx, investigator, cp["state"], answer, traj, max_tool_calls=max_tool_calls)
    if isinstance(outcome, Paused):  # cannot happen (one question per run), but keep the contract total
        return _checkpoint(outcome, ctx, briefing, traj, save_dir)
    return _finish(outcome, ctx, briefing, traj, investigator, judge, save_dir)


def _checkpoint(paused: Paused, ctx: ToolContext, briefing: str, traj: Trajectory, save_dir: str | None) -> PausedRun:
    directory = Path(save_dir or "runs")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"checkpoint_{ctx.incident.incident_id}_{traj.run_id}.json"
    traj.log("paused", question=paused.question, checkpoint=str(path))
    path.write_text(json.dumps({
        "incident": ctx.incident.model_dump(mode="json"),
        "briefing": briefing,
        "state": paused.state,
        "question": paused.question,
        "seen_event_ids": sorted(ctx.seen_event_ids),
        "run_id": traj.run_id,
        "trajectory": traj.records,
    }, default=str, indent=2))
    return PausedRun(question=paused.question, checkpoint_path=path, trajectory=traj)


def _finish(
    findings: Findings,
    ctx: ToolContext,
    briefing: str,
    traj: Trajectory,
    investigator: LLM,
    judge: LLM | None,
    save_dir: str | None,
) -> tuple[Report, Trajectory]:
    findings, vlog = verify(findings, ctx)
    traj.log("verified", findings=findings.model_dump(mode="json"), verifier_log=vlog)

    verdict = run_judge(judge, ctx, briefing, findings) if judge else None
    traj.log("judge", verdict=verdict.model_dump() if verdict else None)

    if verdict and _extra_round_needed(verdict, findings, ctx):
        findings, vlog = _extra_round(findings, verdict, ctx, briefing, traj, investigator, vlog)

    ranking, close = score(findings, ctx.library, judge=verdict)
    findings = _ensure_actions(findings, ranking, ctx)
    report = Report(incident_id=ctx.incident.incident_id, ranking=ranking, findings=findings, judge=verdict,
                    verifier_log=vlog, close_call=close)
    traj.log("report", report=report.model_dump(mode="json"))
    if save_dir:
        traj.save(save_dir)
    return report, traj


def _ensure_actions(findings: Findings, ranking: list[RankedCause], ctx: ToolContext) -> Findings:
    """A report whose top cause is at least Moderate always carries next steps:
    when the investigator submits none, fall back to the library playbooks for
    that cause, so the recommendation never depends on the model remembering to
    include them."""
    if findings.recommended_actions or not ranking or ranking[0].label == "Weak":
        return findings
    mode = ctx.library.get(ranking[0].id)
    if mode is None or not mode.playbooks:
        return findings
    actions = [RecommendedAction(playbook_id=p, why=f"Library playbook for {ranking[0].id}.")
               for p in mode.playbooks[:2]]
    return findings.model_copy(update={"recommended_actions": actions})


def _extra_round_needed(verdict: JudgeVerdict, findings: Findings, ctx: ToolContext) -> bool:
    """One extra round only if the judge names a library mode that is testable and not already tested."""
    missed = verdict.missed_alternative
    mode = ctx.library.get(missed) if missed else None
    if mode is None:
        return False
    present = ctx.store.sources_present(ctx.incident.window_start, ctx.incident.window_end)
    if not set(mode.required_sources) <= present:
        return False
    current = {h.id: h.status for h in findings.hypotheses}
    return current.get(missed) in (None, HypothesisStatus.untested)


def _extra_round(
    findings: Findings,
    verdict: JudgeVerdict,
    ctx: ToolContext,
    briefing: str,
    traj: Trajectory,
    investigator: LLM,
    vlog: list[str],
) -> tuple[Findings, list[str]]:
    traj.log("extra_round_start", missed_alternative=verdict.missed_alternative, reason=verdict.reason)
    instruction = (
        "## Second round\n"
        f"A reviewer flagged `{verdict.missed_alternative}` as a candidate you did not test: {verdict.reason}\n"
        f"Your verified findings so far:\n{findings.model_dump_json(indent=2)}\n"
        f"You have up to {EXTRA_ROUND_CALLS} tool calls to test it. Then submit complete updated findings "
        "covering every hypothesis, keeping prior evidence you still stand behind."
    )
    try:
        outcome = investigate(ctx, investigator, briefing, traj,
                              max_tool_calls=EXTRA_ROUND_CALLS, extra_instruction=instruction, allow_ask_user=False)
    except InvestigationError as exc:
        traj.log("extra_round_failed", error=str(exc))
        return findings, vlog
    assert isinstance(outcome, Findings)  # ask_user is disabled in the extra round
    updated, vlog2 = verify(outcome, ctx)
    traj.log("extra_round_verified", findings=updated.model_dump(mode="json"), verifier_log=vlog2)
    return updated, vlog + vlog2
