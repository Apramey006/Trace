"""Alerts for the root-cause agent. Built from observable data only."""
import json
import math

import pandas as pd

from . import io
from .features import agv_samples
from .features.common import edge_set
from .incidents import find_incidents
from .models import top_features
from .windows import ENTITIES

SCHEMA = {"alert_id": str, "episode_id": str, "start_s": float, "end_s": float,
          "window_ids": list, "entity_type": str, "entity_ids": list,
          "implicated_robots": list, "max_score": float, "threshold": float,
          "rule_hits": list, "top_features": list, "evidence_window": dict}


def implicated_robots(samples, start, end) -> list:
    """AGVs on a wait-for cycle during the incident. With no cycle, every AGV on
    a blocked_by edge, so a deadlock alert isn't padded with bystanders."""
    w = samples[(samples["time_s"] >= start) & (samples["time_s"] < end)]
    cyclic = set(w.loc[w["in_cycle"], "robot_id"])
    return sorted(cyclic or {r for edge in edge_set(w) for r in edge})


def build_alerts(detections, bundles, thresholds, cfg) -> list:
    sources = cfg["alert_sources"]
    incidents = [find_incidents(d["table"], d["flags"]["final"], cfg["stride_s"])
                 for d in detections.values() if "final" in d["flags"]]
    incidents = pd.concat(incidents, ignore_index=True).sort_values(
        ["episode_id", "start_s", "entity_type", "entity_id"], kind="stable")
    alerts = []
    for episode, group in incidents.groupby("episode_id", sort=True):
        duration = io.load_meta(cfg["DATA_ROOT"], episode).duration_s
        samples = None
        for number, inc in enumerate(group.itertuples()):
            kind, d = inc.entity_type, detections[inc.entity_type]
            positions = d["table"].index.get_indexer(inc.rows)
            if kind == "fleet":
                if samples is None:
                    samples = agv_samples(
                        {"RobotState": io.load_stream(cfg["DATA_ROOT"], episode, "RobotState")})
                robots = implicated_robots(samples, inc.start_s, inc.end_s)
            else:
                robots = [inc.entity_id]
            hits = d["hits"].loc[inc.rows]
            alerts.append({
                "alert_id": f"{episode}_a{number:03d}", "episode_id": episode,
                "start_s": float(inc.start_s), "end_s": float(inc.end_s),
                "window_ids": list(inc.window_ids),
                "entity_type": kind, "entity_ids": [inc.entity_id],
                "implicated_robots": robots,
                "max_score": float(d["scores"]["if"][positions].max()),
                "threshold": float(thresholds["if"][kind]["threshold"]),
                # Only rules that can raise alerts; empty means IF raised it.
                "rule_hits": ([c for c in hits.columns if hits[c].any()]
                              if sources[kind] == "rules" else []),
                "top_features": top_features(bundles[kind], d["table"].loc[inc.rows]),
                "evidence_window": {"start_s": max(0.0, float(inc.start_s) - 120),
                                    "end_s": min(duration, float(inc.end_s) + 15)},
            })
    for alert in alerts:
        validate(alert)
    return alerts


def validate(alert):
    """Exact keys and types at every level, so no extra field can slip in."""
    def check(ok, what):
        if not ok:
            raise ValueError(f"{alert.get('alert_id')}: bad {what}")

    check(set(alert) == set(SCHEMA), "keys")
    for key, kind in SCHEMA.items():
        check(isinstance(alert[key], kind), key)
    check(alert["alert_id"].startswith(alert["episode_id"] + "_a"), "alert_id")
    check(alert["entity_type"] in ENTITIES, "entity_type")
    check(len(alert["entity_ids"]) == 1
          and alert["entity_ids"][0] in ENTITIES[alert["entity_type"]], "entity_ids")
    robots = set(ENTITIES["agv"] + ENTITIES["picker"])
    check(set(alert["implicated_robots"]) <= robots, "implicated_robots")
    check(alert["window_ids"] and all(w.startswith(alert["episode_id"] + "_w")
                                      for w in alert["window_ids"]), "window_ids")
    check(set(alert["rule_hits"]) <= {"R1_cycle", "R2_grasp_failure"}, "rule_hits")
    check(all(set(f) == {"name", "value", "robust_z"} and math.isfinite(f["value"])
              and math.isfinite(f["robust_z"]) for f in alert["top_features"])
          and len(alert["top_features"]) <= 3, "top_features")
    ev = alert["evidence_window"]
    check(set(ev) == {"start_s", "end_s"}, "evidence_window")
    check(0 <= ev["start_s"] <= alert["start_s"] < alert["end_s"] <= ev["end_s"], "times")
    check(math.isfinite(alert["max_score"]) and math.isfinite(alert["threshold"]), "scores")


def write_jsonl(alerts, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(a, allow_nan=False) + "\n" for a in alerts))
