"""Fleet features: one row per window.

Every value uses only records with time_s < window_end. A few look back past
the window start (history: `cycle_age_s`, `completed_last_5min`), never forward.
"""
import numpy as np
import pandas as pd

from ..windows import AGVS, key_frame, slices, window_starts
from .common import (age_at_window_end, agv_samples, count_in_windows, edge_set,
                     graph_stats, longest_run, max_edge_persistence, run_lengths)

LOOKBACK_S = 300.0

# Features of the v2 detector (batch_002), kept for baselines and comparison.
BASE = ["frac_agv_waiting", "max_agvs_waiting", "max_wait_s", "mean_wait_s",
        "frac_agv_stopped", "n_blocked_edges", "max_edge_persistence_s",
        "cycle_seconds", "max_cycle_size", "n_task_completed", "n_task_delayed",
        "n_task_failed_timeout", "n_task_failed_grasp", "p95_segment_dwell_s",
        "n_blocking_events", "n_stall_events"]
# Blocking and flow features used by the all-IF sets.
BLOCKING = ["frac_wait_agv_blocker", "max_edge_persistence_s", "max_chain_len",
            "n_blocked_edges", "n_pending_requests", "oldest_pending_s", "max_grant_wait_s"]
FLOW = ["frac_agv_waiting", "mean_wait_s", "max_wait_s", "n_task_delayed",
        "completed_last_5min", "p95_segment_dwell_s", "frac_idle_no_task"]
EXTRA = ["max_n_chained", "chained_seconds", "max_chained_run_s", "frac_wait_no_blocker",
         "frac_wait_other_blocker"]
# Loop duration, any loop size (2+ AGVs): batch_004 has harmless loops up to 25 s.
LOOP = ["cycle_age_s", "max_cycle_run_s"]

FEATURES = list(dict.fromkeys(BASE + BLOCKING + FLOW + EXTRA + LOOP))
NULLABLE = ["p95_segment_dwell_s"]  # no segment released in the window


def segment_dwells(routes):
    """granted -> released durations per (robot, resource), timed at release."""
    open_grants, rows = {}, []
    for t, robot, event, resource in zip(routes["time_s"], routes["robot_id"],
                                         routes["event"], routes["resource_id"]):
        if event == "granted":
            open_grants[robot, resource] = t
        elif event == "released":
            granted = open_grants.pop((robot, resource), None)
            if granted is not None:
                rows.append((t, t - granted))
    return pd.DataFrame(rows, columns=["time_s", "dwell_s"], dtype=float)


def per_second(samples):
    """One row per AGV timestamp: loop present, blocking chain stats."""
    agvs = set(AGVS)
    edges = {}
    for t, r, b in zip(samples["time_s"], samples["robot_id"], samples["blocked_by"]):
        edges.setdefault(t, set())
        if isinstance(b, str) and b in agvs:
            edges[t].add((r, b))
    sec = pd.DataFrame({"time_s": sorted(edges)}, dtype=float)
    stats = [graph_stats(frozenset(edges[t])) for t in sec["time_s"]]
    sec["chain"] = [s[0] for s in stats]
    sec["chained"] = [s[1] for s in stats]
    size = samples.groupby("time_s")["cycle_size"].max()
    sec["loop"] = sec["time_s"].map(size).fillna(0).to_numpy() > 0
    sec["loop_run"] = run_lengths(sec["time_s"], sec["loop"])
    return sec


def route_waits(routes):
    """(request->grant waits timed at the grant, requests table)."""
    req = routes[routes["event"].isin(["requested", "granted"])]
    open_req, grants = {}, []
    for t, r, ev, res in zip(req["time_s"], req["robot_id"], req["event"], req["resource_id"]):
        if ev == "requested":
            open_req[r, res] = t
        else:
            t0 = open_req.pop((r, res), None)
            if t0 is not None:
                grants.append((t, t - t0))
    grants = pd.DataFrame(grants, columns=["time_s", "wait"], dtype=float)
    return grants, req


def pending_at(req, end):
    """Requests not granted by `end`: (count, oldest age at end)."""
    upto = req[req["time_s"] < end]
    asked = upto[upto["event"] == "requested"].groupby(["robot_id", "resource_id"])["time_s"].max()
    granted = upto[upto["event"] == "granted"].groupby(["robot_id", "resource_id"])["time_s"].max()
    pending = asked[~(granted.reindex(asked.index) >= asked).fillna(False)]
    return float(len(pending)), (float(end - pending.min()) if len(pending) else 0.0)


