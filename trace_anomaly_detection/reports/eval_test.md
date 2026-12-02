# Evaluation: test

- Episodes: {'deadlock': 25, 'normal': 15, 'vacuum_leak': 50}
- Batch: `master_seed=20261127` `simulator=6bd0df55b75e0bf42538e00e75056664e594ecc3fc797df511d52e955ea92e62`

> **Correction (after scoring):** the `agv` rows in sections 1 and 2 used `wait_for_cycle` as the AGVs in a deadlock. In batch_004 that field differs from the actual loop for 36 of 50 deadlocks; `labels.py` now uses `targets`. This changes only those AGV comparison rows. The fleet and picker results, the alerts, the thresholds and section 8 (where no detector raises AGV alerts) are unaffected. The test split was not scored again.

- Simulator `code_sha256`: 6bd0df55b75e0bf42538e00e75056664e594ecc3fc797df511d52e955ea92e62
- `git_sha` is null and the data schemas are `draft-1`.
- Frozen inputs (SHA-256 prefix): thresholds.json `2fdb3e6a8e2de1f9`, fleet.joblib `f03d19d581a71e72`, agv.joblib `b305589d5172eee3`, picker.joblib `60d36247e4d7634c`
- Rules: `{"r1_cycle_seconds": 10, "r1_min_cycle_size": 3, "r2_max_success_rate": 0.5, "r2_min_attempts": 2}`
- IF thresholds (flag when score > threshold): `{"fleet": {"threshold": 0.762305377941907, "feature_set": "loop_blocking", "post": {"smooth": 1, "k": 1, "n": 1, "hold": 0}, "budget_per_hour": 0.2, "cv": {"features": "loop_blocking", "smooth": 1, "k": 1, "n": 1, "hold": 0, "budget/h": 0.2, "caught": 25, "faults": 25, "mild": "-", "p50 s": 29.79999999999768, "p90 s": 35.55999999999917, "alerts/fault": 1.04, "false alarms": 12, "FA/h": 0.18877076150649555}, "f1_threshold": 0.7441324492542849}, "picker": {"threshold": 0.7168284502363378, "feature_set": "b002_p2", "post": {"smooth": 2, "k": 1, "n": 1, "hold": 0}, "budget_per_hour": 0.3, "cv": {"features": "b002_p2", "smooth": 2, "k": 1, "n": 1, "hold": 0, "budget/h": 0.3, "caught": 46, "faults": 50, "mild": "28/32", "p50 s": 55.0, "p90 s": 93.5, "alerts/fault": 1.1304347826086956, "false alarms": 19, "FA/h": 0.2988870390519513}, "f1_threshold": 0.7171821316475233}, "agv": {"threshold": 0.7001047457921996, "validation_false_alarms_per_hour": 0.9850746268656717, "f1_threshold": 0.7182712037592995}}`

## 1. Window level

Masked rows are excluded. Each row's negatives leave out the other fault's positives. `final` is what raises alerts (see `alert_sources` in config.yaml); `rules`, `if` and `combined` (either one) are comparisons. Only `rules` and `if` have their own scores, so only they have AUCs.

