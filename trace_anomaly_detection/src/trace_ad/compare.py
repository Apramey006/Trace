"""One scoring rule for every detector, so v1, v2, R1 and all-IF variants can be
compared on the same split. Uses labels: evaluation only.

An incident detects a fault if its entity matches the fault (fleet, or an AGV in
the loop -> deadlock; picker -> leak) and its first window ends in
(t0, end + window). Alerts already open at t0 are neither. Everything else is a
false alarm, over hours that exclude every fault + one window.
"""
import numpy as np
import pandas as pd

from .metrics import classify_incident
from .thresholds import FAULT_OF


def incidents_from_runs(g, flags, kind, window_s=60) -> pd.DataFrame:
    first, last = g.runs(flags)
    return pd.DataFrame({"episode_id": g.ep[first], "entity_type": kind,
                         "entity_id": g.entity[first], "start_s": g.start[first],
                         "first_end_s": g.start[first] + window_s,
                         "end_s": g.start[last] + window_s})


def score(incidents, events, window_s=60) -> dict:
    ev = events.set_index("episode_id")
    det, fa, fa_normal, per_fault = [], 0, 0, {}
    for r in incidents.itertuples():
        e = ev.loc[r.episode_id]
        match = (e["kind"] == FAULT_OF[r.entity_type]
                 and (r.entity_type != "agv" or r.entity_id in e["entities"]))
        kind = (classify_incident(r.first_end_s, r.end_s, e["t0"], e["end_s"], window_s)
                if match else "unrelated")
        if kind == "detects":
            det.append((r.episode_id, e["kind"], r.first_end_s - e["t0"], e["severity"]))
            per_fault[r.episode_id] = per_fault.get(r.episode_id, 0) + 1
        elif kind == "unrelated":
            fa += 1
            fa_normal += e["kind"] == "normal"
    d = pd.DataFrame(det, columns=["ep", "kind", "lat", "sev"])
    first = d.groupby(["ep", "kind"]).agg(lat=("lat", "min"), sev=("sev", "first")).reset_index()
    faults = events[events["kind"] != "normal"]
    hours = (events["duration_s"].sum() - (faults["end_s"] - faults["t0"] + window_s).sum()) / 3600
    normal_h = events.loc[events["kind"] == "normal", "duration_s"].sum() / 3600
    out = {}
    for kind, label in (("deadlock", "deadlock"), ("vacuum_leak", "leak")):
        x = first[first["kind"] == kind]
        n = int((events["kind"] == kind).sum())
        out[f"{label} caught"] = f"{len(x)}/{n}"
        out[f"{label} p50 s"] = x["lat"].median()
        out[f"{label} p90 s"] = x["lat"].quantile(0.9)
        if kind == "vacuum_leak":
            mild = events[(events["kind"] == kind) & (events["severity"] <= 0.4)]
            out["mild leaks caught"] = f"{int((x['sev'] <= 0.4).sum())}/{len(mild)}"
        eps = set(x["ep"])
        out[f"alerts per {label}"] = (sum(per_fault[e] for e in eps) / len(eps)) if eps else np.nan
    out.update({"false alarms": fa, "FA/h": fa / hours,
                "FA/h normal episodes": fa_normal / normal_h, "alerts": len(incidents)})
    return out


def by_entity(incidents, events, window_s=60) -> list:
    rows = []
    for kind in ("fleet", "agv", "picker"):
        sub = incidents[incidents["entity_type"] == kind]
        if len(sub):
            s = score(sub, events, window_s)
            rows.append({"entity": kind, "alerts": len(sub), "false alarms": s["false alarms"],
                         "FA/h": s["FA/h"], "FA/h normal episodes": s["FA/h normal episodes"]})
    return rows


def confounders_of_false_alarms(incidents, labels, events, window_s=60) -> pd.DataFrame:
    """Confounders overlapping the first window of each false alarm, vs how often
    windows overlap them anyway. `labels` covers the incidents' entity type."""
    ev = events.set_index("episode_id")
    lab = labels.set_index(["episode_id", "entity_id", "window_start"])["confounders"]
    counts, n = {}, 0
    for r in incidents.itertuples():
        e = ev.loc[r.episode_id]
        match = (e["kind"] == FAULT_OF[r.entity_type]
                 and (r.entity_type != "agv" or r.entity_id in e["entities"]))
        if match and classify_incident(r.first_end_s, r.end_s, e["t0"], e["end_s"],
                                       window_s) != "unrelated":
            continue
        n += 1
        for c in list(lab.get((r.episode_id, r.entity_id, r.start_s), [])) or ["none"]:
            counts[c] = counts.get(c, 0) + 1
    background = labels["confounders"].map(set)
    rows = [{"confounder": c, "false alarms": k, "% of false alarms": 100 * k / max(n, 1),
             "% of all windows": 100 * background.map(
                 lambda s, c=c: (c in s) if c != "none" else not s).mean()}
            for c, k in sorted(counts.items(), key=lambda kv: -kv[1])]
    return pd.DataFrame(rows, columns=["confounder", "false alarms", "% of false alarms",
                                       "% of all windows"])
