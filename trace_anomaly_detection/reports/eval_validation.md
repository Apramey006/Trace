# Evaluation: validation

- Episodes: {'deadlock': 25, 'normal': 15, 'vacuum_leak': 50}
- Batch: `master_seed=20261127` `simulator=6bd0df55b75e0bf42538e00e75056664e594ecc3fc797df511d52e955ea92e62`
- Simulator `code_sha256`: 6bd0df55b75e0bf42538e00e75056664e594ecc3fc797df511d52e955ea92e62
- `git_sha` is null and the data schemas are `draft-1`.
- Frozen inputs (SHA-256 prefix): thresholds.json `81680ea03cdab912`, fleet.joblib `f03d19d581a71e72`, agv.joblib `b305589d5172eee3`, picker.joblib `60d36247e4d7634c`
- Rules: `{"r1_cycle_seconds": 10, "r1_min_cycle_size": 3, "r2_max_success_rate": 0.5, "r2_min_attempts": 2}`
- IF thresholds (flag when score > threshold): `{"fleet": {"threshold": 0.762305377941907, "feature_set": "loop_blocking", "post": {"smooth": 1, "k": 1, "n": 1, "hold": 0}, "budget_per_hour": 0.2, "cv": {"features": "loop_blocking", "smooth": 1, "k": 1, "n": 1, "hold": 0, "budget/h": 0.2, "caught": 25, "faults": 25, "mild": "-", "p50 s": 29.79999999999768, "p90 s": 35.55999999999917, "alerts/fault": 1.04, "false alarms": 12, "FA/h": 0.18877076150649555}, "f1_threshold": 0.7441324492542849}, "picker": {"threshold": 0.7168284502363378, "feature_set": "b002_p2", "post": {"smooth": 2, "k": 1, "n": 1, "hold": 0}, "budget_per_hour": 0.3, "cv": {"features": "b002_p2", "smooth": 2, "k": 1, "n": 1, "hold": 0, "budget/h": 0.3, "caught": 46, "faults": 50, "mild": "28/32", "p50 s": 55.0, "p90 s": 93.5, "alerts/fault": 1.1304347826086956, "false alarms": 19, "FA/h": 0.2988870390519513}, "f1_threshold": 0.7171821316475233}, "agv": {"threshold": 0.7001047457921996, "validation_false_alarms_per_hour": 0.9850746268656717, "f1_threshold": 0.7112375882504559}}`

## 1. Window level

Masked rows are excluded. Each row's negatives leave out the other fault's positives. `final` is what raises alerts (see `alert_sources` in config.yaml); `rules`, `if` and `combined` (either one) are comparisons. Only `rules` and `if` have their own scores, so only they have AUCs.