| entity   | fault       | detector                | pos   | n     | PR-AUC   | ROC-AUC   | precision   | recall   | F1    |
|:---------|:------------|:------------------------|:------|:------|:---------|:----------|:------------|:---------|:------|
| fleet    | deadlock    | rules                   | 261   | 15133 | 1.000    | 1.000     | 0.555       | 1.000    | 0.714 |
| fleet    | deadlock    | if                      | 261   | 15133 | 0.958    | 0.999     | 0.880       | 0.874    | 0.877 |
| fleet    | deadlock    | combined                | 261   | 15133 | -        | -         | 0.555       | 1.000    | 0.714 |
| fleet    | deadlock    | final                   | 261   | 15133 | -        | -         | 0.880       | 0.874    | 0.877 |
| fleet    | deadlock    | if @ max-F1 (reference) | 261   | 15133 | 0.958    | 0.999     | 0.791       | 1.000    | 0.883 |
| fleet    | vacuum_leak | rules                   | 626   | 15498 | 0.041    | 0.498     | 0.050       | 0.018    | 0.026 |
| fleet    | vacuum_leak | if                      | 626   | 15498 | 0.037    | 0.457     | 0.000       | 0.000    | 0.000 |
| fleet    | vacuum_leak | combined                | 626   | 15498 | -        | -         | 0.050       | 0.018    | 0.026 |
| fleet    | vacuum_leak | final                   | 626   | 15498 | -        | -         | 0.000       | 0.000    | 0.000 |
| fleet    | vacuum_leak | if @ max-F1 (reference) | 626   | 15498 | 0.037    | 0.457     | 0.055       | 0.006    | 0.011 |
| agv      | deadlock    | if                      | 805   | 79942 | 0.513    | 0.933     | 0.627       | 0.728    | 0.674 |
| agv      | deadlock    | combined                | 805   | 79942 | -        | -         | 0.627       | 0.728    | 0.674 |
| agv      | deadlock    | if @ max-F1 (reference) | 805   | 79942 | 0.513    | 0.933     | 0.705       | 0.682    | 0.693 |
| picker   | vacuum_leak | rules                   | 626   | 15859 | 0.729    | 0.922     | 0.648       | 0.740    | 0.691 |
| picker   | vacuum_leak | if                      | 626   | 15859 | 0.842    | 0.978     | 0.929       | 0.693    | 0.794 |
| picker   | vacuum_leak | combined                | 626   | 15859 | -        | -         | 0.651       | 0.757    | 0.700 |
| picker   | vacuum_leak | final                   | 626   | 15859 | -        | -         | 0.929       | 0.693    | 0.794 |
| picker   | vacuum_leak | if @ max-F1 (reference) | 626   | 15859 | 0.842    | 0.978     | 0.866       | 0.704    | 0.777 |

## 2. Event level

A fault counts as detected if, on a matching entity, an alert's first flagged window ends in `(t0, actual_end_s + 60)`. Latency is that `window_end - t0`. `already active` counts faults with an alert raised at or before t0 and still on afterwards; that alert earns no credit. `<50% first overlap` counts detections whose first window is under half fault. Those include real fast detections and possible lucky false alarms. `system` accepts any matching entity. Times are in seconds. Time from the first failed grasp is approximate: that failure can be an ordinary one, and the value can be negative.

