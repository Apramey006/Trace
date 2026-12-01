"""Adapter: load a data_generation episode (eight JSONL streams) into the agent's contracts.

The simulator under data_generation/ emits one folder per episode with obs/<Stream>.jsonl(.gz)
and ground truth under truth/. This module maps those records onto Event/Entity/Incident so the
whole pipeline (briefing, tools, verifier, judge, scorer) runs on real episodes unchanged.

Mapping choices (see DECISIONS.md):
- event_id = "<Stream>:<sequence>"; sequence is the simulator's global counter, so IDs are
  stable and unique, and raw_ref points back to the exact file line.
- High-rate samples (RobotState, gripper, network, picker FSM) are kept queryable but marked
  with routine event types so the briefing digest holds state *changes*, not telemetry.
- AGV RobotState becomes "agv_state" only when status or blocked_by changes; repeats become
  "agv_telemetry". A change-only stream reconstructs current state exactly, which is what
  get_wait_graph needs.
- truth/ is read ONLY by incidents_from_truth() and evals. It never enters the store.
"""

from __future__ import annotations

import gzip
import json
from datetime import datetime, timedelta
from pathlib import Path

from .schema import Entity, Event, GroundTruth, Incident
from .store import InMemoryStore

SEAL_THRESHOLD_KPA_ABS = 45.0  # absolute kPa; a seal needs pressure at or below this

STREAMS = [
    "FleetRoutePlan",
    "WarehouseTaskEvent",
    "RobotState",
    "GraspAttempt",
    "GripperSensorSample",
    "VisionObservation",
    "SafetyControllerEvent",
    "NetworkHealthSample",
]

FAULT_TO_CAUSE = {"deadlock": "fleet_deadlock", "vacuum_leak": "vacuum_leak"}
FAULT_TO_SYMPTOM = {"deadlock": "agv_stopped", "vacuum_leak": "pick_failures"}

_COMMON = {"schema_version", "sequence", "time_s", "timestamp", "robot_id"}


def _read_stream(episode_dir: Path, stream: str) -> list[dict]:
    plain = episode_dir / "obs" / f"{stream}.jsonl"
    gz = episode_dir / "obs" / f"{stream}.jsonl.gz"
    if plain.exists():  # batch handoff rule: prefer plain JSONL when both exist
        lines = plain.read_text().splitlines()
    elif gz.exists():
        lines = gzip.decompress(gz.read_bytes()).decode().splitlines()
    else:
        return []
    return [json.loads(line) for line in lines if line.strip()]


def _robot_source(robot_id: str) -> str:
    return "picker" if robot_id.startswith("picker") else "agv_fleet"


def _payload(rec: dict, extra_drop: set[str] = frozenset()) -> dict:
    return {k: v for k, v in rec.items() if k not in _COMMON and k not in extra_drop and v is not None}


def load_episode(episode_dir: str | Path) -> InMemoryStore:
    """Read all eight obs streams into an InMemoryStore. Never touches truth/."""
    episode_dir = Path(episode_dir)
    events: list[Event] = []
    robots: dict[str, str] = {}  # robot_id -> kind

    def add(rec: dict, stream: str, line: int, source: str, etype: str, payload: dict, zone: str | None = None) -> None:
        events.append(Event(
            event_id=f"{stream}:{rec['sequence']}",
            ts=datetime.fromisoformat(rec["timestamp"]),
            source=source,  # type: ignore[arg-type]
            entity_id=rec.get("robot_id") or "system",
            zone=zone,
            event_type=etype,
            payload=payload,
            raw_ref=f"{stream}.jsonl:{line}",
        ))

    # RobotState: change-only "agv_state" / "picker_state", repeats as routine telemetry
    last: dict[str, tuple] = {}
    for n, rec in enumerate(_read_stream(episode_dir, "RobotState"), 1):
        rid, kind = rec["robot_id"], rec.get("robot_type", "agv")
        robots.setdefault(rid, kind)
        key = (rec.get("status"), rec.get("blocked_by"))
        changed = last.get(rid) != key
        last[rid] = key
        payload = {
            "state": str(rec.get("status", "")).lower(),
            "node": rec.get("node"),
            "wait_s": rec.get("wait_s"),
            "task_id": rec.get("task_id"),
        }
        if rec.get("blocked_by"):
            payload["waiting_on"] = rec["blocked_by"]
        payload = {k: v for k, v in payload.items() if v is not None}
        if kind == "agv":
            etype = "agv_state" if changed else "agv_telemetry"
        else:
            etype = "picker_state" if changed else "picker_telemetry"
        add(rec, "RobotState", n, _robot_source(rid), etype, payload)

    for n, rec in enumerate(_read_stream(episode_dir, "WarehouseTaskEvent"), 1):
        add(rec, "WarehouseTaskEvent", n, "wms", f"task_{rec['event']}", _payload(rec, {"event"}))

    for n, rec in enumerate(_read_stream(episode_dir, "FleetRoutePlan"), 1):
        add(rec, "FleetRoutePlan", n, "agv_fleet", f"route_{rec['event']}", _payload(rec, {"event"}))

    for n, rec in enumerate(_read_stream(episode_dir, "GraspAttempt"), 1):
        robots.setdefault(rec["robot_id"], "picker")
        payload = _payload(rec, {"attempt_number", "object_id"})
        payload["retry_index"] = rec.get("attempt_number", 1) - 1
        payload["sku"] = rec.get("object_id")  # per-task object identity; no SKU master in the sim
        add(rec, "GraspAttempt", n, "picker", "pick_attempt", payload)

    for n, rec in enumerate(_read_stream(episode_dir, "GripperSensorSample"), 1):
        add(rec, "GripperSensorSample", n, "picker", "gripper_sample", _payload(rec))

    for n, rec in enumerate(_read_stream(episode_dir, "VisionObservation"), 1):
        payload = _payload(rec, {"confidence"})
        payload["vision_confidence"] = rec.get("confidence")  # one key across vision and grasp records
        add(rec, "VisionObservation", n, "camera", "vision_observation", payload)

    for n, rec in enumerate(_read_stream(episode_dir, "SafetyControllerEvent"), 1):
        add(rec, "SafetyControllerEvent", n, _robot_source(rec["robot_id"]),
            f"safety_{rec['event']}", _payload(rec, {"event", "zone"}), zone=rec.get("zone"))

    for n, rec in enumerate(_read_stream(episode_dir, "NetworkHealthSample"), 1):
        add(rec, "NetworkHealthSample", n, "network", "network_sample", _payload(rec))

    entities = [Entity(entity_id=rid, kind="agv" if kind == "agv" else "picker") for rid, kind in sorted(robots.items())]
    return InMemoryStore(events, entities)


