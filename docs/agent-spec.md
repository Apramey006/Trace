# TRACE Agent Design Spec

Source of truth for discussion: the shared doc "TRACE Agent Design Spec" (claude.ai artifact). This file mirrors it for the repo. If they disagree, raise it with the team and update both.

## Purpose and scope

The agent takes one detected incident or warning and returns a ranked, evidence-backed root cause with next steps, in one pass, asking at most one clarifying question. It reasons over facts that tools compute; it never reads raw logs or produces numbers itself.

**In scope for v1** (pick-to-pallet, read-only):

- Fleet deadlock or gridlock (AGV)
- Repeated failed picks (picker)
- Network dead zones and downstream starvation

**Out of scope for v1:** robot strikes a worker (needs people-location data; never the safety function), collision and battery fire (too rare), any action on the fleet.

## Contract with infra and schema

| Interface | Owner | What the agent needs |
| --- | --- | --- |
| Event schema | Schema | `event_id`, `ts` (clock-aligned), `source`, `entity_id`, `zone`, `event_type`, `payload`, `raw_ref`, plus alignment confidence per source |
| Entity registry | Schema | Machines, zones, stations, access points, tasks, SKUs, with vendor, model, firmware when known; layout as a graph |
| Event store and query API | Infra | Filter events by time, entity, zone, type; metric series by entity; low-latency reads over one incident window |
| Incident object | Infra | `incident_id`, symptom, primary entity, zone, window, detector hits |
| Labeled incident store | Infra | Agent report plus engineer's confirmed cause, action taken, recurrence check |

In this repo, `trace_agent/schema.py` and `trace_agent/store.py` mirror these contracts. The agent workstream owns everything else: tools, library, briefing, investigator loop, verifier, judge, scorer, report assembly, evals.

## Architecture

Two steps use a model. Everything that must be exact or reproducible is code.

1. **Incident opened** (from detection layer)
2. **Briefing builder** (code): compact summary with 3 to 6 candidate hypotheses
3. **Investigator** (model): loops with the **tool layer** (code), choosing tests and receiving facts with IDs; ends by submitting findings and narrative
4. **Verifier** (code): strips any claim that fails a factual check
5. **Judge agent** (model, different family, fresh context): reviews reasoning; may trigger one extra investigator round of up to 3 tool calls if it names a testable missed cause
6. **Scorer** (code): final ranking from library weights, site priors and judge verdict
7. **Report**: agent narrative plus code-built structure
8. **Labeled incidents**: engineer confirms or corrects; feeds back into library and site memory

## Context package (briefing)

Deterministic, about 2,000 to 4,000 tokens. Raw logs never go in the prompt.

| Part | Contents |
| --- | --- |
| Incident card | Symptom, primary entity, zone, window, estimated throughput lost |
| Timeline digest | Up to 40 most relevant events across systems, each with `event_id` |
| Detector hits | Rules, anomaly and precursor detectors that fired |
| Candidate hypotheses | 3 to 6 failure modes from the library with support signals, refute signals, suggested tests |
| Site context | Layout summary, machines with vendor and firmware, access points, recent changes, known quirks |
| Similar incidents | Up to 3 past incidents at this site with confirmed causes |
| Data coverage | Sources present, missing or poorly aligned; tells the agent what it cannot test |

## Tool layer

Plain Python functions over the store, returning `ToolResult` with fields and event IDs only. Same interface for real data and the simulator.

| Tool | Returns | Use |
| --- | --- | --- |
| `get_events` | Events with IDs, capped at 200 | Any hypothesis |
| `get_metric` | min, max, mean, slope, change points | RSSI, task duration, vacuum pressure, queue depth |
| `compare_to_baseline` | Percentile and z-score vs same shift on prior days | Is this unusual |
| `check_order` | Whether A preceded B and the gap | Causality |
| `what_changed_before` | State, deploy, config, maintenance changes | Firmware, map, hardware |
| `get_wait_graph` | AGV waits-on edges, cycles, longest chain | Deadlock |
| `get_pick_attempts` | Attempts with pose hash, retries, vacuum seal, outcome, SKU | Retry loops, problem SKUs, wear |
| `find_similar_incidents` | Past incidents and confirmed causes | Recurrence |
| `run_library_test` | Pass, fail or untestable with evidence IDs | Canned diagnostics |
| `ask_camera` | Short vision-model answer; max 2 per run | Blocked aisle, person in zone |
| `ask_user` | Pauses the run | Clarifying question |