| entity   | fault       | detector                | pos   | n     | PR-AUC   | ROC-AUC   | precision   | recall   | F1    |
|:---------|:------------|:------------------------|:------|:------|:---------|:----------|:------------|:---------|:------|
| fleet    | deadlock    | rules                   | 291   | 15281 | 1.000    | 1.000     | 0.563       | 1.000    | 0.720 |
| fleet    | deadlock    | if                      | 291   | 15281 | 0.913    | 0.999     | 0.910       | 0.900    | 0.905 |
| fleet    | deadlock    | combined                | 291   | 15281 | -        | -         | 0.563       | 1.000    | 0.720 |
| fleet    | deadlock    | final                   | 291   | 15281 | -        | -         | 0.910       | 0.900    | 0.905 |
| fleet    | deadlock    | if @ max-F1 (reference) | 291   | 15281 | 0.913    | 0.999     | 0.827       | 1.000    | 0.905 |
| fleet    | vacuum_leak | rules                   | 597   | 15587 | 0.040    | 0.507     | 0.058       | 0.023    | 0.033 |
| fleet    | vacuum_leak | if                      | 597   | 15587 | 0.032    | 0.410     | 0.071       | 0.003    | 0.006 |
| fleet    | vacuum_leak | combined                | 597   | 15587 | -        | -         | 0.058       | 0.023    | 0.033 |
| fleet    | vacuum_leak | final                   | 597   | 15587 | -        | -         | 0.071       | 0.003    | 0.006 |
| fleet    | vacuum_leak | if @ max-F1 (reference) | 597   | 15587 | 0.032    | 0.410     | 0.103       | 0.012    | 0.021 |
| agv      | deadlock    | if                      | 873   | 80550 | 0.978    | 1.000     | 0.845       | 1.000    | 0.916 |
| agv      | deadlock    | combined                | 873   | 80550 | -        | -         | 0.845       | 1.000    | 0.916 |
| agv      | deadlock    | if @ max-F1 (reference) | 873   | 80550 | 0.978    | 1.000     | 0.929       | 0.994    | 0.961 |
| picker   | vacuum_leak | rules                   | 597   | 15978 | 0.693    | 0.912     | 0.605       | 0.707    | 0.652 |
| picker   | vacuum_leak | if                      | 597   | 15978 | 0.818    | 0.977     | 0.924       | 0.631    | 0.750 |
| picker   | vacuum_leak | combined                | 597   | 15978 | -        | -         | 0.610       | 0.722    | 0.661 |
| picker   | vacuum_leak | final                   | 597   | 15978 | -        | -         | 0.924       | 0.631    | 0.750 |
| picker   | vacuum_leak | if @ max-F1 (reference) | 597   | 15978 | 0.818    | 0.977     | 0.860       | 0.658    | 0.746 |

## 2. Event level

A fault counts as detected if, on a matching entity, an alert's first flagged window ends in `(t0, actual_end_s + 60)`. Latency is that `window_end - t0`. `already active` counts faults with an alert raised at or before t0 and still on afterwards; that alert earns no credit. `<50% first overlap` counts detections whose first window is under half fault. Those include real fast detections and possible lucky false alarms. `system` accepts any matching entity. Times are in seconds. Time from the first failed grasp is approximate: that failure can be an ordinary one, and the value can be negative.

| fault       | entity   | detector   | faults   | detected   | rate   | already active   | <50% first overlap   | latency median   | latency p90   | from 1st failed grasp median   | from 1st failed grasp p90   |
|:------------|:---------|:-----------|:---------|:-----------|:-------|:-----------------|:---------------------|:-----------------|:--------------|:-------------------------------|:----------------------------|
| deadlock    | fleet    | rules      | 25       | 25         | 1.00   | 0                | 25                   | 17.00            | 23.60         | -                              | -                           |
| deadlock    | fleet    | if         | 25       | 25         | 1.00   | 0                | 14                   | 29.80            | 35.56         | -                              | -                           |
| deadlock    | fleet    | combined   | 25       | 25         | 1.00   | 0                | 25                   | 17.00            | 23.60         | -                              | -                           |
| deadlock    | fleet    | final      | 25       | 25         | 1.00   | 0                | 14                   | 29.80            | 35.56         | -                              | -                           |
| deadlock    | agv      | if         | 25       | 25         | 1.00   | 0                | 19                   | 26.00            | 31.60         | -                              | -                           |
| deadlock    | agv      | combined   | 25       | 25         | 1.00   | 0                | 19                   | 26.00            | 31.60         | -                              | -                           |
| deadlock    | system   | rules      | 25       | 25         | 1.00   | 0                | 25                   | 17.00            | 23.60         | -                              | -                           |
| deadlock    | system   | if         | 25       | 25         | 1.00   | 0                | 19                   | 26.00            | 31.60         | -                              | -                           |
| deadlock    | system   | combined   | 25       | 25         | 1.00   | 0                | 25                   | 17.00            | 23.60         | -                              | -                           |
| deadlock    | system   | final      | 25       | 25         | 1.00   | 0                | 14                   | 29.80            | 35.56         | -                              | -                           |
| vacuum_leak | fleet    | rules      | 50       | 5          | 0.10   | 1                | 0                    | 159.00           | 218.40        | 114.05                         | 168.69                      |
| vacuum_leak | fleet    | if         | 50       | 1          | 0.02   | 0                | 0                    | 98.00            | 98.00         | 75.95                          | 75.95                       |
| vacuum_leak | fleet    | combined   | 50       | 5          | 0.10   | 1                | 0                    | 159.00           | 218.40        | 114.05                         | 168.69                      |
| vacuum_leak | fleet    | final      | 50       | 1          | 0.02   | 0                | 0                    | 98.00            | 98.00         | 75.95                          | 75.95                       |
| vacuum_leak | picker   | rules      | 50       | 49         | 0.98   | 0                | 11                   | 41.00            | 78.20         | 11.30                          | 30.75                       |
| vacuum_leak | picker   | if         | 50       | 46         | 0.92   | 0                | 1                    | 55.00            | 93.50         | 23.88                          | 49.50                       |
| vacuum_leak | picker   | combined   | 50       | 49         | 0.98   | 0                | 11                   | 41.00            | 78.20         | 11.30                          | 30.75                       |
| vacuum_leak | picker   | final      | 50       | 46         | 0.92   | 0                | 1                    | 55.00            | 93.50         | 23.88                          | 49.50                       |
| vacuum_leak | system   | rules      | 50       | 49         | 0.98   | 1                | 11                   | 41.00            | 78.20         | 11.30                          | 30.75                       |
| vacuum_leak | system   | if         | 50       | 46         | 0.92   | 0                | 1                    | 55.00            | 93.50         | 23.88                          | 49.50                       |
| vacuum_leak | system   | combined   | 50       | 49         | 0.98   | 1                | 11                   | 41.00            | 78.20         | 11.30                          | 30.75                       |
| vacuum_leak | system   | final      | 50       | 46         | 0.92   | 0                | 1                    | 55.00            | 93.50         | 23.88                          | 49.50                       |