def episode_base_ts(episode_dir: str | Path) -> datetime:
    """sim time 0 as a wall-clock timestamp, derived from any record's (timestamp, time_s) pair."""
    for stream in STREAMS:
        records = _read_stream(Path(episode_dir), stream)
        if records:
            rec = records[0]
            return datetime.fromisoformat(rec["timestamp"]) - timedelta(seconds=rec["time_s"])
    raise FileNotFoundError(f"no obs streams under {episode_dir}")


def incidents_from_truth(episode_dir: str | Path, margin_s: float = 60.0) -> list[tuple[Incident, GroundTruth]]:
    """Build Incident + GroundTruth per injected fault. Eval-side only; detectors never read truth/.

    Stand-in for the detection layer until the anomaly-detection alerts land; swap for
    incident_from_alert() when Muskan's alert format is final.
    """
    episode_dir = Path(episode_dir)
    base = episode_base_ts(episode_dir)
    faults = json.loads((episode_dir / "truth" / "faults.json").read_text())
    out: list[tuple[Incident, GroundTruth]] = []
    for i, f in enumerate(faults):
        kind = f["kind"]
        start = f.get("actual_start_s", f.get("requested_start_s", 0.0))
        end = f.get("actual_end_s", start + f.get("duration_s", 0.0))
        inc = Incident(
            incident_id=f"{episode_dir.name}-{kind}-{i}",
            symptom=FAULT_TO_SYMPTOM.get(kind, "throughput_drop"),
            primary_entity=(f.get("targets") or ["unknown"])[0],
            zone=None,
            window_start=base + timedelta(seconds=max(0.0, start - margin_s)),
            window_end=base + timedelta(seconds=end + margin_s),
            detector_hits=[f"truth_{kind}"],
        )
        out.append((inc, GroundTruth(incident_id=inc.incident_id, cause_id=FAULT_TO_CAUSE.get(kind, kind))))
    return out


def incident_from_alert(alert: dict, base_ts: datetime, episode_id: str = "episode") -> Incident:
    """Map a detection-layer alert to an Incident.

    Expected keys per the architecture doc: window_start_s, window_end_s, entity_type,
    entity_id, rule_hits (optional). The symptom is inferred from the entity type; the agent
    does not get told the cause. Adjust once the alert schema is final.
    """
    etype = alert.get("entity_type", "fleet")
    symptom = "pick_failures" if etype == "picker" else "agv_stopped" if etype == "agv" else "throughput_drop"
    return Incident(
        incident_id=alert.get("alert_id", f"{episode_id}-alert"),
        symptom=symptom,
        primary_entity=alert.get("entity_id", "fleet"),
        zone=None,
        window_start=base_ts + timedelta(seconds=float(alert["window_start_s"]) - 120),
        window_end=base_ts + timedelta(seconds=float(alert["window_end_s"]) + 15),
        detector_hits=list(alert.get("rule_hits", [])) or ["anomaly_score"],
    )
