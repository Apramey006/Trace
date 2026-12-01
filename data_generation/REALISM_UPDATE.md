# TRACE realism revision 2 — Muskan's pilot feedback

## What changed

| Feedback | Implementation |
|---|---|
| 1–3% baseline grasp failures | `trace_sim/engine.py`: independent occasional imperfect seals (~0.6% of attempts) plus difficult objects recurring after a randomized 150–230 picker-task interval (three retries can fail). Failures arise from the same pressure dynamics, not a hard-coded outcome. Target is approximately 2%; measure actual rates in the generated data. |
| Intermediate pressure and severity-dependent failures | `trace_sim/realism.py`: continuous synthetic leak strength curve and seeded per-attempt contact variation. At 0.2 severity the modeled pressure can fall on either side of the 45 kPa absolute seal threshold. Higher severity increases pressure and failure risk. |
| Gradual leak effect | 15-second smooth onset and recovery ramps inside the fault interval; pressure itself follows the existing first-order dynamics. Ramp is time-based, not a fixed number of attempts; actual attempt counts vary with workload. |
| Benign waits ≥30 s | Ordinary transport dispatch clearance waits of 32–65 s, sampled in WAITING state at zero speed with no circular blocking. |
| Benign safety stalls | Existing safety monitor observes these long waits and generates the same stall/clear events as before. |
| Normal task failures | Some clearance delays exceed an ordinary task-specific service deadline and produce `task_timeout`; difficult picker tasks can exhaust three attempts and produce `grasp_attempts_exhausted`. |
| Full leak severity range | Each of validation and test receives 25 severity levels evenly spanning 0.2–1.0. Full batch remains 100 normal / 50 deadlock / 50 leak. |
| Pilot with mild leak | Six episodes: two normal, two deadlock, one severity 0.2 leak, one severity 0.9 leak. Both leak runs last 240 s, with 15-second ramps. |

All eight observation schemas and archive layout remain unchanged. Confounder details go to truth only. `realistic_operation` is enabled in new batch plans. The four supplied short YAML configurations explicitly disable it to preserve original regression test behavior; the old `examples/` are historical only. Do not use them or the original pilot for final training. `tests/test_realism.py` adds four unit tests, so the expected total after installing the original requirements is 23. Only six dependency-independent tests have been executed in the preparation environment; new SimPy integration results remain unverified.

## Apply to your existing Mac folder

Download `TRACE_realism_patch.zip` to Downloads. In VS Code terminal at `~/Desktop/trace_full_sim`:

```bash
unzip -o ~/Downloads/TRACE_realism_patch.zip -d .
source .venv/bin/activate
python -m unittest discover -s tests -v
python prepare_batch.py --pilot --output pilot_002
```

The patch replaces code/configs/docs only; it does not delete or change `.venv` or `pilot_001`. If `pilot_002` already exists, choose a fresh output name. Do not bypass failures.

## Verify the revised pilot

```bash
cat pilot_002/realism_report.json
cat pilot_002/validation_report.json
```

`realism_report.json` is new and is also included inside the archive. Review:

- `baseline_by_kind`: normal and deadlock grasp failure rates, targeted at 1–3%. Pilot counts are stochastic and can fall outside this range; examine the actual sample size rather than silently treating a failed check as a pass.
- `normal_max_wait_s`, `normal_stall_events`, and `normal_task_failure_reasons`: normal runs should demonstrate waits ≥30 s, stalls, and both failure reasons. If a rare event is not observed, report the gap and review with Muskan before full generation.
- `mild_leaks` and `severe_leaks`: mild plateau must show mixed outcomes and intermediate pressure; severe plateau pressure and failure fraction must exceed mild. The pilot fails packaging if these essential severity checks fail.
- Per-episode `pressure_baseline`, `pressure_plateau`, `pressure_onset_ramp`, `pressure_recovery_ramp`: median/min/max of per-attempt minimum absolute pressure. The ramp windows may have few or no complete attempts; do not interpret missing samples as zero pressure. Inspect the underlying sensor time series to verify smooth transitions.
- Original schema, causal, recovery, negative evidence and replay checks still run. Negative evidence uses mean-difference tolerances, not proof of statistical independence.

Send `pilot_002.tar`, `realism_report.json` and `validation_report.json` to Muskan. Review any flagged pilot coverage checks with her before the full batch. No archive means generation or essential validation failed.

## Full batch only after revised pilot review

```bash
python prepare_batch.py --output batch_002
cat batch_002/realism_report.json
python -c "import json; d=json.load(open('batch_002/split_manifest.json')); print({k:len(v) for k,v in d.items()})"
open -R batch_002.tar
```

The full batch enforces all aggregate realism checks including 1–3% grasp failure in normal and deadlock groups, normal stall/timeout/exhausted-grasp coverage, and severity ordering. It refuses to create an archive on failure. If validation fails, retain the reports and diagnose the mechanism rather than replacing seeds to make results look better. The proposed split remains 70 normal train; 15 normal + 25 deadlock + 25 leak validation; 15 normal + 25 deadlock + 25 leak test. Do not mix the original pilot, revised pilot, or full batch: pilot IDs may repeat across batches.

The response curves, event rates and service deadlines are engineering assumptions for synthetic data, not calibrated warehouse measurements. Even with overlapping symptoms, detector shortcut risks remain (for example special route IDs, exact schedules or perfect deadlock cycles). Keep raw IDs, truth, manifest labels and config out of model features. This update does not train or evaluate Muskan's model.
