# TRACE anomaly detection

Detects two faults in warehouse robot data and writes **alerts** for the root-cause agent.
Data: **batch_004** (simulator revision 4).

| Fault | Raised by | Alert `entity_type` |
|---|---|---|
| AGV deadlock | Fleet **Isolation Forest (IF)**, trained only on normal episodes | `fleet` |
| Picker vacuum leak | Picker **IF**, trained only on normal episodes | `picker` |

Every alert comes from an IF ("all-IF"). Data is scored in 60 s windows, one every 15 s.
Consecutive flagged windows for the same entity become one alert. Rule R1 (blocking loop), R2
(failing grasps), the AGV IF and the earlier detectors are computed only for comparison in
the reports. They never raise alerts, so there are no `agv` alerts.

## For the agent builder: start here

1. Develop against **`alerts/validation.jsonl`**: 107 alerts, one JSON object per line. You
   can read it without installing anything.
2. For each alert, read raw records from `batch_004/data/<episode_id>/obs/` where
   `evidence_window.start_s <= time_s < evidence_window.end_s`.
3. Treat an alert as a reason to investigate, not a diagnosis. Some are false alarms, so
   the agent needs a way to conclude "no fault".

```python
import gzip, json
from pathlib import Path

DATA = Path("../../batch_004")  # run from trace_anomaly_detection/, or change this
alerts = [json.loads(line) for line in open("alerts/validation.jsonl")]
alert = alerts[0]

def evidence(alert, stream):
    path = DATA / "data" / alert["episode_id"] / "obs" / f"{stream}.jsonl.gz"
    window = alert["evidence_window"]
    with gzip.open(path, "rt") as f:
        records = [json.loads(line) for line in f]
    return [r for r in records if window["start_s"] <= r["time_s"] < window["end_s"]]

print(alert["alert_id"], len(evidence(alert, "RobotState")), "RobotState records")
```

## Alert format

A shortened example is below (the real alert has 13 `window_ids` and 3 `top_features`).
The format is **unchanged from v2**. Two fields now mean something different:
- **`rule_hits` is always `[]`**, because an IF raises every alert.
- **`max_score` and `threshold` matter on fleet alerts too.**

```json
{"alert_id": "ep_0001_a000", "episode_id": "ep_0001",
 "start_s": 1185.0, "end_s": 1425.0, "window_ids": ["ep_0001_w0079", "..."],
 "entity_type": "fleet", "entity_ids": ["fleet"],
 "implicated_robots": ["agv_1", "agv_2", "agv_4"],
 "max_score": 0.785, "threshold": 0.762, "rule_hits": [],
 "top_features": [{"name": "cycle_age_s", "value": 205.0, "robust_z": 196.17}],
 "evidence_window": {"start_s": 1065.0, "end_s": 1440.0}}
```

All times are simulation seconds from the start of the episode (`time_s` in the raw data).

| Field | Meaning |
|---|---|
| `alert_id` | Unique within one alert file. Numbers can change if the detector changes, so don't store them as permanent IDs. |
| `start_s` | Start of the first flagged window. **This is not when the fault started.** It can be up to 60 s before the fault. |
| `end_s` | End of the last flagged window. The picker's 2-window smoothing can keep an alert open one window (15 s) longer. |
| `window_ids` | The flagged windows. `w0093` covers `[93 * 15, 93 * 15 + 60)`. |
| `entity_type`, `entity_ids` | `fleet` with `["fleet"]`, or `picker` with `["picker_0"]`. `"fleet"` is a group, not a robot ID. |
| `implicated_robots` | Fleet: every AGV in a blocking loop at any point in the alert. If there was no loop, the AGVs blocking or blocked by another AGV. AGVs stuck behind the loop are not listed. Picker: `["picker_0"]`. |
| `rule_hits` | Always `[]`: an IF raised the alert. Kept for format compatibility. |
| `max_score`, `threshold` | Highest IF score in the alert and that entity type's IF threshold. The picker compares a 2-window moving average to the threshold, so a single window's score can be below it. The score is not a probability or a severity. Don't compare it across entity types. |
| `top_features` | Up to 3 features furthest from normal, each at its most extreme point in the alert. They are clues, **not causes**, and not a breakdown of the IF score. |
| `evidence_window` | Where to look: `[start_s - 120, end_s + 15]`, limited to the episode. The 120 s and 15 s are already included, so don't add them again. |