## 3. Slices (system level)

| fault       | slice     | detector   | faults   | detected   | rate   | latency median   | latency p90   |
|:------------|:----------|:-----------|:---------|:-----------|:-------|:-----------------|:--------------|
| deadlock    | <120 s    | rules      | 3        | 3          | 1.00   | 17.50            | 21.90         |
| deadlock    | 120-180 s | rules      | 9        | 9          | 1.00   | 15.40            | 21.46         |
| deadlock    | >180 s    | rules      | 13       | 13         | 1.00   | 18.00            | 23.96         |
| deadlock    | <120 s    | if         | 3        | 3          | 1.00   | 29.80            | 31.96         |
| deadlock    | 120-180 s | if         | 9        | 9          | 1.00   | 26.00            | 30.72         |
| deadlock    | >180 s    | if         | 13       | 13         | 1.00   | 25.70            | 30.92         |
| deadlock    | <120 s    | combined   | 3        | 3          | 1.00   | 17.50            | 21.90         |
| deadlock    | 120-180 s | combined   | 9        | 9          | 1.00   | 15.40            | 21.46         |
| deadlock    | >180 s    | combined   | 13       | 13         | 1.00   | 18.00            | 23.96         |
| deadlock    | <120 s    | final      | 3        | 3          | 1.00   | 32.50            | 36.90         |
| deadlock    | 120-180 s | final      | 9        | 9          | 1.00   | 29.90            | 35.12         |
| deadlock    | >180 s    | final      | 13       | 13         | 1.00   | 27.00            | 33.40         |
| vacuum_leak | 0.2-0.4   | rules      | 30       | 29         | 0.97   | 45.00            | 108.40        |
| vacuum_leak | 0.4-0.7   | rules      | 10       | 10         | 1.00   | 39.00            | 66.70         |
| vacuum_leak | 0.7-1.0   | rules      | 10       | 10         | 1.00   | 30.50            | 58.30         |
| vacuum_leak | 0.2-0.4   | if         | 30       | 26         | 0.87   | 61.50            | 120.50        |
| vacuum_leak | 0.4-0.7   | if         | 10       | 10         | 1.00   | 53.00            | 73.80         |
| vacuum_leak | 0.7-1.0   | if         | 10       | 10         | 1.00   | 45.50            | 69.70         |
| vacuum_leak | 0.2-0.4   | combined   | 30       | 29         | 0.97   | 45.00            | 108.40        |
| vacuum_leak | 0.4-0.7   | combined   | 10       | 10         | 1.00   | 39.00            | 66.70         |
| vacuum_leak | 0.7-1.0   | combined   | 10       | 10         | 1.00   | 30.50            | 58.30         |
| vacuum_leak | 0.2-0.4   | final      | 30       | 26         | 0.87   | 61.50            | 120.50        |
| vacuum_leak | 0.4-0.7   | final      | 10       | 10         | 1.00   | 53.00            | 73.80         |
| vacuum_leak | 0.7-1.0   | final      | 10       | 10         | 1.00   | 45.50            | 69.70         |

