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

## ask_camera deferred

Not in the task list (tasks 2 to 7), no vision model available offline. The congestion scenario carries a camera `obstruction_detected` event in the timeline instead, so the failure mode is still diagnosable. Wire `ask_camera` when a vision model is chosen.
