# CLAUDE.md

Guidance for Claude Code working in this repo.

## Read first

1. `docs/context.md`: what TRACE is, the strategy, the moat, and design principles.
2. `docs/agent-spec.md`: the agent design this repo implements.
3. `docs/incidents.md`: the team's research on AGV, picker and palletizer incidents and the data each needs.

## What this folder is

The root cause analysis agent for TRACE: given a detected warehouse robotics incident, it investigates with tools and returns a ranked, evidence-backed root cause. Teammates own the event schema and core infra; `trace_agent/schema.py` and `trace_agent/store.py` mirror their contracts so we can build against mocks.

The repo is a monorepo with one top-level folder per workstream: `data_generation/` (warehouse simulator, eight log streams), `anomaly/` (detection, when pushed), and this `agent/` folder. Commands below run from inside `agent/`; the episode examples live at `../data_generation/examples/`.

## Layout

```
trace_agent/
  schema.py        Pydantic contracts: Event, Entity, Incident, ToolResult, Findings, Report
  store.py         Store protocol + InMemoryStore mock (swap for infra's store later)
  sim/             Fault-injection simulator producing schema-valid incidents with ground truth
  tools/           One function per tool + registry with JSON schemas for the model
  library/         Failure-mode YAML entries + loader
  briefing.py      Builds the compact context package
  prompts/         System prompts (investigator, judge)
  llm.py           Model-agnostic client (LiteLLM) + ScriptedLLM for tests
  loop.py          Investigator loop with budget and submit_findings
  verifier.py      Deterministic claim checks
  judge.py         Judge agent (different model)
  scorer.py        Deterministic ranking
  trajectory.py    JSONL run logging
  pipeline.py      run_incident(): briefing -> investigate -> verify -> judge -> score -> report
evals/             Benchmark runner, metrics, raw-logs baseline
tests/             Pytest; runs offline with ScriptedLLM
```

## Commands

```
cd agent                          # all commands run from this folder
pip install -e ".[dev]"          # pydantic, pyyaml, pytest; litellm optional extra
pytest -q                         # must pass before any task is done
python -m evals.run_eval --model <litellm-model-id> --judge-model <litellm-model-id>
python -m evals.run_episode --episodes ../data_generation/examples/deadlock --model <id>
```

## Hard rules (do not break these)

- Tools return `ToolResult` with structured fields and event IDs only. Never raw log text.
- Raw logs never go into a prompt. The briefing is built by code.
- The model never produces scores or probabilities. `scorer.py` does.
- The verifier must be able to check every claim: evidence carries `event_ids` and `signal_id`.
- Recommendations use library `playbook_id`s. Free-text suggestions go only in `unverified_actions` (max 2).
- Nothing in this codebase acts on robots or safety systems. Read-only.
- Keep the code model-agnostic. Do not add a framework that owns tools, prompts, library or state. Current decision: our own pipeline + LiteLLM.
- The sim and production share `schema.py`. Do not fork the schema for the simulator.
- Every pipeline run logs a trajectory. Do not remove logging; it is future environment data.

## Conventions

- Python 3.11+, type hints everywhere, Pydantic v2 models for anything crossing a module boundary.
- Small pure functions; tools take a `ToolContext` plus typed args.
- New failure modes go in `trace_agent/library/entries/*.yaml`, not in prompts or code.
- Every new tool needs a unit test against a simulator scenario.
- A task is done when `pytest -q` passes and, for agent behavior changes, `evals/run_eval.py` has been run and its metrics reported.
- Docs: plain, succinct prose. No em dashes.

## Status and next tasks

Done: schema, in-memory store, all 8 library entries, 9 of 10 tools (`get_events`, `check_order`, `get_wait_graph`, `get_pick_attempts`, `get_metric`, `compare_to_baseline`, `what_changed_before`, `find_similar_incidents`, `run_library_test`), simulator scenarios for all 8 failure modes with seed-driven variation and prior-day baselines, the 40-incident benchmark with a fixed 30/10 train/holdout split (`sim.benchmark()`), briefing with similar-incident history, investigator loop with `ask_user` pause/resume and JSON checkpoints (`resume_incident`), verifier (with 7-day slack for cited maintenance events), judge with the extra investigator round, scorer, trajectory logging, pipeline, eval runner (`--set train|holdout|all`), raw-logs baseline (`python -m evals.baseline`), offline tests for all of it. Design choices made along the way are in `DECISIONS.md`.

