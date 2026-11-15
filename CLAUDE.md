# CLAUDE.md

Guidance for Claude Code working in this repo.

## Read first

1. `docs/context.md`: what TRACE is, the strategy, the moat, and design principles.
2. `docs/agent-spec.md`: the agent design this repo implements.
3. `docs/incidents.md`: the team's research on AGV, picker and palletizer incidents and the data each needs.

## What this repo is

The root cause analysis agent for TRACE: given a detected warehouse robotics incident, it investigates with tools and returns a ranked, evidence-backed root cause. Teammates own the event schema and core infra; `trace_agent/schema.py` and `trace_agent/store.py` mirror their contracts so we can build against mocks.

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
pip install -e ".[dev]"          # pydantic, pyyaml, pytest; litellm optional extra
pytest -q                         # must pass before any task is done
python -m evals.run_eval --model <litellm-model-id> --judge-model <litellm-model-id>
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

Done in the scaffold: schema, in-memory store, simulator with deadlock and dead-zone scenarios, `get_events`, `check_order`, `get_wait_graph`, 3 library entries, briefing, investigator loop, verifier, scorer, judge skeleton, trajectory logging, pipeline, eval runner, offline end-to-end test.

Next, in order:

1. Confirm `schema.py` fields with the schema owner; adjust the mock store if infra's query API differs.
2. Add the grasp retry loop scenario to the simulator and implement `get_pick_attempts`.
3. Implement `get_metric`, `compare_to_baseline`, `what_changed_before`, `find_similar_incidents`, `run_library_test`.
4. Add library entries for the remaining 5 failure modes.
5. Grow the benchmark to 40 incidents with variation; hold out 10.
6. Implement `evals/baseline.py` (raw logs, no tools) and compare.
7. Wire the judge's extra round and `ask_user` pause and resume with checkpointed state.