| fault       | entity   | detector   | faults   | detected   | rate   | already active   | <50% first overlap   | latency median   | latency p90   | from 1st failed grasp median   | from 1st failed grasp p90   |
|:------------|:---------|:-----------|:---------|:-----------|:-------|:-----------------|:---------------------|:-----------------|:--------------|:-------------------------------|:----------------------------|
| deadlock    | fleet    | rules      | 25       | 25         | 1.00   | 0                | 25                   | 17.60            | 24.24         | -                              | -                           |
| deadlock    | fleet    | if         | 25       | 25         | 1.00   | 0                | 14                   | 26.70            | 34.88         | -                              | -                           |
| deadlock    | fleet    | combined   | 25       | 25         | 1.00   | 0                | 25                   | 17.60            | 24.24         | -                              | -                           |
| deadlock    | fleet    | final      | 25       | 25         | 1.00   | 0                | 14                   | 26.70            | 34.88         | -                              | -                           |
| deadlock    | agv      | if         | 25       | 25         | 1.00   | 0                | 21                   | 24.00            | 30.64         | -                              | -                           |
| deadlock    | agv      | combined   | 25       | 25         | 1.00   | 0                | 21                   | 24.00            | 30.64         | -                              | -                           |
| deadlock    | system   | rules      | 25       | 25         | 1.00   | 0                | 25                   | 17.60            | 24.24         | -                              | -                           |
| deadlock    | system   | if         | 25       | 25         | 1.00   | 0                | 21                   | 24.00            | 30.64         | -                              | -                           |
| deadlock    | system   | combined   | 25       | 25         | 1.00   | 0                | 25                   | 17.00            | 23.80         | -                              | -                           |
| deadlock    | system   | final      | 25       | 25         | 1.00   | 0                | 14                   | 26.70            | 34.88         | -                              | -                           |
| vacuum_leak | fleet    | rules      | 50       | 3          | 0.06   | 2                | 0                    | 119.00           | 153.40        | 95.80                          | 135.12                      |
| vacuum_leak | fleet    | if         | 50       | 0          | 0.00   | 0                | 0                    | -                | -             | -                              | -                           |
| vacuum_leak | fleet    | combined   | 50       | 3          | 0.06   | 2                | 0                    | 119.00           | 153.40        | 95.80                          | 135.12                      |
| vacuum_leak | fleet    | final      | 50       | 0          | 0.00   | 0                | 0                    | -                | -             | -                              | -                           |
| vacuum_leak | picker   | rules      | 50       | 48         | 0.96   | 0                | 15                   | 43.00            | 68.00         | 13.62                          | 25.13                       |
| vacuum_leak | picker   | if         | 50       | 47         | 0.94   | 0                | 2                    | 54.00            | 94.00         | 27.30                          | 47.19                       |
| vacuum_leak | picker   | combined   | 50       | 48         | 0.96   | 0                | 15                   | 43.00            | 68.00         | 13.62                          | 25.13                       |
| vacuum_leak | picker   | final      | 50       | 47         | 0.94   | 0                | 2                    | 54.00            | 94.00         | 27.30                          | 47.19                       |
| vacuum_leak | system   | rules      | 50       | 48         | 0.96   | 2                | 15                   | 43.00            | 68.00         | 13.62                          | 25.13                       |
| vacuum_leak | system   | if         | 50       | 47         | 0.94   | 0                | 2                    | 54.00            | 94.00         | 27.30                          | 47.19                       |
| vacuum_leak | system   | combined   | 50       | 48         | 0.96   | 2                | 15                   | 43.00            | 68.00         | 13.62                          | 25.13                       |
| vacuum_leak | system   | final      | 50       | 47         | 0.94   | 0                | 2                    | 54.00            | 94.00         | 27.30                          | 47.19                       |

## 3. Slices (system level)

| fault       | slice     | detector   | faults   | detected   | rate   | latency median   | latency p90   |
|:------------|:----------|:-----------|:---------|:-----------|:-------|:-----------------|:--------------|
| deadlock    | <120 s    | rules      | 5        | 5          | 1.00   | 19.70            | 22.14         |
| deadlock    | 120-180 s | rules      | 13       | 13         | 1.00   | 16.70            | 24.80         |
| deadlock    | >180 s    | rules      | 7        | 7          | 1.00   | 17.60            | 23.44         |
| deadlock    | <120 s    | if         | 5        | 5          | 1.00   | 22.30            | 31.24         |
| deadlock    | 120-180 s | if         | 13       | 13         | 1.00   | 25.00            | 30.20         |
| deadlock    | >180 s    | if         | 7        | 7          | 1.00   | 23.40            | 26.02         |
| deadlock    | <120 s    | combined   | 5        | 5          | 1.00   | 19.70            | 22.14         |
| deadlock    | 120-180 s | combined   | 13       | 13         | 1.00   | 16.00            | 24.32         |
| deadlock    | >180 s    | combined   | 7        | 7          | 1.00   | 17.60            | 23.44         |
| deadlock    | <120 s    | final      | 5        | 5          | 1.00   | 32.00            | 36.02         |
| deadlock    | 120-180 s | final      | 13       | 13         | 1.00   | 26.70            | 34.34         |
| deadlock    | >180 s    | final      | 7        | 7          | 1.00   | 25.70            | 31.58         |
| vacuum_leak | 0.2-0.4   | rules      | 30       | 28         | 0.93   | 50.00            | 72.50         |
| vacuum_leak | 0.4-0.7   | rules      | 10       | 10         | 1.00   | 30.50            | 49.30         |
| vacuum_leak | 0.7-1.0   | rules      | 10       | 10         | 1.00   | 26.50            | 49.20         |
| vacuum_leak | 0.2-0.4   | if         | 30       | 27         | 0.90   | 68.00            | 104.40        |
| vacuum_leak | 0.4-0.7   | if         | 10       | 10         | 1.00   | 45.50            | 62.80         |
| vacuum_leak | 0.7-1.0   | if         | 10       | 10         | 1.00   | 38.50            | 50.70         |
| vacuum_leak | 0.2-0.4   | combined   | 30       | 28         | 0.93   | 50.00            | 72.50         |
| vacuum_leak | 0.4-0.7   | combined   | 10       | 10         | 1.00   | 30.50            | 49.30         |
| vacuum_leak | 0.7-1.0   | combined   | 10       | 10         | 1.00   | 26.50            | 49.20         |
| vacuum_leak | 0.2-0.4   | final      | 30       | 27         | 0.90   | 68.00            | 104.40        |
| vacuum_leak | 0.4-0.7   | final      | 10       | 10         | 1.00   | 45.50            | 62.80         |
| vacuum_leak | 0.7-1.0   | final      | 10       | 10         | 1.00   | 38.50            | 50.70         |

