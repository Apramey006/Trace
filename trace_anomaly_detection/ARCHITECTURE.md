# TRACE anomaly detector: system architecture

```
┌────────────────────────────────────────────────────────────────────────────┐
│ Observable streams: batch_004/data/<episode>/obs/                          │◄──┐
│ robot state, routes, tasks, safety, grasps, gripper, vision, network       │   │
│ (truth/ is never read)                                                     │   │
└──────────────────────────────────────┬─────────────────────────────────────┘   │
                                       ▼                                         │
┌────────────────────────────────────────────────────────────────────────────┐   │
│ Windowing: 60 s windows, a new one every 15 s                              │   │
│ each feature uses only records before the window's end                     │   │
└───────────────────┬───────────────────────────────────────┬────────────────┘   │
                    ▼                                       ▼                    │
┌──────────────────────────────────────┐ ┌───────────────────────────────────┐   │
│ Fleet features (deadlock)            │ │ Picker features (vacuum leak)     │   │
│ who blocks whom each second → loops  │ │ failures over last 10 grasps      │   │
│ loop age, blocking share,            │ │ and last 5 min; suction pressure, │   │
│ open route requests                  │ │ time to seal, force, torque       │   │
└──────────────────┬───────────────────┘ └────────────────┬──────────────────┘   │
                   ▼                                      ▼                      │
┌──────────────────────────────────────┐ ┌───────────────────────────────────┐   │
│ Fleet Isolation Forest               │ │ Picker Isolation Forest           │   │
│ 11 inputs, trained on normal only    │ │ 14 inputs, trained on normal only │   │
│ flag window if score > 0.762         │ │ flag if mean of last 2 scores     │   │
│                                      │ │ > 0.717                           │   │
└──────────────────┬───────────────────┘ └────────────────┬──────────────────┘   │
                   ▼                                      ▼                      │
┌────────────────────────────────────────────────────────────────────────────┐   │
│ Incidents: consecutive flagged windows of one entity merge into one        │   │
└──────────────────────────────────────┬─────────────────────────────────────┘   │
                                       ▼                                         │
┌────────────────────────────────────────────────────────────────────────────┐   │
│ Alert JSON: alerts/<split>.jsonl                                           │   │
│ entity, start/end, implicated_robots, max_score, top_features,             │   │
│ evidence_window                                                            │   │
└──────────────────────────────────────┬─────────────────────────────────────┘   │
                                       ▼                                         │
┌────────────────────────────────────────────────────────────────────────────┐   │
│ Root-cause agent (LLM): reads obs/ records inside evidence_window,         ├───┘
│ then confirms the fault or dismisses the alert                             │
└────────────────────────────────────────────────────────────────────────────┘
```

Raw streams are cut into windows, scored by one Isolation Forest per fault, merged into
incidents and written as alerts. The agent then goes back to the raw streams (the line on the
right) to confirm or dismiss each alert.

## Overview

The detector watches a simulated warehouse (5 AGVs, 1 picker arm) and raises an alert when one
of two faults may be under way. Each alert is a lead for the root-cause agent to investigate,
not a diagnosis.

| Fault | What it looks like | Raised by | Alert `entity_type` |
| --- | --- | --- | --- |
| AGV deadlock | AGVs block each other in a loop that does not clear | Fleet Isolation Forest (IF) | `fleet` |
| Picker vacuum leak | Weak suction and failing grasps that persist | Picker IF | `picker` |

Both detectors are Isolation Forests trained only on fault-free data: they flag behaviour that
looks unlike normal operation. No rule raises alerts, and there are no per-AGV alerts. Only
these two faults are covered, so no alert does not mean nothing is wrong.

## Inputs and windowing

The detector reads only the observable streams in each episode's `obs/` folder, cut into 60 s
windows that start every 15 s.

| Stream | Used for |
| --- | --- |
| `RobotState` | AGV status, speed, waiting time, `blocked_by` (who blocks whom) |
| `FleetRoutePlan` | Route requests, grants, releases, blocking events |
| `WarehouseTaskEvent` | Task completions, delays, failures |
| `SafetyControllerEvent` | Stall events |
| `GraspAttempt` | Grasp outcomes, attempt numbers, durations |
| `GripperSensorSample` | Vacuum pressure, seal, force, torque, slip |
| `VisionObservation` | Detection confidence |
| `NetworkHealthSample` | Latency, packet loss, signal |

- **Window:** `[start, start + 60)` in simulation seconds, with `start` a multiple of 15.
  Window `w0093` covers `[1395, 1455)`.
- **No look-ahead:** every feature uses only records with `time_s` before the window's end.
  Some features look back further than the window start (loop age, last 10 grasps, last 5
  minutes), never forward.
- **No answers:** the detector never opens `truth/`, episode config files, or batch reports.
  From `manifest.json` it takes only the duration, record counts and code hash.

