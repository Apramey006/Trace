"""Run the full pipeline over simulator scenarios and report metrics.

python -m evals.run_eval --model <litellm-model-id> [--judge-model <id>] [--seeds 3]
"""

from __future__ import annotations

import argparse
import json

from trace_agent.llm import LiteLLMClient
from trace_agent.pipeline import run_incident
from trace_agent.sim import SCENARIOS

from .metrics import summarize


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True)
    p.add_argument("--judge-model")
    p.add_argument("--seeds", type=int, default=3)
    p.add_argument("--scenarios", nargs="*", default=list(SCENARIOS))
    args = p.parse_args()

    investigator = LiteLLMClient(args.model)
    judge = LiteLLMClient(args.judge_model) if args.judge_model else None

    results = []
    for name in args.scenarios:
        for seed in range(args.seeds):
            sc = SCENARIOS[name](seed)
            try:
                report, _ = run_incident(sc.incident, sc.store, investigator, judge=judge, history=sc.history)
            except Exception as exc:  # keep the benchmark running; failures count as misses
                print(f"{sc.incident.incident_id}: failed ({exc})")
                continue
            top = report.ranking[0].id if report.ranking else None
            print(f"{sc.incident.incident_id}: truth={sc.truth.cause_id} top={top} strips={len(report.verifier_log)}")
            results.append((report, sc.truth))

    print(json.dumps(summarize(results), indent=2))


if __name__ == "__main__":
    main()
