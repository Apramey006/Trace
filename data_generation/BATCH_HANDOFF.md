# TRACE batch generation handoff

Status: revision 2 implements Muskan's anti-shortcut feedback. The original pilot passed on the team's Mac but must not be reused for final training. The revised code's plan and response-curve tests passed locally; SimPy is unavailable here, so the revised simulator and pilot must be run on the Mac before full generation. Original short example data is unchanged and is not included in the new batch.

## Run from the extracted trace_full_sim folder

Python 3.11+ recommended. Install dependencies in a clean virtual environment. Use `python3` instead of `python` if necessary.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python prepare_batch.py --pilot --output pilot_002
# Review pilot_002/validation_report.json before continuing.
python prepare_batch.py --output batch_002
```

Windows activation: `.venv\Scripts\activate`. If a pinned dependency cannot be installed, record any changed version and rerun all tests. Output paths must not exist. Validation is fail-fast; no archive is created when a run fails. Review and resolve failures rather than suppressing the check or cherry-picking seeds. Pilot and full plans use separate seed namespaces. The pilot now has six episodes (two normal, two deadlock, two vacuum leaks at 0.2 and 0.9 severity). It replays one episode per scenario and compares raw file hashes for determinism. Inspect both validation_report.json and realism_report.json. The latter reports aggregate baseline failure rates, normal stall and task failure coverage, mild/severe pressure and failure rates. Do not run the full batch until the revised pilot is reviewed.

## Delivery

`batch_002.tar` has `data/ep_XXXX/obs/*.jsonl.gz`, truth files, YAML and JSON configs, per-episode manifest, validation and realism reports, batch manifest (SHA-256 for every other file), and proposed split manifest. The generation plan is included for reproducibility; it contains labels and must not be supplied to the model. No separate physical split directories: Muskan can load by episode IDs and accept or modify the suggested split. Never train on fault episodes or fit preprocessing on validation/test. Use only obs/ in feature construction. Episode names are shuffled and opaque; the original examples share seed 42 and must not be split across partitions. Preserve the original draft schemas; confirm with the team that they match the agreed contracts before full generation. Git SHA is null if no git history is available; simulator code SHA is present in the original manifest.

| Scenario | Train | Validation | Test | Total |
|---|---:|---:|---:|---:|
| Normal | 70 | 15 | 15 | 100 |
| Deadlock | 0 | 25 | 25 | 50 |
| Vacuum leak | 0 | 25 | 25 | 50 |
| Total | 70 | 65 | 65 | 200 |

The split is a proposal for the normal-only Isolation Forest, not a 70/15/15 split of all data. Validation is for thresholds and model selection; test is held out. No model is trained here. Feature extraction is Muskan's responsibility; the existing build_features.py does not implement her complete feature contract. It reads both JSONL and batch-compressed JSONL.gz observations, preferring plain JSONL if both exist.

## Changes and caveats

- Keep all original event fields and schemas; writer excludes rounded endpoint ticks from the half-open run horizon. Gzip each observation file with deterministic metadata. Validate every emitted record using the eight supplied draft JSON Schemas, monotonic times, counts, unique sequence and task/attempt joins. Empty event streams can be valid.
- Each independent run has 5 AGVs and 1 picker, 30–60 minutes, randomized task load, unique seed, zero or one fault. Requested fault onset has extra recovery margin; actual injection time is used for labels. Deadlock duration 90–240 s and targets vary; severity is fixed at 1 because the original deadlock engine does not use severity. Vacuum leak duration and severity vary. A revised severity-dependent leak rate, per-attempt seal variation, and 15-second smooth ramp at either end of the fault interval create intermediate pressure and mixed mild-leak outcomes. Quantify these in the new pilot. The scheduler's special cross-lane route may also be a shortcut for a detector; do not use raw IDs or route identity as training features.
- Logs network dips, occasional low-confidence detections and sampled shared-workzone contention in truth/confounders.json. The latter is endogenous benign contention, not a separately injected fault. Vision confidence does not cause positioning errors. Rare benign imperfect seals cause the same pressure-driven failures as leaks. Difficult objects may exhaust three retries; rare long dispatch waits may time out, and both generate ordinary operational events. The intended baseline failure rate is approximately 1–3% in normal and deadlock episodes; actual counts are measured, not guaranteed per episode. Existing vacuum mechanism is seal failure, not incorrect positioning. Network and vision checks compare means using provisional tolerances; a missing event sample is reported as null (not a pass). Compare distributions and exposure after pilot; do not claim absence of a shift merely from means.
- Existing sample audit: three scenarios passed schema/correlation and core causal checks under legacy mode, each with one endpoint sample at t=180 s (fixed prospectively). Deadlock shows 60 cycle samples; vacuum has 16/16 fully contained attempts failing seal. Deadlock has no vision observations during the injected fault, so that negative check is unavailable. They are smoke tests, not the five-episode pilot. The original 19 tests passed on the team's Mac before this revision; rerun all tests with the revised code.
- `truth/faults.json` gains fault_id, type, actual t0, duration and wait_for_cycle; old fields retained for compatibility. All truth, configs and split metadata are evaluation/orchestration inputs only. Generic timeout reason used for reset rather than an injection-specific marker; the recovery behavior is still a simulation assumption. Review the patched engine with pilot tests before release.
- No real warehouse validation, no physical model, no guarantee of generalization, and no full-batch causal or negative-evidence results yet. The final agreed production schemas and bucket location are not provided.

## Feature handoff restriction

Run `python build_features.py --obs batch_002/data/ep_0000/obs --output features/ep_0000` after generation; no decompression or truth access is required.

Do not add route length, route shape, segment count, route identity or raw IDs as predictive features. Injected deadlocks currently use one-segment routes while ordinary tasks use four, so these reveal the synthetic scenario rather than evidence of a stall. The current starter tables exclude these route fields, and a regression test locks their column contract. Window boundaries and picker IDs are join metadata, not predictive inputs. This restriction mitigates the known route shortcut; it does not establish real-world validity. Healthy short-route traffic is a separate simulator improvement that would require regenerating data.