Integration with the team's simulator (`../data_generation/`): `trace_agent/episode.py` loads an episode's eight JSONL streams into the agent's store (event ids = stream + sequence), builds incidents from `truth/faults.json` (eval side only) or from a detection alert, and a ninth library entry `vacuum_leak` covers the simulator's second MVP fault. `python -m evals.run_episode --episodes ../data_generation/examples/deadlock --model <id>` runs the full pipeline on real episodes; offline tests cover the adapter end to end. Live runs: Bedrock blocks Anthropic and OpenAI models in this account (org policy) and throttles the rest, so live runs use the OpenAI API directly with `OPENAI_API_KEY` set (key in the gitignored repo-root `.env`). Full live sweep (2026-12-05, investigator `openai/gpt-5-mini`, judge `openai/gpt-4.1`, all 107 validation alerts against batch_004): true alerts 70/80 top-1 (87.5%), false alarms 24/27 correctly dismissed (88.9%), 98 verifier strips. This followed five hillclimb rounds (window-scan `get_wait_graph`; verifier re-runs canned tests against the claim's direction; scale guards on failed-pick tests; ≥30 s cycle persistence; canned tests for the network/congestion/firmware strong signals), which took false-alarm abstention from 0/21 to 21/21 on the dev subset. Every remaining error orbits vacuum_leak: the 10 true-alert misses are all vacuum_leak truths answered as gripper_wear or grasp_retry_loop (plus the ep_0076 cross-entity case), and all 3 false-alarm misses claimed vacuum_leak — the next hillclimb target is a canned separation between "never seals" (leak), "seals but degrades" (wear), and "same pose repeats" (retry loop). The judge should move to a different model family (Bedrock Llama) once quota allows; a watcher retries hourly (quota stayed exhausted 2026-12-03 through 12-04). The hosted backend (Vercel `trace-api`) carries the key and `TRACE_ALLOWED_MODELS=openai/gpt-5-mini,openai/gpt-4.1,openai/gpt-4.1-mini`, so live runs work from the public Upload page too.

Frontend (`../frontend/`): a Next.js report viewer fed by `python -m evals.export_frontend`, which runs the real pipeline (ScriptedLLM offline, or `--model` for live) and writes `frontend/data/reports.json`. Rerun the export and redeploy after live results land; the JSON format is the same either way.

Backend (`trace_agent/api.py`, extra `[api]`): FastAPI service started with `uvicorn trace_agent.api:app --port 8000` from `agent/`. `/investigate` runs the pipeline on an episode, `/upload` accepts JSONL stream files, `/alert` opens an incident from a detection alert. Without a model id it uses the scripted demo investigator (sample faults only); pass a LiteLLM model id for real runs. The frontend's Upload page talks to it (`NEXT_PUBLIC_TRACE_API`, default localhost:8000).

Next, in order:

1. Run live on the example episodes: `python -m evals.run_episode --episodes ../data_generation/examples/deadlock ../data_generation/examples/vacuum_leak ../data_generation/examples/combined --model <id> --judge-model <id>`. Then the internal benchmark: `python -m evals.run_eval --model <id> --set train` vs `python -m evals.baseline --model <id> --set train`.
2. Done: `incident_from_alert` maps the real `trace_anomaly_detection` alert schema, and `evals/run_alerts.py` ran all 107 validation alerts against `batch_004` (local, gitignored; tar shared on Drive). Offline scripted baseline: 80/80 true-fault alerts, 0 strips. Live result (gpt-5-mini + gpt-4.1 judge): 70/80 true-alert top-1, 24/27 false alarms dismissed — see the sweep paragraph above for the error analysis and next target.
3. Confirm the eight draft Pydantic contracts and `LabeledIncident` with the team (the data_generation README asks for this too); raise the likelihood-vs-scorer conflict noted in DECISIONS.md.
4. Extend `evals/metrics.py`: citation precision, correct abstention, tokens and latency.
5. `ask_camera` behind a vision model; judge-weight calibration; wire output into the report screen.