def build(obs, episode_id, split, duration_s, window_s=60, stride_s=15, samples=None):
    keys = key_frame(episode_id, split, "fleet", duration_s, window_s, stride_s)
    starts = window_starts(duration_s, window_s, stride_s)
    samples = agv_samples(obs) if samples is None else samples
    dwell = segment_dwells(obs["FleetRoutePlan"])
    sec = per_second(samples)
    grants, req = route_waits(obs["FleetRoutePlan"])
    agvs = set(AGVS)
    waiting = samples["status"] == "WAITING"
    blocker_agv = samples["blocked_by"].isin(agvs)
    blocker_none = samples["blocked_by"].isna()
    s = samples.assign(wait_agv=waiting & blocker_agv, wait_none=waiting & blocker_none,
                       wait_other=waiting & ~blocker_agv & ~blocker_none,
                       idle_no_task=(samples["status"] == "IDLE") & samples["task_id"].isna())
    tasks = obs["WarehouseTaskEvent"]
    done_t = tasks.loc[tasks["event"] == "completed", "time_s"].to_numpy(dtype=float)

    rows = []
    for start, (lo, hi), (dlo, dhi), (slo, shi), (glo, ghi) in zip(
            starts, slices(s["time_s"], starts, window_s),
            slices(dwell["time_s"], starts, window_s),
            slices(sec["time_s"], starts, window_s),
            slices(grants["time_s"], starts, window_s)):
        end = start + window_s
        w, sw, g = s.iloc[lo:hi], sec.iloc[slo:shi], grants.iloc[glo:ghi]
        cyclic = w[w["cycle_size"] > 0]
        n_pending, oldest = pending_at(req, end)
        rows.append({
            "frac_agv_waiting": w["waiting"].mean(),
            "max_agvs_waiting": w.groupby("time_s")["waiting"].sum().max(),
            "max_wait_s": w["wait_s"].max(),
            "mean_wait_s": w["wait_s"].mean(),
            "frac_agv_stopped": w["stopped"].mean(),
            "n_blocked_edges": len(edge_set(w)),
            "max_edge_persistence_s": max_edge_persistence(w),
            "cycle_seconds": cyclic["time_s"].nunique(),
            "max_cycle_size": w["cycle_size"].max(),
            "p95_segment_dwell_s": (np.percentile(dwell["dwell_s"].iloc[dlo:dhi], 95)
                                    if dhi > dlo else np.nan),
            "max_chain_len": sw["chain"].max() if len(sw) else 0.0,
            "max_n_chained": sw["chained"].max() if len(sw) else 0.0,
            "chained_seconds": float((sw["chained"] > 0).sum()),
            "max_chained_run_s": longest_run(sw["time_s"], sw["chained"] > 0),
            "max_cycle_run_s": longest_run(sw["time_s"], sw["loop"]),
            "frac_wait_agv_blocker": w["wait_agv"].mean(),
            "frac_wait_no_blocker": w["wait_none"].mean(),
            "frac_wait_other_blocker": w["wait_other"].mean(),
            "frac_idle_no_task": w["idle_no_task"].mean(),
            "max_grant_wait_s": g["wait"].max() if len(g) else 0.0,
            "n_pending_requests": n_pending,
            "oldest_pending_s": oldest,
            "completed_last_5min": float(((done_t >= end - LOOKBACK_S) & (done_t < end)).sum()),
        })
    out = pd.DataFrame(rows)
    out["cycle_age_s"] = age_at_window_end(sec["time_s"], sec["loop_run"], starts, window_s)

    routes, safety = obs["FleetRoutePlan"], obs["SafetyControllerEvent"]
    failed = tasks["event"] == "failed"
    for name, df, mask in (
        ("n_task_completed", tasks, tasks["event"] == "completed"),
        ("n_task_delayed", tasks, tasks["event"] == "delayed"),
        ("n_task_failed_timeout", tasks, failed & (tasks["reason"] == "task_timeout")),
        ("n_task_failed_grasp", tasks, failed & (tasks["reason"] == "grasp_attempts_exhausted")),
        ("n_blocking_events", routes, routes["event"] == "blocking"),
        ("n_stall_events", safety, safety["event"] == "stall"),
    ):
        out[name] = count_in_windows(df, mask, starts, window_s)
    return pd.concat([keys, out[FEATURES].astype(float)], axis=1)