## 4. False alarms on normal episodes

15 episodes, 11.17 hours. The IF limits are set per entity type on validation (see config.yaml). Rates here are on the same data, so expect higher rates on new data. Rules and combined rates are not capped.

| detector   | fleet /h   | agv /h   | picker /h   | total /h   |
|:-----------|:-----------|:---------|:------------|:-----------|
| rules      | 0.72       | -        | 1.88        | 2.60       |
| if         | 0.09       | 0.99     | 0.09        | 1.16       |
| combined   | 0.72       | 0.99     | 1.88        | 3.58       |
| final      | 0.09       | -        | 0.09        | 0.18       |

### By confounder

Based on the window that triggered each alert, which is as long as the background windows. An alert can overlap several types. Compare `% of alerts` with `% of all windows`: similar values suggest coincidence. Robots match by target; fleet matches any target.

**fleet, final** (1 alerts)

| confounder               | alerts   | alerts/h   | % of alerts   | % of all windows   |
|:-------------------------|:---------|:-----------|:--------------|:-------------------|
| dispatch_clearance_delay | 0        | 0.00       | 0.00          | 79.39              |
| imperfect_seal           | 0        | 0.00       | 0.00          | 7.78               |
| imperfect_seal_burst     | 0        | 0.00       | 0.00          | 5.54               |
| low_confidence_detection | 0        | 0.00       | 0.00          | 14.69              |
| network_dip              | 1        | 0.09       | 100.00        | 99.96              |
| transient_congestion     | 0        | 0.00       | 0.00          | 75.67              |
| transient_cycle          | 1        | 0.09       | 100.00        | 4.02               |
| none                     | 0        | 0.00       | 0.00          | 0.04               |

**picker, final** (1 alerts)

| confounder               | alerts   | alerts/h   | % of alerts   | % of all windows   |
|:-------------------------|:---------|:-----------|:--------------|:-------------------|
| imperfect_seal           | 0        | 0.00       | 0.00          | 7.78               |
| imperfect_seal_burst     | 1        | 0.09       | 100.00        | 5.54               |
| low_confidence_detection | 0        | 0.00       | 0.00          | 14.69              |
| network_dip              | 1        | 0.09       | 100.00        | 70.59              |
| none                     | 0        | 0.00       | 0.00          | 21.67              |

## 5. Plots

![PR curves](plots/pr_validation.png)

![normal timeline](plots/timeline_validation_normal.png)

![deadlock timeline](plots/timeline_validation_deadlock.png)

![vacuum_leak timeline](plots/timeline_validation_vacuum_leak.png)

## 6. Rule sweeps (validation)

R1: 30 cycle-seconds is the baseline. The selected value has the most detections within 1 false alarm/h, then the lowest median latency. R2 is fixed at 0.5.

**R1, minimum cycle-seconds**

