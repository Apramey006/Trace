"""Run the full pipeline over the benchmark and report metrics.

python -m evals.run_eval --model <litellm-model-id> [--judge-model <id>] [--set train|holdout|all]
python -m evals.run_eval --model <id> --scenarios deadlock dead_zone --seeds 3   # ad hoc subset
"""

from __future__ import annotations

import argparse
import json

from trace_agent.llm import LiteLLMClient
from trace_agent.pipeline import PausedRun, resume_incident, run_incident
from trace_agent.sim import SCENARIOS, Scenario, benchmark

NO_USER_ANSWER = "No additional information is available. Proceed with the evidence you have."

from .metrics import summarize


def select_scenarios(args: argparse.Namespace) -> list[Scenario]:
    if args.scenarios:
        return [SCENARIOS[name](seed) for name in args.scenarios for seed in range(args.seeds)]
    train, holdout = benchmark()
    return {"train": train, "holdout": holdout, "all": train + holdout}[args.set]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True)
    p.add_argument("--judge-model")
    p.add_argument("--set", choices=["train", "holdout", "all"], default="train")
    p.add_argument("--scenarios", nargs="*", help="ad hoc subset by scenario name, overrides --set")
    p.add_argument("--seeds", type=int, default=3, help="seeds per scenario when using --scenarios")
    args = p.parse_args()

    investigator = LiteLLMClient(args.model)
    judge = LiteLLMClient(args.judge_model) if args.judge_model else None

    results = []
    for sc in select_scenarios(args):
        try:
            outcome = run_incident(sc.incident, sc.store, investigator, judge=judge, history=sc.history)
            if isinstance(outcome, PausedRun):  # no user in an eval; resume with a non-answer
                outcome = resume_incident(outcome.checkpoint_path, NO_USER_ANSWER, sc.store, investigator,
                                          judge=judge, history=sc.history)
            report, _ = outcome
        except Exception as exc:  # keep the benchmark running; failures count as misses
            print(f"{sc.incident.incident_id}: failed ({exc})")
            continue
        top = report.ranking[0].id if report.ranking else None
        print(f"{sc.incident.incident_id}: truth={sc.truth.cause_id} top={top} strips={len(report.verifier_log)}")
        results.append((report, sc.truth))

    print(json.dumps(summarize(results), indent=2))


if __name__ == "__main__":
    main()
