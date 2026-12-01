"""Run the RCA pipeline on data_generation episodes, scored against truth/.

python -m evals.run_episode --episodes ../data_generation/examples/deadlock [more...] --model <litellm-id>
    [--judge-model <id>] [--margin 60]

Incidents come from truth/faults.json until the anomaly-detection alerts land; the agent
itself still sees only the observation streams. Needs a provider API key in the environment
(for example ANTHROPIC_API_KEY for anthropic/... model ids).
"""

from __future__ import annotations

import argparse
import json

from trace_agent.episode import incidents_from_truth, load_episode
from trace_agent.llm import LiteLLMClient
from trace_agent.pipeline import PausedRun, resume_incident, run_incident

from .metrics import summarize
from .run_eval import NO_USER_ANSWER


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--episodes", nargs="+", required=True, help="episode folders containing obs/ and truth/")
    p.add_argument("--model", required=True)
    p.add_argument("--judge-model")
    p.add_argument("--margin", type=float, default=60.0, help="seconds of context around the fault window")
    args = p.parse_args()

    investigator = LiteLLMClient(args.model)
    judge = LiteLLMClient(args.judge_model) if args.judge_model else None

    results = []
    for episode in args.episodes:
        store = load_episode(episode)
        pairs = incidents_from_truth(episode, margin_s=args.margin)
        if not pairs:
            print(f"{episode}: fault-free episode, nothing to investigate")
            continue
        for incident, truth in pairs:
            try:
                outcome = run_incident(incident, store, investigator, judge=judge)
                if isinstance(outcome, PausedRun):  # no user in an eval; resume with a non-answer
                    outcome = resume_incident(outcome.checkpoint_path, NO_USER_ANSWER, store, investigator, judge=judge)
                report, _ = outcome
            except Exception as exc:
                print(f"{incident.incident_id}: failed ({exc})")
                continue
            top = report.ranking[0].id if report.ranking else None
            print(f"{incident.incident_id}: truth={truth.cause_id} top={top} "
                  f"strips={len(report.verifier_log)} close_call={report.close_call}")
            results.append((report, truth))

    print(json.dumps(summarize(results), indent=2))


if __name__ == "__main__":
    main()