| threshold   | min size   | faults   | detected   | already active   | <50% first overlap   | latency median   | latency p90   | false alarms/h   |
|:------------|:-----------|:---------|:-----------|:-----------------|:---------------------|:-----------------|:--------------|:-----------------|
| 5           | 2          | 25       | 25         | 0                | 25                   | 12.00            | 17.80         | 1.43             |
| 10          | 2          | 25       | 25         | 0                | 25                   | 17.00            | 23.60         | 0.99             |
| 20          | 2          | 25       | 25         | 0                | 17                   | 27.00            | 32.80         | 0.27             |
| 30          | 2          | 25       | 25         | 0                | 0                    | 38.30            | 43.28         | 0.00             |
| 40          | 2          | 25       | 25         | 0                | 0                    | 47.00            | 53.60         | 0.00             |
| 5           | 3          | 25       | 25         | 0                | 25                   | 12.00            | 17.80         | 1.07             |
| 10          | 3          | 25       | 25         | 0                | 25                   | 17.00            | 23.60         | 0.72             |
| 20          | 3          | 25       | 25         | 0                | 17                   | 27.00            | 32.80         | 0.18             |
| 30          | 3          | 25       | 25         | 0                | 0                    | 38.30            | 43.28         | 0.00             |
| 40          | 3          | 25       | 25         | 0                | 0                    | 47.00            | 53.60         | 0.00             |

**R2, maximum success rate**

| threshold   | faults   | detected   | already active   | <50% first overlap   | latency median   | latency p90   | false alarms/h   |
|:------------|:---------|:-----------|:-----------------|:---------------------|:-----------------|:--------------|:-----------------|
| 0.00        | 50       | 34         | 0                | 2                    | 61.00            | 75.00         | 0.00             |
| 0.25        | 50       | 43         | 0                | 4                    | 50.00            | 97.80         | 0.45             |
| 0.34        | 50       | 45         | 0                | 6                    | 47.00            | 106.00        | 0.72             |
| 0.50        | 50       | 49         | 0                | 11                   | 41.00            | 78.20         | 1.88             |
| 0.67        | 50       | 48         | 1                | 14                   | 38.50            | 71.30         | 3.94             |
| 0.75        | 50       | 48         | 2                | 14                   | 37.50            | 67.50         | 5.28             |

## 7. Shortcut check (validation)

ROC-AUC of each feature alone, whichever direction separates better. Flagged features nearly solve the task by themselves.

