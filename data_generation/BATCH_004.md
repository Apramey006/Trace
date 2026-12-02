# TRACE batch 004 — harder normal-operation examples

This revision implements the three requests in `SIM_DATA_REQUIREMENTS.md`. The eight `draft-1` observation schemas are unchanged. Do not regenerate or mix batch_002 or batch_003 with this release. The profile is opt-in with `--revision 4` or `batch4_confounders: true` in an individual simulation config.

## What's new

- **Harmless reservation cycles:** 2–4 AGVs hold their current home nodes and request the next occupied node through the same reservation manager as persistent deadlocks. A short reservation lease expires automatically after 2–25 seconds, cancels the blocked routes for replanning, and ordinary scheduling resumes. This is a synthetic automatic-backoff policy, not an operator intervention or a model of physical collision recovery. The schedule targets about two loops per simulated hour, with guard intervals around injected deadlocks. Observations contain actual blocked-by relationships, zero velocities, ordinary route/task events, and wait times. No explicit transient-cycle label is written to observations. Truth records `type: transient_cycle`, `t0`, `duration`, `target`, and `agvs`. `truth/wait_cycles.json` now includes both benign and persistent cycles; use `truth/faults.json` for fault labels, not the mere presence of a cycle. The revision-4 manifest summary omits `cycle_samples` so it cannot expose truth.
- **Mild leak coverage:** each holdout retains the existing 25-point 0.2–1.0 severity mix and receives 25 additional mild cases evenly spaced from 0.2 to 0.4. This yields 32 mild leaks per holdout. All episodes use independent seeds in a new namespace. Mild durations are at least 180 s.
- **Normal confounders:** ordinary clearance delay probability rises from 3.6% to 8.5% per eligible dispatch; non-timeout waits use 32–105 s and timeout cases use a 65–115 s deadline. Isolated imperfect seals rise from 0.6% to 2% per eligible attempt, and scheduled difficult objects produce 2–3 pressure-driven bad-seal attempts with a shorter 55–95 task renewal interval. The truth entry groups these attempts with `attempt_count`, `attempt_ids`, and `outcomes`. These are modeled assumptions, not measured warehouse parameters. Baseline failures are expected to increase; revision 4's broad aggregate guard is 1–8% (revision 2 remains 1–3%). This threshold is a proposed engineering choice and should be reviewed with the detector owner.

## New split (default master seed 20261127)

| Scenario | Train | Validation | Test | Total |
|---|---:|---:|---:|---:|
| Normal | 120 | 15 | 15 | 150 |
| Persistent deadlock | 0 | 25 | 25 | 50 |
| Vacuum leak | 0 | 50 | 50 | 100 |
| Total | 120 | 90 | 90 | 300 |

The default deterministic plan has 93.33 normal training hours. The train split remains fault-free (but contains benign cycles and other confounders). No schema additions are required; `cycle_seconds` is a downstream feature calculated from the observed wait-for graph, not a new raw field.

## Run from data_generation/

Use Python 3.11+ with the project requirements. Choose fresh paths. The tests and pilot must pass before generating or distributing the full dataset.

```sh
python -m unittest discover -s tests -v
python prepare_batch.py --revision 4 --pilot --output pilot_004
cat pilot_004/batch4_acceptance.json
cat pilot_004/realism_report.json
```

Review all reports, including per-episode `validation_report.json`. A six-run pilot is not enough to measure rare-event distributions precisely. If a check fails, retain diagnostics and fix the mechanism; do not cherry-pick seeds or disable validation.

For the full release, use the previous extracted batch as a **reference only**, if available:

```sh
python prepare_batch.py --revision 4 --output batch_004 --reference-batch /path/to/batch_003
```

If batch_003 is unavailable, omit `--reference-batch` for generation or point to batch_002 and clearly name that reference in the handoff. Without a reference, the report measures new rates but cannot prove a rate increase against the previous release. The reference is read only; its records are never added to the new dataset. The comparison uses affected seal attempts per hour (the prior release logged each attempt separately), dispatch events per hour and total normal training hours.

```sh
cat batch_004/batch4_acceptance.json
cat batch_004/realism_report.json
python -c "import json; d=json.load(open('batch_004/split_manifest.json')); print({k:len(v) for k,v in d.items()})"
ls -lh batch_004.tar
```

The full generator refuses packaging unless schema/causality checks, aggregate realism checks and new acceptance checks pass. New checks cover observable cycles and their clearance, rate, size/duration range, every split/scenario, mild leak counts from actual truth, longer delays, both burst lengths, and increased normal training hours; optional reference checks compare actual rates. `batch_manifest.json` contains simulator code SHA-256, Git SHA when available, revision, master seed and checksums. `generation_plan.json` records all episode seeds and parameters. Use `obs/` only for detector/agent input; keep truth, config, plans and labels for evaluation. Avoid raw IDs, route identity/shape or deterministic scenario-specific cancellation cues as predictive shortcuts.

## Verification status before release

The plan, schedule and prior dependency-light tests were run during patch preparation. Full simulator tests, pilot and full-batch generation must still be executed in the project's environment with SimPy. Do not describe batch_004 as generated or validated until those runs succeed. Exact event rates, actual loop coverage, and the baseline failure percentage must come from the reports, not this design document.
