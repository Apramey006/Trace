"""Observable-data access. Nothing here can reach labels or simulator configs.

manifest.json also holds outcome fields (e.g. summary.cycle_samples, which gives
deadlocks away), so load_meta returns an explicit whitelist and nothing else.
"""
import gzip
import json
import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

# Columns kept per stream. Identifiers are here for grouping only.
STREAMS = {
    "RobotState": ["time_s", "robot_id", "robot_type", "status", "velocity_mps",
                   "wait_s", "blocked_by", "load_kg", "task_id"],
    "FleetRoutePlan": ["time_s", "robot_id", "event", "blocked_by", "resource_id"],
    "WarehouseTaskEvent": ["time_s", "robot_id", "event", "reason", "task_type", "age_s"],
    "SafetyControllerEvent": ["time_s", "robot_id", "event", "action", "zone"],
    "GraspAttempt": ["time_s", "robot_id", "outcome", "attempt_number", "duration_s",
                     "vision_confidence", "attempt_id"],
    "GripperSensorSample": ["time_s", "robot_id", "pressure_kpa_abs", "seal", "force_n",
                            "torque_nm", "slip", "attempt_id"],
    "VisionObservation": ["time_s", "robot_id", "confidence"],
    "NetworkHealthSample": ["time_s", "robot_id", "latency_ms", "packet_loss_fraction",
                            "rssi_dbm", "connected"],
}
_EPISODE = re.compile(r"ep_\d{4}")


@dataclass(frozen=True)
class EpisodeMeta:
    episode_id: str
    duration_s: float
    records: dict
    code_sha256: str


def _episode_dir(data_root, episode_id) -> Path:
    if not _EPISODE.fullmatch(episode_id):
        raise ValueError(f"bad episode id: {episode_id!r}")
    return Path(data_root) / "data" / episode_id


def batch_identity(data_root) -> dict:
    """Which batch this is (seed and simulator version), from batch_manifest.json.
    Used to tie a test report to its batch. Holds no labels."""
    raw = json.loads((Path(data_root) / "batch_manifest.json").read_text())
    return {"master_seed": raw.get("master_seed"),
            "simulator_code_sha256": raw.get("simulator_code_sha256")}


def load_splits(data_root) -> dict:
    return json.loads((Path(data_root) / "split_manifest.json").read_text())


def load_meta(data_root, episode_id) -> EpisodeMeta:
    raw = json.loads((_episode_dir(data_root, episode_id) / "manifest.json").read_text())
    return EpisodeMeta(episode_id, float(raw["duration_s"]),
                       dict(raw["summary"]["records"]), raw["code_sha256"])


def load_stream(data_root, episode_id, stream) -> pd.DataFrame:
    if stream not in STREAMS:
        raise ValueError(f"unknown stream: {stream!r}")
    path = _episode_dir(data_root, episode_id) / "obs" / f"{stream}.jsonl.gz"
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh]
    # `columns=` keeps the schema when the file is empty (a valid state).
    df = pd.DataFrame(rows, columns=STREAMS[stream])
    df["time_s"] = df["time_s"].astype(float)
    return df.sort_values("time_s", kind="stable", ignore_index=True)


def load_observations(data_root, episode_id) -> dict:
    return {s: load_stream(data_root, episode_id, s) for s in STREAMS}