| entity   | fault       | feature                   | AUC   | direction   | flag   |
|:---------|:------------|:--------------------------|:------|:------------|:-------|
| agv      | deadlock    | max_blocked_persistence_s | 1.000 | high        | >0.99  |
| agv      | deadlock    | in_cycle_seconds          | 1.000 | high        | >0.99  |
| agv      | deadlock    | max_cycle_run_s           | 1.000 | high        | >0.99  |
| agv      | deadlock    | max_wait_s                | 0.953 | high        |        |
| agv      | deadlock    | frac_waiting              | 0.952 | high        |        |
| agv      | deadlock    | frac_stopped              | 0.952 | high        |        |
| agv      | deadlock    | n_task_delayed            | 0.950 | high        |        |
| agv      | deadlock    | cycle_age_s               | 0.917 | high        |        |
| agv      | deadlock    | mean_speed                | 0.875 | low         |        |
| agv      | deadlock    | n_task_completed          | 0.863 | low         |        |
| agv      | deadlock    | n_distinct_blockers       | 0.790 | high        |        |
| agv      | deadlock    | n_task_failed             | 0.578 | high        |        |
| agv      | deadlock    | n_stall_events            | 0.539 | high        |        |
| agv      | deadlock    | mean_packet_loss          | 0.516 | high        |        |
| agv      | deadlock    | max_latency_ms            | 0.512 | high        |        |
| agv      | deadlock    | min_rssi_dbm              | 0.512 | low         |        |
| agv      | deadlock    | mean_latency_ms           | 0.505 | low         |        |
| agv      | deadlock    | frac_disconnected         | 0.500 | high        |        |
| fleet    | deadlock    | max_edge_persistence_s    | 1.000 | high        | >0.99  |
| fleet    | deadlock    | cycle_seconds             | 1.000 | high        | >0.99  |
| fleet    | deadlock    | chained_seconds           | 1.000 | high        | >0.99  |
| fleet    | deadlock    | max_chained_run_s         | 1.000 | high        | >0.99  |
| fleet    | deadlock    | max_cycle_run_s           | 1.000 | high        | >0.99  |
| fleet    | deadlock    | frac_wait_agv_blocker     | 1.000 | high        | >0.99  |
| fleet    | deadlock    | frac_agv_waiting          | 0.981 | high        |        |
| fleet    | deadlock    | frac_agv_stopped          | 0.981 | high        |        |
| fleet    | deadlock    | n_task_delayed            | 0.980 | high        |        |
| fleet    | deadlock    | max_cycle_size            | 0.980 | high        |        |
| fleet    | deadlock    | max_chain_len             | 0.980 | high        |        |
| fleet    | deadlock    | max_n_chained             | 0.980 | high        |        |
| fleet    | deadlock    | mean_wait_s               | 0.964 | high        |        |
| fleet    | deadlock    | frac_idle_no_task         | 0.947 | low         |        |
| fleet    | deadlock    | max_agvs_waiting          | 0.936 | high        |        |
| fleet    | deadlock    | cycle_age_s               | 0.917 | high        |        |
| fleet    | deadlock    | max_wait_s                | 0.871 | high        |        |
| fleet    | deadlock    | n_blocked_edges           | 0.750 | high        |        |
| fleet    | deadlock    | n_pending_requests        | 0.728 | high        |        |
| fleet    | deadlock    | p95_segment_dwell_s       | 0.714 | low         |        |
| fleet    | deadlock    | max_grant_wait_s          | 0.708 | low         |        |
| fleet    | deadlock    | n_blocking_events         | 0.642 | low         |        |
| fleet    | deadlock    | n_task_completed          | 0.598 | low         |        |
| fleet    | deadlock    | n_stall_events            | 0.588 | high        |        |
| fleet    | deadlock    | frac_wait_no_blocker      | 0.579 | low         |        |
| fleet    | deadlock    | n_task_failed_timeout     | 0.565 | high        |        |
| fleet    | deadlock    | completed_last_5min       | 0.565 | low         |        |
| fleet    | deadlock    | oldest_pending_s          | 0.537 | high        |        |
| fleet    | deadlock    | n_task_failed_grasp       | 0.513 | low         |        |
| fleet    | deadlock    | frac_wait_other_blocker   | 0.500 | high        |        |
| fleet    | vacuum_leak | n_task_failed_grasp       | 0.827 | high        |        |
| fleet    | vacuum_leak | n_task_completed          | 0.599 | low         |        |
| fleet    | vacuum_leak | n_pending_requests        | 0.598 | low         |        |
| fleet    | vacuum_leak | oldest_pending_s          | 0.581 | low         |        |
| fleet    | vacuum_leak | max_wait_s                | 0.550 | high        |        |
| fleet    | vacuum_leak | mean_wait_s               | 0.550 | high        |        |
| fleet    | vacuum_leak | frac_wait_no_blocker      | 0.545 | high        |        |
| fleet    | vacuum_leak | frac_agv_waiting          | 0.545 | high        |        |
| fleet    | vacuum_leak | frac_agv_stopped          | 0.545 | high        |        |
| fleet    | vacuum_leak | n_task_delayed            | 0.544 | high        |        |
| fleet    | vacuum_leak | frac_idle_no_task         | 0.541 | low         |        |
| fleet    | vacuum_leak | max_agvs_waiting          | 0.532 | high        |        |
| fleet    | vacuum_leak | n_stall_events            | 0.525 | high        |        |
| fleet    | vacuum_leak | p95_segment_dwell_s       | 0.523 | low         |        |
| fleet    | vacuum_leak | max_grant_wait_s          | 0.519 | low         |        |
| fleet    | vacuum_leak | frac_wait_agv_blocker     | 0.516 | low         |        |
| fleet    | vacuum_leak | max_chain_len             | 0.516 | high        |        |
| fleet    | vacuum_leak | n_blocking_events         | 0.511 | low         |        |
| fleet    | vacuum_leak | max_edge_persistence_s    | 0.511 | low         |        |
| fleet    | vacuum_leak | n_blocked_edges           | 0.510 | low         |        |
| fleet    | vacuum_leak | n_task_failed_timeout     | 0.507 | low         |        |
| fleet    | vacuum_leak | max_cycle_size            | 0.506 | high        |        |
| fleet    | vacuum_leak | max_n_chained             | 0.506 | high        |        |
| fleet    | vacuum_leak | cycle_seconds             | 0.506 | high        |        |
| fleet    | vacuum_leak | chained_seconds           | 0.506 | high        |        |
| fleet    | vacuum_leak | max_chained_run_s         | 0.506 | high        |        |
| fleet    | vacuum_leak | max_cycle_run_s           | 0.506 | high        |        |
| fleet    | vacuum_leak | cycle_age_s               | 0.503 | high        |        |
| fleet    | vacuum_leak | completed_last_5min       | 0.501 | low         |        |
| fleet    | vacuum_leak | frac_wait_other_blocker   | 0.500 | high        |        |
| picker   | vacuum_leak | seal_time_last5_mean      | 0.975 | high        |        |
| picker   | vacuum_leak | min_p_last5_mean          | 0.968 | high        |        |
| picker   | vacuum_leak | success_rate_last10       | 0.960 | low         |        |
| picker   | vacuum_leak | mean_torque_in_grasp      | 0.954 | low         |        |
| picker   | vacuum_leak | mean_force_n              | 0.953 | low         |        |
| picker   | vacuum_leak | frac_seal_true            | 0.951 | low         |        |
| picker   | vacuum_leak | mean_pressure_kpa         | 0.951 | high        |        |
| picker   | vacuum_leak | fails_last_5min           | 0.919 | high        |        |
| picker   | vacuum_leak | min_pressure_kpa          | 0.917 | high        |        |
| picker   | vacuum_leak | success_rate              | 0.916 | low         |        |
| picker   | vacuum_leak | n_seal_failed             | 0.914 | high        |        |
| picker   | vacuum_leak | n_retry_samples           | 0.902 | high        |        |
| picker   | vacuum_leak | max_attempt_number        | 0.892 | high        |        |
| picker   | vacuum_leak | n_task_failed_grasp       | 0.827 | high        |        |
| picker   | vacuum_leak | n_attempts                | 0.770 | high        |        |
| picker   | vacuum_leak | fail_streak               | 0.757 | high        |        |
| picker   | vacuum_leak | mean_attempt_duration_s   | 0.731 | low         |        |
| picker   | vacuum_leak | idle_pressure_mean        | 0.715 | low         |        |
| picker   | vacuum_leak | min_p_last10_slope        | 0.566 | high        |        |
| picker   | vacuum_leak | mean_vision_confidence    | 0.531 | low         |        |
| picker   | vacuum_leak | max_latency_ms            | 0.526 | high        |        |
| picker   | vacuum_leak | mean_latency_ms           | 0.519 | low         |        |
| picker   | vacuum_leak | mean_packet_loss          | 0.509 | high        |        |
| picker   | vacuum_leak | min_rssi_dbm              | 0.502 | low         |        |
| picker   | vacuum_leak | no_attempts               | 0.501 | low         |        |
| picker   | vacuum_leak | n_slip                    | 0.500 | high        |        |
| picker   | vacuum_leak | max_slip                  | 0.500 | high        |        |
| picker   | vacuum_leak | frac_disconnected         | 0.500 | high        |        |

