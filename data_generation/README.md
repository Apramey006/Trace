# TRACE warehouse simulator — two-fault class MVP

This package implements the pre-ML simulation workflow: robot state → behavior and faults → eight operational log streams → optional feature tables. It includes a baseline, an AGV reservation deadlock, a picker vacuum leak, and a combined scenario. No LLM is called during simulation.

## Start here

For current datasets use `prepare_batch.py` as described in `REALISM_UPDATE.md` and `BATCH_HANDOFF.md`. The commands below use legacy short fixtures for regression testing, not model training.

Use Python 3.11 or newer. Open a terminal inside `trace_full_sim` after unzipping:

```bash
python -m pip install -r requirements.txt
python run_episode.py --config configs/normal.yaml --output runs/normal
python run_episode.py --config configs/deadlock.yaml --output runs/deadlock
python run_episode.py --config configs/vacuum_leak.yaml --output runs/vacuum
python run_episode.py --config configs/combined.yaml --output runs/combined
python -m unittest discover -s tests -v
```

Choose a new output path each time. Existing output directories are refused to prevent overwriting. Example results are already included under `examples/`; you can inspect those without running Python.

Generate different seeded episodes:

```bash
python run_episode.py --config configs/combined.yaml --seed 100 --episodes 10 --output runs/batch
```

Build model-input tables from an episode's observations only:

```bash
python build_features.py --obs runs/combined/obs --output runs/combined/features
```

This generates one fleet row and one row per picker for each complete 60-second window, with a 15-second stride. Missing measurements are blank, not falsely treated as zero. There is no ML fitting, anomaly scoring, or TRACE agent integration in this package.

## How the simulation works

SimPy manages a simulated clock. Robots request resources, move for a computed duration, wait, or perform a picking step. The program advances that clock without waiting for real time to pass. All components read shared robot and task objects.

The default layout has 20 nodes and five AGVs. Each AGV has a four-node delivery loop: home, junction, shelf, buffer, home. Home nodes also have cross-lane links, which permit cyclic reservation requests. A shared workzone permit allows only one AGV at a time on the junction-to-shelf leg, producing temporary baseline queues. This is a simple traffic-control abstraction, not a geometrically accurate warehouse intersection.

Robot state includes current node, active segment, interpolated x/y position, x/y velocity, assigned task, full route, load, and operating status. Idle and waiting AGVs have zero velocity. While moving, the node is the last reached node, and position advances along the active segment. Node and segment resources have capacity one. An AGV retains its origin reservation until it reaches its reserved destination.

The scheduler creates work demand at exponentially distributed intervals, checked every 0.25 seconds. It assigns work to an available robot of the appropriate type. Transport routes use shortest paths through the assigned AGV's shelf and back home. All robots receive initial work. Assignment is randomized among available robots; this version does not implement nearest-idle dispatch. Job creation is recorded when assigned, with `age_s` preserving time already spent in the unassigned backlog.

The picker follows DETECT → APPROACH → SEAL → LIFT → VERIFY → PLACE. A failed attempt enters RETRY; at most three attempts are allowed. Task completion or failure is emitted as a task event. Gripper pressure follows a first-order pressure equation with a pump target, ambient pressure, and leak coefficient. Sensor noise is added only to the emitted observation, not used to force outcomes.

## What each fault changes

### AGV deadlock

At the requested onset, the injector stops assigning ordinary work to the three target AGVs and waits for their existing work to finish. It then assigns routes so each target requests another target's occupied home node, in a ring. Every robot holds its current node while waiting for another node. The reservation system itself creates the circular wait; velocities and statuses are not manually overwritten to fake a deadlock.

The actual start may be later than the requested start. Both are recorded in `truth/faults.json`. The sampled wait-for cycles are in `truth/wait_cycles.json`. Observable logs contain zero velocity, WAITING status, blocked-by relationships, increasing wait durations, delayed tasks, and stall warnings.

After the configured duration, recovery cancels blocked jobs and clears their outstanding requests and segment reservations. Each robot keeps its occupied home reservation and can resume ordinary work. A waiting task can also time out earlier. The configured duration is the injection/recovery interval; sampled cycles are the authoritative evidence of how long a deadlock actually existed. Deadlock severity currently does not change behavior; use duration and target IDs to vary this scenario.

### Picker vacuum leak

The legacy short fixtures in `configs/` use the original abrupt leak coefficient `0.02 + 8 × severity` for regression testing only. For current batch generation, `realistic_operation: true` enables a continuous severity-dependent leak model, per-attempt seal variation, and smooth 15-second onset/recovery ramps. Rare imperfect seals and difficult objects also occur without an injected fault. This changes the pressure dynamics. Pressure may fail to reach the seal threshold, so attempts fail and retries accumulate. The injector does not directly write failed-attempt records. Removing the leak restores normal pressure dynamics; an attempt crossing that boundary can still finish later.

Pressure uses **absolute kPa**: ambient is 101.3, the pump target is 25, and a seal requires pressure at or below 45. Insufficient vacuum therefore means pressure remains **above** the threshold. This avoids the ambiguous “low pressure” wording in the planning document.