## Features

Each window becomes one row of numbers per entity. The fleet model reads 11 of them, the picker
model 14.

**Fleet (deadlock).** Each second, the `blocked_by` links between AGVs form a wait-for graph,
and any closed loop in it is a blocking loop. A deadlock is a loop that lasts: harmless loops
clear within about 25 s, while deadlocks last 95 s or more.

| Feature | Meaning |
| --- | --- |
| `cycle_age_s` | How long the current loop has existed at the window's end (looks back across windows) |
| `max_cycle_run_s` | Longest unbroken loop inside the window, in seconds |
| `cycle_seconds`, `max_cycle_size` | Seconds with any loop, and the most AGVs in one loop |
| `frac_wait_agv_blocker` | Share of AGV samples that are waiting on another AGV |
| `max_edge_persistence_s` | Longest time one AGV stays blocked by the same AGV |
| `max_chain_len`, `n_blocked_edges` | Longest blocking chain, and number of distinct blocking pairs |
| `n_pending_requests`, `oldest_pending_s`, `max_grant_wait_s` | Route requests not yet granted at window end, the oldest one's age, and the longest request-to-grant wait |

**Picker (vacuum leak).** A leak shows up as weak suction and failures that keep recurring
across grasps. Short bursts of bad seals look similar for a moment, so most features look back
over several grasps.

| Feature | Meaning |
| --- | --- |
| `success_rate_last10`, `fail_streak`, `fails_last_5min` | Grasp success over the last 10 attempts, current run of failures, failures in the last 5 minutes |
| `success_rate`, `n_seal_failed`, `n_retry_samples`, `max_attempt_number` | Grasp outcomes and retries inside the window |
| `min_p_last5_mean`, `seal_time_last5_mean` | Lowest vacuum pressure and time to seal, averaged over the last 5 grasps |
| `min_pressure_kpa`, `mean_pressure_kpa`, `frac_seal_true` | Vacuum pressure and share of samples sealed during grasps in the window |
| `mean_force_n`, `mean_torque_in_grasp` | Force and torque while holding |

`pressure_kpa_abs` is absolute: about 101 kPa is normal air pressure, and lower means stronger
suction. A leak pushes pressure up and makes sealing take longer.

## Models, post-processing and thresholds

Each entity has one Isolation Forest that scores every window. A window is flagged when its
score, smoothed for the picker, passes a fixed threshold.

1. **Score.** Missing values are filled with the train median, features are scaled by train
   median and spread, and the IF (300 trees, 256 samples each) returns an anomaly score. Higher
   means less like normal operation. The IF is trained only on fault-free episodes, so it learns
   normal, never the faults themselves.
2. **Post-process.** The picker averages each window's score with the previous one, so one odd
   window alone rarely fires. The fleet uses the raw score. This step only uses the current and
   earlier windows.
3. **Threshold.** Each threshold is the lowest value that keeps false alarms within a budget per
   hour, measured on validation episodes outside any fault.

| Setting | Fleet | Picker |
| --- | --- | --- |
| Feature set (`feature_sets.py`) | `loop_blocking` (11 inputs) | `b002_p2` (14 inputs) |
| Score smoothing | none | mean of last 2 windows |
| False-alarm budget | 0.2 per hour | 0.3 per hour |
| Threshold | 0.762 | 0.717 |

The chosen settings and thresholds live in `models/thresholds.json`, the fitted models in
`models/fleet.joblib` and `models/picker.joblib`. Scores are not probabilities and are not
comparable between fleet and picker.

## From flags to alerts

Consecutive flagged windows of the same entity merge into one incident, and each incident
becomes one alert in `alerts/<split>.jsonl`.

| Field | Meaning |
| --- | --- |
| `alert_id` | Unique within one file, e.g. `ep_0001_a000`. Not a permanent ID. |
| `episode_id` | Episode the alert belongs to |
| `start_s`, `end_s` | Start of the first flagged window, end of the last. Not the fault's start or end. |
| `window_ids` | The flagged windows; `w0093` covers `[93 × 15, 93 × 15 + 60)` |
| `entity_type`, `entity_ids` | `fleet` / `["fleet"]` or `picker` / `["picker_0"]` |
| `implicated_robots` | Fleet: AGVs in a blocking loop during the alert; if no loop, AGVs on a blocking link. Picker: `["picker_0"]` |
| `max_score`, `threshold` | Highest IF score in the alert, and the threshold it was compared with |
| `rule_hits` | Always `[]` (kept for format compatibility) |
| `top_features` | Up to 3 features furthest from normal, with value and `robust_z` = (value − train median) / train spread. Clues, not causes. |
| `evidence_window` | Where to read raw records: `[start_s − 120, end_s + 15]`, clipped to the episode |

