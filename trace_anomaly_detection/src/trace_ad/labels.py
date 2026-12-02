"""Labels. The only module that reads an episode's truth/ directory.

Used for threshold tuning (validation) and reporting. Never import this from
feature, model, rule or alert code.
"""
import json
from pathlib import Path

import pandas as pd

from .windows import ENTITIES, KEYS, key_frame

NEAR_S = 120.0
POSITIVE_FRAC = 0.5
EVENT_COLUMNS = ["episode_id", "split", "duration_s", "kind", "fault_id", "t0", "end_s",
                 "severity", "entities"]
CONFOUNDER_COLUMNS = ["episode_id", "split", "type", "t0", "end_s", "target", "attempt_count"]


def load_truth(data_root, episode_id):
    """(fault or None, list of confounders)."""
    truth = Path(data_root) / "data" / episode_id / "truth"
    faults = json.loads((truth / "faults.json").read_text())
    if len(faults) > 1:
        raise ValueError(f"{episode_id}: expected at most one fault")
    return (faults[0] if faults else None), json.loads((truth / "confounders.json").read_text())


def overlap(start, end, t0, t1) -> float:
    return max(0.0, min(end, t1) - max(start, t0))


def matching_entities(fault) -> set:
    if fault is None:
        return set()
    if fault["type"] == "deadlock":
        # `targets` are the AGVs in the loop. In batch_002 `wait_for_cycle` was the
        # same list; in batch_004 it differs for 36 of 50 deadlocks and does not
        # match the loop seen in RobotState, while `targets` matches it every time.
        return {"fleet", *fault["targets"]}
    if fault["type"] == "vacuum_leak":
        return {"fleet", *fault["targets"]}
    raise ValueError(f"unknown fault type {fault['type']!r}")


def phase(start, end, t0, t1) -> str:
    if overlap(start, end, t0, t1) > 0:
        return "active"
    if t0 - NEAR_S <= end <= t0:
        return "pre"
    if t1 <= start <= t1 + NEAR_S:
        return "recovery"
    return "none"


def label_window(start, end, fault, matches):
    """(overlap_frac, is_anomaly, mask) for one row."""
    if fault is None:
        return 0.0, 0, False
    frac = overlap(start, end, fault["t0"], fault["actual_end_s"]) / (end - start)
    if not matches:
        return frac, 0, False
    return frac, int(frac >= POSITIVE_FRAC), 0 < frac < POSITIVE_FRAC


def confounder_name(c) -> str:
    """Confounder type, with multi-attempt bad-seal bursts (batch_004+) kept apart."""
    if c["type"] == "imperfect_seal" and c.get("attempt_count", 1) > 1:
        return "imperfect_seal_burst"
    return c["type"]


def relevant_confounders(confounders, entity_id):
    """Fleet rows see every confounder; robots only those targeting them."""
    return [c for c in confounders if entity_id == "fleet" or c["target"] == entity_id]


def label_episode(data_root, episode_id, split, duration_s, window_s=60, stride_s=15):
    fault, confounders = load_truth(data_root, episode_id)
    entities = matching_entities(fault)
    per_entity = {e: relevant_confounders(confounders, e)
                  for group in ENTITIES.values() for e in group}
    tables = {}
    for kind in ENTITIES:
        keys = key_frame(episode_id, split, kind, duration_s, window_s, stride_s)
        rows = []
        for start, end, entity in zip(keys["window_start"], keys["window_end"],
                                      keys["entity_id"]):
            matches = entity in entities
            frac, anomaly, mask = label_window(start, end, fault, matches)
            rows.append({
                "entity_match": matches, "overlap_frac": frac, "is_anomaly": anomaly,
                "mask": mask,
                "fault_type": fault["type"] if fault else None,
                "fault_id": fault["fault_id"] if fault else None,
                "severity": float(fault["severity"]) if fault else float("nan"),
                "phase": (phase(start, end, fault["t0"], fault["actual_end_s"])
                          if fault else "none"),
                "confounders": sorted({confounder_name(c) for c in per_entity[entity]
                                       if overlap(start, end, c["t0"],
                                                  c["t0"] + c["duration"]) > 0}),
            })
        tables[kind] = pd.concat([keys[KEYS], pd.DataFrame(rows)], axis=1)

    event = {"episode_id": episode_id, "split": split, "duration_s": duration_s,
             "kind": fault["type"] if fault else "normal",
             "fault_id": fault["fault_id"] if fault else None,
             "t0": fault["t0"] if fault else float("nan"),
             "end_s": fault["actual_end_s"] if fault else float("nan"),
             "severity": float(fault["severity"]) if fault else float("nan"),
             "entities": sorted(entities)}
    tables["events"] = pd.DataFrame([event], columns=EVENT_COLUMNS)
    tables["confounder_events"] = pd.DataFrame(
        [(episode_id, split, confounder_name(c), float(c["t0"]),
          float(c["t0"] + c["duration"]), c["target"], int(c.get("attempt_count", 1)))
         for c in confounders], columns=CONFOUNDER_COLUMNS)
    return tables