Vision confidence and network parameters are not modified by either fault. Independent random streams isolate these models. More retries legitimately produce more vision observations.

## Output files and contracts

| File under `obs/` | Meaning | Timing |
|---|---|---|
| `FleetRoutePlan.jsonl` | Route creation and resource request, grant, release, blocking events | Event-driven |
| `WarehouseTaskEvent.jsonl` | Task creation, assignment, start, completion, failure, delay | Event-driven |
| `RobotState.jsonl` | Position, velocity, route, status, load, task and blocking | 1 Hz per robot |
| `GraspAttempt.jsonl` | Outcome of each finished grasp attempt | Event-driven |
| `GripperSensorSample.jsonl` | Absolute pressure, seal, force, torque, slip | 10 Hz during attempts; 1 Hz otherwise |
| `VisionObservation.jsonl` | Object detection and confidence, linked to an attempt | Once per attempt |
| `SafetyControllerEvent.jsonl` | Stall warning and clearing events | On state transition |
| `NetworkHealthSample.jsonl` | Correlated latency/RSSI noise and occasional benign dips | 1 Hz per robot |

Each record has simulation time, an ISO UTC timestamp, a global sequence number, robot ID, and optional task ID. Relevant sources also share attempt IDs and route/resource IDs. Use sequence to order events with equal timestamps. Eight sources means eight files with different structures, not eight columns.

`trace_sim/schemas.py` defines draft Pydantic contracts; matching JSON Schemas are included in `schemas/`. Every record is validated before writing. No existing project schema files were supplied, so compatibility with another team's schemas has not been verified. Replace these draft contracts with agreed contracts before integration.

`truth/` contains fault schedules, actual cycle samples, and task outcomes. It must remain outside the model-input path. `config.json` and `manifest.json` also contain information unsuitable for features. The feature builder opens only the five observation streams it uses, never truth or config files.

All files are time-sorted per source. Episodes cover `[0, duration_s)`. A task or attempt still running at the horizon is censored, not labeled as failed. Consequently a final vision/sensor attempt may not yet have a GraspAttempt outcome. Occupied resources at the horizon are a snapshot of unfinished work, not automatically a leak.

## Feature tables

`fleet.csv`: waiting fraction, maximum wait, blocked sample count, and transport completions per window.

`picker.csv`: attempt count, success rate, retry count, seal failure fraction, mean active-attempt pressure, maximum slip, and mean vision confidence. Active-attempt pressure includes approach and seal stages; it is not the pressure of sealed grasps only.

These are starter features, not the full feature list in the architecture document. Split datasets by episode before training so overlapping windows from one episode never cross train/test boundaries. Do not include filenames, robot IDs, task IDs, fault schedules, or config values as numeric predictive features. Window IDs and picker IDs are join metadata.

## Files to edit

| File | Responsibility |
|---|---|
| `config.py` | Validated configuration and fault specifications |
| `world.py` | Layout and route graph |
| `state.py` | Shared robot/task state |
| `reservations.py` | Exclusive resources, pending requests, wait-for cycles |
| `engine.py` | Scheduler, AGV movement, picker FSM, sensors, monitors and faults |
| `schemas.py`, `writer.py` | Draft contracts, validation, JSONL |
| `run_episode.py` | Single/batch CLI |
| `build_features.py` | Observation-only CSV windows |
| `tests/` | Causality, recovery, resource, schema and reproducibility checks |

Behavior components remain together in `engine.py` for the class MVP; they can later be split into the modules listed in the design document without changing the data contracts.

## What is tested

The included tests cover normal task completion, exclusive reservations, actual cyclic blocking with zero velocities, recovery, pressure-driven seal failures, independent network/vision randomness, cross-file IDs, absence of explicit fault labels in observations, configuration errors, time ordering, waiting-task timeouts, multiple pickers, same-config/seed byte reproducibility, and feature generation from a folder containing observations only.

Reproducibility assumes the pinned dependencies and the same runtime/platform. The manifest records package versions, config hash, and source hash. It does not invent a git SHA; this package is not a repository checkout.

## Limits and next steps

This completes a runnable two-fault **simulation MVP**, not every optional architecture feature. There is no physics, 3D model, object mesh, camera embedding generation, wireless interference model, charging, realistic acceleration, proximity/overload monitor, or learned detector. Vision observations are structured detections, not synthetic video or genuine embedding vectors. Force/torque are simplified functions of carried mass. Only stall monitoring is implemented. Task timeouts apply to AGVs while waiting; in-motion tasks finish their segment. Episodes can contain at most one fault of each kind, and deadlocks use exactly three targets.

The layout deliberately makes the two faults reproducible. A trained model could learn artifacts of this layout or clean fault mechanics. Passing these tests shows internal consistency, not real warehouse detection accuracy.

Next: agree the eight contracts with your teammate, inspect the included normal/fault examples, then vary seeds, onset, duration, severity, traffic and target IDs. Expand benign behavior before interpreting model accuracy. Generate scenario-balanced batches for debugging, then choose evaluation prevalence intentionally; these four example episodes are not a sufficient training dataset. Keep the original foundation ZIP separate—this package supersedes it for the full two-fault workflow.
