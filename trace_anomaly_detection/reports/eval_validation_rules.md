# Evaluation: validation (rules only)

- Episodes: {'deadlock': 25, 'normal': 15, 'vacuum_leak': 50}
- Batch: `master_seed=20261127` `simulator=6bd0df55b75e0bf42538e00e75056664e594ecc3fc797df511d52e955ea92e62`
- Simulator `code_sha256`: 6bd0df55b75e0bf42538e00e75056664e594ecc3fc797df511d52e955ea92e62
- `git_sha` is null and the data schemas are `draft-1`.
- Frozen inputs (SHA-256 prefix): thresholds.json `81680ea03cdab912`
- Rules: `{"r1_cycle_seconds": 10, "r1_min_cycle_size": 3, "r2_max_success_rate": 0.5, "r2_min_attempts": 2}`

## 1. Window level

Masked rows are excluded. Each row's negatives leave out the other fault's positives. `final` is what raises alerts (see `alert_sources` in config.yaml); `rules`, `if` and `combined` (either one) are comparisons. Only `rules` and `if` have their own scores, so only they have AUCs.

| entity   | fault       | detector   | pos   | n     | PR-AUC   | ROC-AUC   | precision   | recall   | F1    |
|:---------|:------------|:-----------|:------|:------|:---------|:----------|:------------|:---------|:------|
| fleet    | deadlock    | rules      | 291   | 15281 | 1.000    | 1.000     | 0.563       | 1.000    | 0.720 |
| fleet    | vacuum_leak | rules      | 597   | 15587 | 0.040    | 0.507     | 0.058       | 0.023    | 0.033 |
| picker   | vacuum_leak | rules      | 597   | 15978 | 0.693    | 0.912     | 0.605       | 0.707    | 0.652 |

## 2. Event level

A fault counts as detected if, on a matching entity, an alert's first flagged window ends in `(t0, actual_end_s + 60)`. Latency is that `window_end - t0`. `already active` counts faults with an alert raised at or before t0 and still on afterwards; that alert earns no credit. `<50% first overlap` counts detections whose first window is under half fault. Those include real fast detections and possible lucky false alarms. `system` accepts any matching entity. Times are in seconds. Time from the first failed grasp is approximate: that failure can be an ordinary one, and the value can be negative.

| fault       | entity   | detector   | faults   | detected   | rate   | already active   | <50% first overlap   | latency median   | latency p90   | from 1st failed grasp median   | from 1st failed grasp p90   |
|:------------|:---------|:-----------|:---------|:-----------|:-------|:-----------------|:---------------------|:-----------------|:--------------|:-------------------------------|:----------------------------|
| deadlock    | fleet    | rules      | 25       | 25         | 1.00   | 0                | 25                   | 17.00            | 23.60         | -                              | -                           |
| deadlock    | system   | rules      | 25       | 25         | 1.00   | 0                | 25                   | 17.00            | 23.60         | -                              | -                           |
| vacuum_leak | fleet    | rules      | 50       | 5          | 0.10   | 1                | 0                    | 159.00           | 218.40        | 114.05                         | 168.69                      |
| vacuum_leak | picker   | rules      | 50       | 49         | 0.98   | 0                | 11                   | 41.00            | 78.20         | 11.30                          | 30.75                       |
| vacuum_leak | system   | rules      | 50       | 49         | 0.98   | 1                | 11                   | 41.00            | 78.20         | 11.30                          | 30.75                       |

## 3. Slices (system level)

| fault       | slice     | detector   | faults   | detected   | rate   | latency median   | latency p90   |
|:------------|:----------|:-----------|:---------|:-----------|:-------|:-----------------|:--------------|
| deadlock    | <120 s    | rules      | 3        | 3          | 1.00   | 17.50            | 21.90         |
| deadlock    | 120-180 s | rules      | 9        | 9          | 1.00   | 15.40            | 21.46         |
| deadlock    | >180 s    | rules      | 13       | 13         | 1.00   | 18.00            | 23.96         |
| vacuum_leak | 0.2-0.4   | rules      | 30       | 29         | 0.97   | 45.00            | 108.40        |
| vacuum_leak | 0.4-0.7   | rules      | 10       | 10         | 1.00   | 39.00            | 66.70         |
| vacuum_leak | 0.7-1.0   | rules      | 10       | 10         | 1.00   | 30.50            | 58.30         |

## 4. False alarms on normal episodes

15 episodes, 11.17 hours. The IF limits are set per entity type on validation (see config.yaml). Rates here are on the same data, so expect higher rates on new data. Rules and combined rates are not capped.

| detector   | fleet /h   | agv /h   | picker /h   | total /h   |
|:-----------|:-----------|:---------|:------------|:-----------|
| rules      | 0.72       | -        | 1.88        | 2.60       |

### By confounder

Based on the window that triggered each alert, which is as long as the background windows. An alert can overlap several types. Compare `% of alerts` with `% of all windows`: similar values suggest coincidence. Robots match by target; fleet matches any target.

**fleet, rules** (8 alerts)

| confounder               | alerts   | alerts/h   | % of alerts   | % of all windows   |
|:-------------------------|:---------|:-----------|:--------------|:-------------------|
| dispatch_clearance_delay | 6        | 0.54       | 75.00         | 79.39              |
| imperfect_seal           | 0        | 0.00       | 0.00          | 7.78               |
| imperfect_seal_burst     | 1        | 0.09       | 12.50         | 5.54               |
| low_confidence_detection | 0        | 0.00       | 0.00          | 14.69              |
| network_dip              | 8        | 0.72       | 100.00        | 99.96              |
| transient_congestion     | 7        | 0.63       | 87.50         | 75.67              |
| transient_cycle          | 8        | 0.72       | 100.00        | 4.02               |
| none                     | 0        | 0.00       | 0.00          | 0.04               |

**picker, rules** (21 alerts)

| confounder               | alerts   | alerts/h   | % of alerts   | % of all windows   |
|:-------------------------|:---------|:-----------|:--------------|:-------------------|
| imperfect_seal           | 7        | 0.63       | 33.33         | 7.78               |
| imperfect_seal_burst     | 16       | 1.43       | 76.19         | 5.54               |
| low_confidence_detection | 2        | 0.18       | 9.52          | 14.69              |
| network_dip              | 14       | 1.25       | 66.67         | 70.59              |
| none                     | 0        | 0.00       | 0.00          | 21.67              |

## 5. Plots

![PR curves](plots/pr_validation_rules.png)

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

