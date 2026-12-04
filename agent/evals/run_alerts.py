"""Run the RCA pipeline on real detection alerts against batch episode data.

The full seam: trace_anomaly_detection's alert JSONL opens incidents, the agent
investigates the raw episode streams, and truth/ is used only to score the result.

python -m evals.run_alerts --alerts ../trace_anomaly_detection/alerts/validation.jsonl \
    --batch ../batch_004 [--model <litellm-id>] [--judge-model <id>] [--limit N]

Without --model the scripted demo investigator is used: it only covers alerts whose
episode truly contains a deadlock or vacuum leak, so false alarms are counted and
skipped (a live model is needed to conclude "no fault").
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from trace_agent.episode import FAULT_TO_CAUSE, episode_base_ts, incident_from_alert, load_episode
from trace_agent.pipeline import PausedRun, resume_incident, run_incident

from .export_frontend import SCRIPTS
from .run_eval import NO_USER_ANSWER


def expected_cause(batch: Path, alert: dict) -> str | None:
    """The library cause whose injected fault overlaps the alert window, else None."""
    truth_file = batch / "data" / alert["episode_id"] / "truth" / "faults.json"
    if not truth_file.exists():
        return None
    window = alert.get("evidence_window") or {"start_s": alert["start_s"], "end_s": alert["end_s"]}
    for fault in json.loads(truth_file.read_text()):
        cause = FAULT_TO_CAUSE.get(fault.get("kind"))
        if cause and fault["actual_start_s"] <= window["end_s"] and window["start_s"] <= fault["actual_end_s"]:
            return cause
    return None


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--alerts", required=True)
    p.add_argument("--batch", required=True, help="batch folder containing data/<episode_id>/")
    p.add_argument("--model")
    p.add_argument("--judge-model")
    p.add_argument("--limit", type=int)
    p.add_argument("--only", help="comma-separated alert_ids to run (for targeted re-runs)")
    args = p.parse_args()

    batch = Path(args.batch)
    alerts = [json.loads(l) for l in Path(args.alerts).read_text().splitlines() if l.strip()]
    if args.only:
        wanted = set(args.only.split(","))
        alerts = [a for a in alerts if a["alert_id"] in wanted]
    if args.limit:
        alerts = alerts[: args.limit]

    judge = None
    if args.judge_model:
        from trace_agent.llm import LiteLLMClient
        judge = LiteLLMClient(args.judge_model)

    stores: dict[str, object] = {}
    bases: dict[str, object] = {}
    n = correct = strips = skipped_false = failed = 0
    fa_n = fa_correct = 0
    for alert in alerts:
        ep = alert["episode_id"]
        ep_dir = batch / "data" / ep
        if not ep_dir.exists():
            print(f"{alert['alert_id']}: episode {ep} missing, skipped")
            continue
        truth = expected_cause(batch, alert)
        if args.model:
            from trace_agent.llm import LiteLLMClient
            investigator_for = lambda inc: LiteLLMClient(args.model)  # noqa: E731
        elif truth in SCRIPTS:
            investigator_for = SCRIPTS[truth]
        else:
            skipped_false += 1
            continue

        if ep not in stores:
            stores[ep] = load_episode(str(ep_dir))
            bases[ep] = episode_base_ts(str(ep_dir))
        incident = incident_from_alert(alert, bases[ep], episode_id=ep)
        report = None
        for attempt in (1, 2):  # one retry: live runs hit transient provider errors
            try:
                outcome = run_incident(incident, stores[ep], investigator_for(incident), judge=judge, save_dir=None)
                if isinstance(outcome, PausedRun):
                    outcome = resume_incident(outcome.checkpoint_path, NO_USER_ANSWER, stores[ep],
                                              investigator_for(incident), judge=judge, save_dir=None)
                report, _ = outcome
                break
            except Exception as exc:
                if attempt == 2:
                    failed += 1
                    print(f"{alert['alert_id']}: failed ({exc})")
        if report is None:
            continue
        top = report.ranking[0].id if report.ranking else None
        top_score = report.ranking[0].score if report.ranking else None
        strips += len(report.verifier_log)
        if truth is None:
            # A false alarm is handled correctly when the agent abstains: no cause
            # reaches Moderate strength, or it concludes a detector false positive.
            ok = top is None or top == "novel_detector_false_positive" or (top_score is not None and top_score < 2)
            fa_n += 1
            fa_correct += ok
            print(f"{alert['alert_id']}: false alarm, top={top} ({top_score}) "
                  f"{'OK abstained' if ok else 'MISS claimed a fault'} strips={len(report.verifier_log)}")
        else:
            n += 1
            correct += top == truth
            print(f"{alert['alert_id']}: truth={truth} top={top} "
                  f"{'OK' if top == truth else 'MISS'} strips={len(report.verifier_log)}")

    print(json.dumps({
        "alerts": len(alerts), "true_alerts_investigated": n, "top1_correct": correct,
        "top1_rate": round(correct / n, 3) if n else None,
        "false_alarms_investigated": fa_n, "correct_abstentions": fa_correct,
        "abstention_rate": round(fa_correct / fa_n, 3) if fa_n else None,
        "verifier_strips": strips, "false_alarms_skipped_no_model": skipped_false,
        "failed": failed,
    }, indent=2))


if __name__ == "__main__":
    main()