`robust_z` is `(value - train median) / train IQR`. If the IQR is zero, it uses the standard
deviation, then 1.0. Features use different scales, so use it as a rough guide. Feature
definitions are in `src/trace_ad/features/`.

**When an alert could first be raised:** `start_s + 60`, the end of its first flagged window.
These files are built after the episode ends, so `end_s`, `window_ids`, `max_score`,
`top_features`, `implicated_robots` and `evidence_window` can include later data. A live
system would not have it all when the alert is first raised.

## How the detector works

| | Fleet (deadlock) | Picker (vacuum leak) |
|---|---|---|
| Inputs (`src/trace_ad/feature_sets.py`) | `loop_blocking`: loop duration (`cycle_age_s`, `max_cycle_run_s`, `cycle_seconds`, `max_cycle_size`) and blocking (share of waiting caused by another AGV, edge persistence, blocking chain, open route requests) | `b002_p2`: grasp outcomes over the last 10 grasps and 5 minutes, failure streak, min pressure and time to seal over the last 5 grasps, in-window pressure, seal, force and torque |
| Post-processing (`postprocess.py`) | none | mean of the last 2 window scores |
| False-alarm budget used to set the threshold | 0.2/h | 0.3/h |

**Post-processing** uses only the current and earlier windows. **Thresholds** are the lowest
that keep false alarms within the budget, counted over every validation hour outside the
entity's own fault (+60 s), not just normal episodes. The feature set, post-processing and
budget were chosen by 5-fold cross-validation over validation episodes (`scripts/tune.py`;
targets in `config.yaml`).

Loop-duration features work now because batch_004 train contains harmless loops (2–25 s).
Deadlocks last 95 s or more, so **how long a loop lasts, not how many AGVs are in it**,
separates a deadlock from a harmless loop.

## What to expect from the alerts

batch_004 **test** split, scored once with everything frozen (`reports/eval_test.md`). The
test split has 25 deadlocks, 50 leaks (32 mild) and 15 normal episodes:

| | Deadlock (fleet IF) | Vacuum leak (picker IF) |
|---|---:|---:|
| Faults caught | 25/25 | 47/50 (mild: 29/32) |
| Latency after the fault starts, median / p90 | 27 / 35 s | 54 / 94 s |
| False alarms/h | 0.17 | 0.30 |
| **Total false alarms/h** | | **0.48** |

The validation cross-validation estimate was 0.49/h, so plan around **about 0.5/h**.

### Compared with the baselines (same test split, same scoring)

| | **all-IF** | R1 retuned | v2 retrained (R1 + picker IF) | earlier all-IF recipe retrained |
|---|---:|---:|---:|---:|
| Deadlocks caught / p90 | 25/25 / 35 s | 25/25 / 24 s | 25/25 / 24 s | 21/25 / 198 s |
| Leaks caught / p90 | 47/50 / 94 s | – | 41/50 / 91 s | 47/50 / 90 s |
| False alarms/h | **0.48** | 0.90 | 1.06 | 0.48 |

- **R1 is fastest on deadlocks but now raises false alarms on harmless loops.** At its old 5 s
  setting it raised 1.07 false alarms/h on normal validation episodes. Retuned to 10 s, it
  still raises 0.90/h.
- **The earlier all-IF recipe retrained** ties on false alarms but catches deadlocks very late. It
  lacks the loop-duration features.

### What the false alarms look like

On test, every fleet false alarm overlapped a harmless loop (`transient_cycle`), and 90% of
picker false alarms overlapped a burst of 2–3 bad seals (`imperfect_seal_burst`). On fleet
alerts, check whether the loop clears within about 25 s. On picker alerts, check whether
failures and weak suction continue past a short burst. `pressure_kpa_abs` is absolute: about
101 kPa is normal air pressure, and **lower means better suction**.

A picker alert's 2-window smoothing can merge with a nearby bad-seal burst, and one leak can
raise more than one alert (1.11 per leak on test), so group or deduplicate them.

## Don't leak the answers

The agent must not read anything that contains labels or results:

- `truth/`, `config.json`, `config.yaml` and `manifest.json` in each episode folder
- `generation_plan.json`, `validation_report.json`, `realism_report.json` and
  `batch4_acceptance.json`
- `labels/` and `reports/` in this project

Only evaluation code uses labels. The alerts contain none. The detector's data loader reads
`manifest.json` but returns only the duration, record counts and code hash. It reads
`batch_manifest.json` only to label reports with the batch.

## Limits

- **Very mild leaks are missed.** The misses are leaks of severity 0.20–0.23 (validation: 4
  of the 9 at 0.25 or below). No setting caught every leak within 0.5 false alarms/h.
- **Deadlock detection is about 10 s slower than R1.** R1 was ruled out by its false alarms
  on harmless loops.
- **Simulated data only.** Harmless loops here last at most 25 s and deadlocks at least 95 s.
  Real warehouses may not separate this cleanly.
- **The test split is now spent.** `scripts/evaluate.py` refuses to score it again. A new
  result needs a new batch.
- **Only these two faults are covered.** No alert does not mean nothing is wrong.

## Run it

You need Python 3.11. The models were saved with the package versions in
`requirements.lock.txt`. Only load `.joblib` files you trust, because loading one can run
code.

`config.yaml` expects `batch_004/` two levels up (`../../batch_004`). Otherwise set
`TRACE_DATA_ROOT`. Then, from `trace_anomaly_detection/`:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.lock.txt
pip install -e .
pytest -q
```

To rebuild everything (`features/` and `labels/` are not in git):

```bash
python scripts/build_features.py
python scripts/build_labels.py
python scripts/train.py        # all candidate IFs + baselines -> models/
python scripts/tune.py         # CV choice + thresholds -> models/, reports/tune_validation.md
python scripts/evaluate.py --split validation
```

Other scripts:
- `sweep_if.py`: v2-style raw-score IF sweep, for comparison.
- `evaluate.py --split validation --rules-only`: the rules-only report.

### Run the saved detector on one episode

```python
import json
import joblib
from trace_ad import io
from trace_ad.alerts import build_alerts
from trace_ad.detect import run
from trace_ad.features import build_episode
from trace_ad.settings import load_settings

cfg = load_settings()
episode, root, models = "ep_0001", cfg["DATA_ROOT"], cfg["dirs"]["models"]
thresholds = json.loads((models / "thresholds.json").read_text())
bundles = {k: joblib.load(models / f"{k}.joblib") for k in ("fleet", "agv", "picker")}

meta = io.load_meta(root, episode)
tables = build_episode(io.load_observations(root, episode), episode, "validation",
                       meta.duration_s, cfg["window_s"], cfg["stride_s"])
detections = run(tables, thresholds, bundles, cfg["alert_sources"])
alerts = build_alerts(detections, bundles, thresholds, cfg)
print(len(alerts), "alerts")
```

## Where things are

| Path | Contents |
|---|---|
| `alerts/validation.jsonl` | **Input for the agent** |
| `config.yaml` | Settings: `alert_sources`, tuning grid and targets, baselines |
| `models/` | Chosen IFs (`fleet`, `picker`, plus `agv` for comparison), `thresholds.json` (threshold, feature set and post-processing per entity), `candidates/`, `baselines/` |
| `src/trace_ad/feature_sets.py`, `postprocess.py` | IF inputs, and the smoothing and firing logic |
| `src/trace_ad/models.py`, `detect.py`, `thresholds.py` | IF fitting, detection, and budget thresholds with CV |
| `src/trace_ad/compare.py`, `baselines.py` | The shared scoring rules and the comparison detectors |
| `src/trace_ad/alerts.py` | Builds alerts and checks their format (`validate`) |
| `src/trace_ad/io.py`, `windows.py`, `features/` | Data loading (never reads `truth/`), windows and features |
| `src/trace_ad/labels.py` | Labels for tuning and evaluation. The only module that reads `truth/`. |
| `reports/tune_validation.md` | How the detector was chosen (CV) |
| `reports/eval_validation.md`, `reports/eval_test.md` | Full results with baselines (contain answers, so keep them away from the agent) |

**Changing the alerts:** fields and types are defined in `SCHEMA` and checked by `validate()`
in `src/trace_ad/alerts.py`. Extra or missing fields raise an error, so agree on any format
change with the agent builder first.