Example (shortened; the real alert has 13 `window_ids` and 3 `top_features`):

```json
{"alert_id": "ep_0001_a000", "episode_id": "ep_0001",
 "start_s": 1185.0, "end_s": 1425.0, "window_ids": ["ep_0001_w0079", "..."],
 "entity_type": "fleet", "entity_ids": ["fleet"],
 "implicated_robots": ["agv_1", "agv_2", "agv_4"],
 "max_score": 0.785, "threshold": 0.762, "rule_hits": [],
 "top_features": [{"name": "cycle_age_s", "value": 205.0, "robust_z": 196.17}],
 "evidence_window": {"start_s": 1065.0, "end_s": 1440.0}}
```

- **Format check:** every alert passes `validate()` in `src/trace_ad/alerts.py`. Extra or
  missing fields raise an error.
- **Timing:** an alert could first be raised at `start_s + 60`, the end of its first window.
  Files are written after the episode ends, so `end_s`, `max_score`, `top_features`,
  `implicated_robots` and `evidence_window` can include later data that a live system would not
  yet have.
- **Reading evidence:** load `batch_004/data/<episode_id>/obs/<Stream>.jsonl.gz` and keep
  records with `evidence_window.start_s <= time_s < evidence_window.end_s`.

## What the agent should expect

Expect about one false alarm every two hours, and treat every alert as a hypothesis to confirm
or reject from raw records. Figures below are from the held-out batch_004 test split (25
deadlocks, 50 leaks, 15 normal episodes).

| | Deadlock (fleet) | Vacuum leak (picker) |
| --- | --- | --- |
| Faults caught | 25 of 25 | 47 of 50 (mild: 29 of 32) |
| Time from fault start to alert, median / p90 | 27 / 35 s | 54 / 94 s |
| False alarms per hour | 0.17 | 0.30 |
| Alerts per real fault | 1.1 | 1.1 |

**How to tell a real fault from a false alarm:**

- **Fleet:** almost every false alarm is a harmless loop. In `RobotState`, follow `blocked_by`
  among the `implicated_robots`. A deadlock keeps the same loop and zero speed for well over
  25 s; a harmless loop clears and the AGVs move again.
- **Picker:** almost every false alarm is a burst of 2–3 bad seals. In `GraspAttempt` and
  `GripperSensorSample`, a leak keeps failing or sealing weakly over many grasps; a burst is
  followed by normal grasps at normal pressure.
- **Duplicates:** one fault can raise more than one alert close together. Group alerts by
  episode and entity before diagnosing.

**Limits:** the mildest leaks (severity around 0.2) can go undetected. Deadlock alerts arrive
about 25–35 s after the fault starts, because the detector waits to see that the loop lasts.
Results come from simulated data, where harmless loops always clear within 25 s.

## Where things live

All paths are inside `trace_anomaly_detection/`. The data sits in `batch_004/` two levels up, or wherever
`TRACE_DATA_ROOT` points.

| Path | Contents |
| --- | --- |
| `alerts/validation.jsonl` | Alerts to develop the agent against (107) |
| `src/trace_ad/io.py`, `windows.py`, `features/` | Loading `obs/` streams, windows, features |
| `src/trace_ad/feature_sets.py`, `models.py` | Model inputs, and Isolation Forest fitting and scoring |
| `src/trace_ad/postprocess.py`, `detect.py` | Smoothing and flagging |
| `src/trace_ad/incidents.py`, `alerts.py` | Merging windows into alerts; the alert format and `validate()` |
| `models/` | Fitted models and `thresholds.json` |
| `config.yaml` | Data path, window size, which detector raises alerts |

**The agent must not read** `truth/`, an episode's `config.*` or `manifest.json`, batch-level
reports (`generation_plan.json`, `validation_report.json`, `realism_report.json`,
`batch4_acceptance.json`), or this project's `labels/` and `reports/`: they contain
the answers.

**To run the detector on one episode** (from `trace_anomaly_detection/`, Python 3.11, after `pip install -e .`):

```python
import json, joblib
from trace_ad import io
from trace_ad.alerts import build_alerts
from trace_ad.detect import run
from trace_ad.features import build_episode
from trace_ad.settings import load_settings

cfg = load_settings()
ep, root, models = "ep_0001", cfg["DATA_ROOT"], cfg["dirs"]["models"]
thresholds = json.loads((models / "thresholds.json").read_text())
bundles = {k: joblib.load(models / f"{k}.joblib") for k in ("fleet", "agv", "picker")}
tables = build_episode(io.load_observations(root, ep), ep, "validation",
                       io.load_meta(root, ep).duration_s, cfg["window_s"], cfg["stride_s"])
alerts = build_alerts(run(tables, thresholds, bundles, cfg["alert_sources"]),
                      bundles, thresholds, cfg)
```