## 4. False alarms on normal episodes

15 episodes, 11.67 hours. The IF limits are set per entity type on validation (see config.yaml). Rates here are on the same data, so expect higher rates on new data. Rules and combined rates are not capped.

| detector   | fleet /h   | agv /h   | picker /h   | total /h   |
|:-----------|:-----------|:---------|:------------|:-----------|
| rules      | 0.86       | -        | 2.23        | 3.09       |
| if         | 0.09       | 0.94     | 0.34        | 1.37       |
| combined   | 0.86       | 0.94     | 2.31        | 4.11       |
| final      | 0.09       | -        | 0.34        | 0.43       |

### By confounder

Based on the window that triggered each alert, which is as long as the background windows. An alert can overlap several types. Compare `% of alerts` with `% of all windows`: similar values suggest coincidence. Robots match by target; fleet matches any target.

**fleet, final** (1 alerts)

| confounder               | alerts   | alerts/h   | % of alerts   | % of all windows   |
|:-------------------------|:---------|:-----------|:--------------|:-------------------|
| dispatch_clearance_delay | 1        | 0.09       | 100.00        | 76.62              |
| imperfect_seal           | 0        | 0.00       | 0.00          | 7.11               |
| imperfect_seal_burst     | 0        | 0.00       | 0.00          | 5.15               |
| low_confidence_detection | 0        | 0.00       | 0.00          | 13.83              |
| network_dip              | 1        | 0.09       | 100.00        | 99.96              |
| transient_congestion     | 1        | 0.09       | 100.00        | 78.37              |
| transient_cycle          | 1        | 0.09       | 100.00        | 3.99               |
| none                     | 0        | 0.00       | 0.00          | 0.00               |

**picker, final** (4 alerts)

| confounder               | alerts   | alerts/h   | % of alerts   | % of all windows   |
|:-------------------------|:---------|:-----------|:--------------|:-------------------|
| imperfect_seal           | 0        | 0.00       | 0.00          | 7.11               |
| imperfect_seal_burst     | 3        | 0.26       | 75.00         | 5.15               |
| low_confidence_detection | 0        | 0.00       | 0.00          | 13.83              |
| network_dip              | 0        | 0.00       | 0.00          | 71.22              |
| none                     | 1        | 0.09       | 25.00         | 21.71              |

## 5. Plots

![PR curves](plots/pr_test.png)

![normal timeline](plots/timeline_test_normal.png)

![deadlock timeline](plots/timeline_test_deadlock.png)

![vacuum_leak timeline](plots/timeline_test_vacuum_leak.png)

## Features the IF cannot use

IF cannot split on a feature that is constant in train, so those are left out of its inputs.

| entity   | feature set   | inputs   | constant in train                   |
|:---------|:--------------|:---------|:------------------------------------|
| fleet    | loop_blocking | 11       | frac_wait_other_blocker             |
| agv      | all           | 17       | frac_disconnected                   |
| picker   | b002_p2       | 14       | n_slip, max_slip, frac_disconnected |

## 8. Comparison: all-IF vs baselines

