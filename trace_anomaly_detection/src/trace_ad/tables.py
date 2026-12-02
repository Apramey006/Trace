"""Load saved tables for one split, and sweep rule settings on them."""
import pandas as pd

from . import metrics
from .incidents import find_incidents
from .rules import r1, r2
from .windows import ENTITIES


def load_features(cfg, split):
    return {k: _load(cfg["dirs"]["features"] / f"{k}.parquet", split) for k in ENTITIES}


def load_labels(cfg, split):
    return {k: _load(cfg["dirs"]["labels"] / f"{k}.parquet", split)
            for k in [*ENTITIES, "events"]}


def _load(path, split):
    return pd.read_parquet(path, filters=[("split", "==", split)]).reset_index(drop=True)


def base_rule_params(cfg):
    r = cfg["rules"]
    return {"r1_cycle_seconds": r["r1_baseline_cycle_seconds"],
            "r1_min_cycle_size": r["r1_min_cycle_size"],
            "r2_max_success_rate": r["r2_max_success_rate"],
            "r2_min_attempts": r["r2_min_attempts"]}


def rule_sweep(cfg, rule, features, labels):
    """R1: every (cycle-seconds, min loop size) pair; R2: each max success rate."""
    r = cfg["rules"]
    kind, fault = ("fleet", "deadlock") if rule == "r1" else ("picker", "vacuum_leak")
    table, events = features[kind], labels["events"]
    if rule == "r1":
        grid = [(v, size) for size in r.get("r1_size_sweep", [r["r1_min_cycle_size"]])
                for v in r["r1_sweep"]]
    else:
        grid = [(v, None) for v in r["r2_sweep"]]
    rows = []
    for value, size in grid:
        flags = (r1(table, value, size) if rule == "r1"
                 else r2(table, value, r["r2_min_attempts"]))
        inc = find_incidents(table, flags, cfg["stride_s"])
        res = metrics.event_results(inc, events[events["kind"] == fault], kind, cfg["window_s"])
        s = metrics.event_summary(res)
        row = {"threshold": value}
        if rule == "r1":
            row["min size"] = size
        rows.append({**row, "faults": s["faults"], "detected": s["detected"],
                     "already active": s["already active"],
                     "<50% first overlap": s["<50% first overlap"],
                     "latency median": s["latency median"], "latency p90": s["latency p90"],
                     "false alarms/h": len(metrics.false_alarms(inc, events))
                     / metrics.normal_hours(events)})
    return pd.DataFrame(rows)
