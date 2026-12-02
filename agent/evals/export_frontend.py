"""Export pipeline reports as JSON for the frontend.

Offline (default): drives the pipeline with ScriptedLLM, so the reports, verifier
output, scores and trajectories are real pipeline artifacts produced without an API
key. Pass --model (and --judge-model) to run a live investigator instead; the output
file format is identical, so the frontend needs no changes when live results land.

python -m evals.export_frontend \
    --episodes ../data_generation/examples/deadlock ../data_generation/examples/vacuum_leak \
               ../data_generation/examples/combined \
    --out ../frontend/data/reports.json
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from trace_agent.episode import incidents_from_truth, load_episode
from trace_agent.library import Library
from trace_agent.llm import LLMResponse, ScriptedLLM, ToolCall
from trace_agent.pipeline import PausedRun, resume_incident, run_incident
from trace_agent.schema import Incident

from .run_eval import NO_USER_ANSWER

LIB = Library.load()


def _scripted_deadlock(incident: Incident) -> ScriptedLLM:
    mid = incident.window_start + (incident.window_end - incident.window_start) / 2

    def step1(messages):
        return LLMResponse(tool_calls=[ToolCall("c1", "get_wait_graph", {"at": mid.isoformat()})])

    def step2(messages):
        res = json.loads([m for m in messages if m["role"] == "tool"][-1]["content"])
        cycle_ids = [e["event_id"] for e in res["data"]["edges"]]
        agvs = sorted({a for c in res["data"]["cycles"] for a in c})
        findings = {
            "hypotheses": [
                {"id": "fleet_deadlock", "status": "supported",
                 "evidence": [{"signal_id": "wait_cycle", "event_ids": cycle_ids,
                               "claim": f"AGVs {', '.join(agvs)} each wait on the next in a closed cycle",
                               "direction": "supports"}],
                 "explanation": "The wait graph during the stall contains a closed cycle, so no AGV in it can move until one is rerouted."},
                {"id": "congestion_blocked_aisle", "status": "untested", "evidence": [],
                 "explanation": "Not tested this round; the wait cycle already explains the stall."},
            ],
            "recommended_actions": [
                {"playbook_id": "one_way_lane",
                 "why": "A one-way lane through the contested intersection breaks the circular wait."}],
            "operator_summary": (
                f"AGVs {', '.join(agvs)} are deadlocked: each is waiting on the next in a closed cycle, "
                "so none can move and their deliveries are stalled. Rerouting any one of them clears it."),
        }
        return LLMResponse(tool_calls=[ToolCall("c2", "submit_findings", findings)])

    return ScriptedLLM([step1, step2])


def _scripted_vacuum(incident: Incident) -> ScriptedLLM:
    def step1(messages):
        return LLMResponse(tool_calls=[ToolCall(
            "c1", "run_library_test",
            {"mode_id": "vacuum_leak", "signal_id": "pressure_stays_above_seal_threshold"})])

    def step2(messages):
        return LLMResponse(tool_calls=[ToolCall(
            "c2", "run_library_test",
            {"mode_id": "vacuum_leak", "signal_id": "seal_failures_normal_vision"})])

    def step3(messages):
        tool_msgs = [m for m in messages if m["role"] == "tool"]
        pressure = json.loads(tool_msgs[-2]["content"])
        vision = json.loads(tool_msgs[-1]["content"])
        findings = {
            "hypotheses": [
                {"id": "vacuum_leak", "status": "supported",
                 "evidence": [
                     {"signal_id": "pressure_stays_above_seal_threshold", "event_ids": pressure["event_ids"],
                      "claim": "Gripper pressure never crossed the 45 kPa absolute seal threshold on the failed grasps",
                      "direction": "supports"},
                     {"signal_id": "seal_failures_normal_vision", "event_ids": vision["event_ids"],
                      "claim": "Vision confidence stayed normal on the failed attempts, ruling out perception",
                      "direction": "supports"},
                 ],
                 "explanation": "Seals fail because pressure cannot reach the threshold while perception is healthy, which points at the vacuum line or cups rather than the object or camera."},
                {"id": "gripper_wear", "status": "untested", "evidence": [],
                 "explanation": "Onset is too fast for gradual wear; not tested this round."},
            ],
            "recommended_actions": [
                {"playbook_id": "vacuum_line_inspection",
                 "why": "Pressure that never reaches seal threshold with normal vision points at a line or cup leak."}],
            "operator_summary": (
                "The picker's grasps are failing to seal because gripper pressure never reaches the 45 kPa "
                "threshold, while the camera sees the items normally. That points to a vacuum line or suction "
                "cup leak. Inspect the line before swapping cups."),
        }
        return LLMResponse(tool_calls=[ToolCall("c3", "submit_findings", findings)])

    return ScriptedLLM([step1, step2, step3])


SCRIPTS = {"fleet_deadlock": _scripted_deadlock, "vacuum_leak": _scripted_vacuum}


def _timeline(store, incident, report, per_source: int = 60) -> list[dict]:
    """Compact per-source sample of window events for the frontend timeline.

    Cited event ids are always included; the rest of each source's events are
    sampled evenly so the lane shape survives without shipping every record.
    """
    cited = {eid for h in report.findings.hypotheses for e in h.evidence for eid in e.event_ids}
    window = [e for e in store._events if incident.window_start <= e.ts <= incident.window_end]
    out = []
    by_source: dict[str, list] = {}
    for e in sorted(window, key=lambda e: e.ts):
        by_source.setdefault(e.source, []).append(e)
    for source, events in by_source.items():
        keep = [e for e in events if e.event_id in cited]
        rest = [e for e in events if e.event_id not in cited]
        budget = max(per_source - len(keep), 0)
        if rest and budget:
            stride = max(len(rest) // budget, 1)
            keep += rest[::stride][:budget]
        for e in sorted(keep, key=lambda e: e.ts):
            out.append({"event_id": e.event_id, "ts": e.ts.isoformat(), "source": source,
                        "entity_id": e.entity_id, "event_type": e.event_type,
                        "cited": e.event_id in cited})
    return out


def _library_catalog() -> list[dict]:
    return [
        {
            "id": m.id, "name": m.name, "description": m.description,
            "applies_to": m.applies_to, "symptoms": m.symptoms, "playbooks": m.playbooks,
            "support": [{"id": s.id, "desc": s.desc, "weight": s.weight} for s in m.support],
            "refute": [{"id": s.id, "desc": s.desc, "weight": s.weight} for s in m.refute],
        }
        for m in LIB.modes.values()
    ]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--episodes", nargs="+", required=True)
    p.add_argument("--out", default="../frontend/data/reports.json")
    p.add_argument("--model", help="LiteLLM model id; omit to use the scripted offline investigator")
    p.add_argument("--judge-model")
    p.add_argument("--margin", type=float, default=60.0)
    args = p.parse_args()

    judge = None
    if args.judge_model:
        from trace_agent.llm import LiteLLMClient
        judge = LiteLLMClient(args.judge_model)

    runs = []
    for episode in args.episodes:
        episode_name = Path(episode).name
        store = load_episode(episode)
        for incident, truth in incidents_from_truth(episode, margin_s=args.margin):
            if args.model:
                from trace_agent.llm import LiteLLMClient
                investigator = LiteLLMClient(args.model)
            else:
                investigator = SCRIPTS[truth.cause_id](incident)
            outcome = run_incident(incident, store, investigator, judge=judge, save_dir=None)
            if isinstance(outcome, PausedRun):
                outcome = resume_incident(outcome.checkpoint_path, NO_USER_ANSWER, store, investigator,
                                          judge=judge, save_dir=None)
            report, traj = outcome
            print(f"{incident.incident_id}: truth={truth.cause_id} "
                  f"top={report.ranking[0].id if report.ranking else None} strips={len(report.verifier_log)}")
            runs.append({
                "episode": episode_name,
                "incident": incident.model_dump(mode="json"),
                "truth_cause": truth.cause_id,
                "report": report.model_dump(mode="json"),
                "trajectory": traj.records,
                "timeline": _timeline(store, incident, report),
            })

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "investigator": args.model or "scripted-demo",
        "judge": args.judge_model,
        "runs": runs,
        "library": _library_catalog(),
    }, indent=2, default=str))
    print(f"wrote {out} ({len(runs)} runs)")


if __name__ == "__main__":
    main()