The run ends with `submit_findings`.

## Failure-mode library

One YAML entry per failure mode in `trace_agent/library/entries/`. Defines support signals, refute signals, tests, weights, leading indicators, playbooks and required sources. Both the briefing and the scorer read it. v1 seed set: `fleet_deadlock`, `network_dead_zone`, `grasp_retry_loop`, `problem_sku`, `gripper_wear`, `upstream_starvation`, `firmware_mismatch`, `congestion_blocked_aisle`.

## Investigator instructions

**Method:** restate symptom and hypotheses; pick the test that best separates the leaders and state what each hypothesis predicts; mark results as supporting or refuting; add novel hypotheses only when evidence points outside the library; stop when one leads and rivals each had a test, or at 12 tool calls; ask the user only when the top two are close and one human-known fact would separate them.

**Hard rules (also enforced by the verifier):**

- Cite only event IDs a tool returned in this run. Never state a number, timestamp or entity no tool returned.
- Cause precedes effect; check order before claiming causation.
- Hypotheses with missing required sources are `untested`, with the missing data named.
- Recommend by playbook ID with params and a one-line reason. If none fit, at most two unverified actions in their own field. Never invent vendors, contacts or specs.
- Never assign probabilities; the scorer does.
- Never suggest acting on safety systems, interlocks or e-stops.

## Output, verification, scoring, report

The investigator submits `Findings` (see `schema.py`): per-hypothesis status, evidence with signal IDs and event IDs, explanation; recommended and unverified actions; operator summary; clarifying question; data gaps.

1. **Verifier (code):** event IDs exist, were returned by a tool this run, and fall near the window; claimed orderings match timestamps; signal and playbook IDs exist; failures stripped and logged; a hypothesis with no surviving evidence becomes `untested`.
2. **Judge (different model, fresh context):** gets briefing, verified findings and cited evidence, not the investigator transcript. Returns per-hypothesis verdict (well supported, weakly supported, unsupported), any missed alternative, one-line reason.
3. **Scorer (code):** site prior + weighted support minus weighted refute + judge term. Judge weight starts low and is fit on labeled incidents. Show Strong, Moderate, Weak until 50+ labeled incidents, then calibrated percentages. Flag close calls.
4. **Report:** agent writes the narrative; code assembles ranking, evidence links and playbook details. Unverified actions in their own section.

**Grading rule:** in evals and future environment rewards, the main grade is always ground truth (injected cause in sim, engineer-confirmed cause in production). The judge only feeds secondary rubric scores.

## Memory, models, orchestration, budgets

- **Memory:** within a run, the hypothesis table; site memory written only from confirmed outcomes; incident memory retrieved by `find_similar_incidents`.
- **Models:** investigator is a frontier reasoning model with tool calling; judge is a strong model from a different family with no tools; vision model only behind `ask_camera`. Log model and prompt versions on every run; swap only when evals improve.
- **Orchestration (current decision, pending team confirmation):** our own pipeline in plain Python, with LiteLLM for model-agnostic calls and state checkpointed as JSON. Revisit LangGraph or Temporal if we need parallel agents or multi-day runs. Tools, prompts, library and state formats stay in our own files either way.
- **Budgets:** 12 tool calls and 2 camera calls per run, plus 1 judge call and up to 3 extra tool calls if the judge triggers a second round. Under 2 minutes end to end. Briefing under 4,000 tokens.

## Evaluation and hill climbing

- Fault-injection simulator produces logs in the shared schema with a known cause.
- v1 target: 40 incidents (5 per seed failure mode), varied timing, fleet size, noise, missing sources; 10 held out.
- Metrics: top-1, top-3, citation precision, unsupported claims per run, correct abstention, cost and latency.
- Baseline to beat: same model on raw window logs with no tools, library or verifier.
- Every run's trajectory is logged; trajectories become the investigation environment later.

## Build order

1. Agree schema fields and incident object with teammates; mock the query API.
2. Simulator with 3 faults (deadlock, dead zone, retry loop).
3. Tools against the mock store, with unit tests.
4. 3 library entries and the briefing builder.
5. Investigator loop, `submit_findings`, verifier, scorer; then the judge.
6. Baseline vs full pipeline on the benchmark; iterate on the weakest metric.
7. Extend to all 8 failure modes; wire output into the Figma report screen.