## Features the IF cannot use

IF cannot split on a feature that is constant in train, so those are left out of its inputs.

| entity   | feature set   | inputs   | constant in train                   |
|:---------|:--------------|:---------|:------------------------------------|
| fleet    | loop_blocking | 11       | frac_wait_other_blocker             |
| agv      | all           | 17       | frac_disconnected                   |
| picker   | b002_p2       | 14       | n_slip, max_slip, frac_disconnected |

## 8. Comparison: all-IF vs baselines

Thresholds were set on this validation data, so these are in-sample; see reports/tune_validation.md for cross-validated numbers. Same rules for every detector: an alert detects a fault if its entity matches (fleet or an AGV in the loop for deadlocks, picker for leaks) and its first window ends in (t0, end + 60 s); everything else is a false alarm, over all hours outside faults (+60 s).

| metric               | all-IF (this detector)   | R1 (retuned)   | v2 (R1 + picker IF, retrained)   | all-IF earlier recipe (retrained)   |
|:---------------------|:-------------------------|:---------------|:---------------------------------|:------------------------------------|
| deadlock caught      | 25/25                    | 25/25          | 25/25                            | 21/25                               |
| deadlock p50 s       | 29.80                    | 17.00          | 17.00                            | 158.30                              |
| deadlock p90 s       | 35.56                    | 23.60          | 23.60                            | 225.60                              |
| alerts per deadlock  | 1.00                     | 1.00           | 1.00                             | 1.29                                |
| leak caught          | 46/50                    | 0/50           | 43/50                            | 45/50                               |
| leak p50 s           | 55.00                    | -              | 54.00                            | 46.00                               |
| leak p90 s           | 93.50                    | -              | 95.00                            | 121.00                              |
| mild leaks caught    | 28/32                    | 0/32           | 25/32                            | 27/32                               |
| alerts per leak      | 1.13                     | -              | 1.12                             | 1.02                                |
| false alarms         | 30                       | 64             | 75                               | 24                                  |
| FA/h                 | 0.47                     | 1.01           | 1.18                             | 0.38                                |
| FA/h normal episodes | 0.18                     | 0.72           | 0.90                             | 0.18                                |
| alerts               | 107                      | 89             | 148                              | 97                                  |

