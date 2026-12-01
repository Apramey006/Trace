# Decisions

Small design choices made while building tasks 2 to 7, where the docs did not say. Raise with the team if any should change.

## Labeled incident contract (task 3)

`find_similar_incidents` needs the labeled incident store, which infra owns. Added `LabeledIncident` to `schema.py` as a mirror of that contract (incident id, symptom, zone, confirmed cause, action taken, recurred) and a `history` list on `ToolContext` and `run_incident`. The simulator supplies per-scenario history. Swap for infra's store the same way as `Store`. Event, Entity and Incident were not changed.

## Metric registry (task 3)

`get_metric` and `compare_to_baseline` need to know which events carry which numbers. A registry in `tools/analysis.py` maps metric name to (event types, payload key): `rssi_dbm`, `vacuum_kpa`, `seal_time_ms`, `queue_depth`. New metrics are one line. Change point detection is the single largest mean shift with at least 3 samples per side and a 30 percent-of-range threshold; good enough for the sim, revisit with real data.

## Baseline data (task 3)

`compare_to_baseline` compares the incident window to the same clock window on the 3 prior days. The simulator's `background()` now emits sparser normal telemetry (heartbeats, queue depth, successful picks at 81 kPa vacuum) on those days. Spec says "same shift on prior days"; same clock window is the v1 approximation.

## Canned library tests (task 3)

`run_library_test` runs a registry of deterministic checks keyed by (mode id, signal id): `stale_reservation`, `same_pose_repeat`, `sku_concentration`, `vacuum_drift`. Signals without a canned test return `untestable` and point the model at the right direct tool. Missing required sources also return `untestable`.

## Judge extra round semantics (task 7)

The spec says the judge "may trigger one extra investigator round of up to 3 tool calls". Implemented as a fresh conversation: same briefing plus the verified findings and the judge's flagged alternative, not the original transcript. Simpler to checkpoint and matches the judge's own fresh-context rule. The round runs only when the flagged id is a library mode, its required sources are present, and the hypothesis is not already tested. The judge is not re-run afterwards (budget: 1 judge call); its original verdict feeds the scorer.

## ask_user in evals (task 7)

`run_incident` returns a `PausedRun` with a JSON checkpoint when the model calls `ask_user`; `resume_incident` reattaches the store and models and continues. Evals have no user, so `run_eval` auto-resumes with "no additional information is available", which also exercises the checkpoint path. One question per run; a second `ask_user` gets an error tool result.

## Verifier slack for change events (task 5)

Cited events must fall near the incident window, but firmware and maintenance changes legitimately precede it by hours. Events from the `maintenance` source may now be up to 7 days before the window; everything else keeps the 10 minute slack.

## Holdout split (task 5)

Spec asks for 40 incidents with 10 held out, 5 seeds per mode. Fixed split, not random: seed 4 of every mode (8) plus seed 3 of deadlock and dead zone (the two modes whose symptoms most resemble each other's). Tune on train, report holdout untouched.

## Episode adapter (integration with data_generation)

The team's simulator on main emits eight JSONL streams per episode; the agent runs on Event/Incident. `trace_agent/episode.py` maps between them instead of forking either contract: event_id is `<Stream>:<sequence>` (the simulator's global counter, so IDs are stable and point back to a file line), AGV RobotState becomes a change-only `agv_state` stream (repeats become routine `agv_telemetry`, which keeps the briefing digest to state transitions while tools can still read everything), and `blocked_by` maps straight onto `waiting_on` so `get_wait_graph` works unchanged. `get_wait_graph` default lookback went from 60 s to 300 s so change-only state streams reconstruct correctly. Incidents come from `truth/faults.json` (eval side only) until the anomaly-detection alert format is final; `incident_from_alert` sketches that mapping per the architecture doc.

## vacuum_leak as a ninth library entry

The simulator's second MVP fault is an injected vacuum leak. `gripper_wear` is close but its signals assume our mini-sim's `vacuum_kpa` (higher = stronger) while episodes log absolute `pressure_kpa_abs` where a seal needs <= 45. A separate `vacuum_leak` entry with canned tests (failed attempts whose pressure never crossed the threshold; failures with normal vision confidence) avoids overloading one entry with two sensor conventions. The grasp retry-loop canned test now abstains (`untestable`) when attempts carry no pose hashes, since episode GraspAttempt records have none.

## Where the likelihood ask lands

The "Infra for Trace" doc asks the LLM for `top_k_causes` with likelihoods. That conflicts with the repo rule that the model never assigns probabilities; the scorer's deterministic ranking plus per-cause evidence satisfies the same user story. Flag to the team rather than changing either side silently.

## ask_camera deferred

Not in the task list (tasks 2 to 7), no vision model available offline. The congestion scenario carries a camera `obstruction_detected` event in the timeline instead, so the failure mode is still diagnosable. Wire `ask_camera` when a vision model is chosen.