Every detector is frozen: nothing was fit or tuned on this split. Same rules for every detector: an alert detects a fault if its entity matches (fleet or an AGV in the loop for deadlocks, picker for leaks) and its first window ends in (t0, end + 60 s); everything else is a false alarm, over all hours outside faults (+60 s).

| metric               | all-IF (this detector)   | R1 (retuned)   | v2 (R1 + picker IF, retrained)   | all-IF batch_002 (frozen)   | all-IF batch_002 recipe (retrained)   |
|:---------------------|:-------------------------|:---------------|:---------------------------------|:----------------------------|:--------------------------------------|
| deadlock caught      | 25/25                    | 25/25          | 25/25                            | 17/25                       | 21/25                                 |
| deadlock p50 s       | 26.70                    | 17.60          | 17.60                            | 24.40                       | 131.70                                |
| deadlock p90 s       | 34.88                    | 24.24          | 24.24                            | 46.64                       | 197.60                                |
| alerts per deadlock  | 1.12                     | 1.00           | 1.00                             | 1.00                        | 1.19                                  |
| leak caught          | 47/50                    | 0/50           | 41/50                            | 48/50                       | 47/50                                 |
| leak p50 s           | 54.00                    | -              | 50.00                            | 48.00                       | 48.00                                 |
| leak p90 s           | 94.00                    | -              | 91.00                            | 89.20                       | 89.60                                 |
| mild leaks caught    | 29/32                    | 0/32           | 23/32                            | 30/32                       | 29/32                                 |
| alerts per leak      | 1.11                     | -              | 1.22                             | 1.04                        | 1.02                                  |
| false alarms         | 30                       | 57             | 67                               | 485                         | 30                                    |
| FA/h                 | 0.48                     | 0.90           | 1.06                             | 7.69                        | 0.48                                  |
| FA/h normal episodes | 0.43                     | 0.86           | 1.11                             | 6.94                        | 0.51                                  |
| alerts               | 110                      | 82             | 142                              | 560                         | 103                                   |

### False alarms by entity

| detector                            | entity   | alerts   | false alarms   | FA/h   | FA/h normal episodes   |
|:------------------------------------|:---------|:---------|:---------------|:-------|:-----------------------|
| all-IF (this detector)              | fleet    | 39       | 11             | 0.17   | 0.09                   |
| all-IF (this detector)              | picker   | 71       | 19             | 0.30   | 0.34                   |
| R1 (retuned)                        | fleet    | 82       | 57             | 0.90   | 0.86                   |
| v2 (R1 + picker IF, retrained)      | fleet    | 82       | 57             | 0.90   | 0.86                   |
| v2 (R1 + picker IF, retrained)      | picker   | 60       | 10             | 0.16   | 0.26                   |
| all-IF batch_002 (frozen)           | fleet    | 480      | 455            | 7.21   | 6.43                   |
| all-IF batch_002 (frozen)           | picker   | 80       | 30             | 0.48   | 0.51                   |
| all-IF batch_002 recipe (retrained) | fleet    | 29       | 4              | 0.06   | 0.00                   |
| all-IF batch_002 recipe (retrained) | picker   | 74       | 26             | 0.41   | 0.51                   |

### fleet: confounders behind all-IF false alarms

| confounder               | false alarms   | % of false alarms   | % of all windows   |
|:-------------------------|:---------------|:--------------------|:-------------------|
| network_dip              | 11             | 100.0               | 99.9               |
| transient_cycle          | 11             | 100.0               | 4.0                |
| transient_congestion     | 9              | 81.8                | 78.9               |
| dispatch_clearance_delay | 8              | 72.7                | 80.0               |
| imperfect_seal_burst     | 1              | 9.1                 | 5.5                |

### picker: confounders behind all-IF false alarms

| confounder               | false alarms   | % of false alarms   | % of all windows   |
|:-------------------------|:---------------|:--------------------|:-------------------|
| imperfect_seal_burst     | 17             | 89.5                | 5.5                |
| network_dip              | 13             | 68.4                | 70.1               |
| low_confidence_detection | 3              | 15.8                | 13.7               |
| none                     | 2              | 10.5                | 22.6               |
| imperfect_seal           | 1              | 5.3                 | 7.7                |