### False alarms by entity

| detector                          | entity   | alerts   | false alarms   | FA/h   | FA/h normal episodes   |
|:----------------------------------|:---------|:---------|:---------------|:-------|:-----------------------|
| all-IF (this detector)            | fleet    | 37       | 12             | 0.19   | 0.09                   |
| all-IF (this detector)            | picker   | 70       | 18             | 0.28   | 0.09                   |
| R1 (retuned)                      | fleet    | 89       | 64             | 1.01   | 0.72                   |
| v2 (R1 + picker IF, retrained)    | fleet    | 89       | 64             | 1.01   | 0.72                   |
| v2 (R1 + picker IF, retrained)    | picker   | 59       | 11             | 0.17   | 0.18                   |
| all-IF earlier recipe (retrained) | fleet    | 33       | 6              | 0.09   | 0.00                   |
| all-IF earlier recipe (retrained) | picker   | 64       | 18             | 0.28   | 0.18                   |

### fleet: confounders behind all-IF false alarms

| confounder               | false alarms   | % of false alarms   | % of all windows   |
|:-------------------------|:---------------|:--------------------|:-------------------|
| network_dip              | 12             | 100.0               | 99.9               |
| transient_cycle          | 12             | 100.0               | 4.3                |
| dispatch_clearance_delay | 8              | 66.7                | 78.0               |
| transient_congestion     | 8              | 66.7                | 76.4               |
| imperfect_seal_burst     | 2              | 16.7                | 5.4                |
| imperfect_seal           | 1              | 8.3                 | 7.3                |

### picker: confounders behind all-IF false alarms

| confounder               | false alarms   | % of false alarms   | % of all windows   |
|:-------------------------|:---------------|:--------------------|:-------------------|
| imperfect_seal_burst     | 18             | 100.0               | 5.4                |
| network_dip              | 12             | 66.7                | 70.7               |
| low_confidence_detection | 5              | 27.8                | 13.9               |
| imperfect_seal           | 2              | 11.1                | 7.3                |

