"""Helpers shared by the feature builders. Inputs are in-memory stream frames."""
from functools import lru_cache

import networkx as nx
import numpy as np

from ..windows import slices

STOPPED_MPS = 0.01
NETWORK = ["mean_latency_ms", "max_latency_ms", "mean_packet_loss", "min_rssi_dbm",
           "frac_disconnected"]


@lru_cache(maxsize=None)
def cycle_members(edges: frozenset) -> tuple:
    """(robots on any directed cycle, size of the largest cycle)."""
    if len(edges) < 2:
        return frozenset(), 0
    cycles = list(nx.simple_cycles(nx.DiGraph(sorted(edges))))
    return frozenset(r for c in cycles for r in c), max(map(len, cycles), default=0)


def agv_samples(obs):
    """AGV RobotState rows with speed, stopped-on-task flag and cycle columns."""
    df = obs["RobotState"]
    df = df[df["robot_type"] == "agv"].reset_index(drop=True)
    velocity = np.array(df["velocity_mps"].tolist(), dtype=float).reshape(len(df), -1)
    df["speed"] = np.linalg.norm(velocity, axis=1)
    df["stopped"] = (df["speed"] < STOPPED_MPS) & df["task_id"].notna()
    df["waiting"] = df["status"] == "WAITING"

    # Only blockers that are AGVs can be nodes of the AGV wait-for graph.
    agvs = set(df["robot_id"])
    edges = {}
    for t, robot, blocker in zip(df["time_s"], df["robot_id"], df["blocked_by"]):
        if isinstance(blocker, str) and blocker in agvs:
            edges.setdefault(t, set()).add((robot, blocker))
    found = {t: cycle_members(frozenset(e)) for t, e in edges.items()}
    none = (frozenset(), 0)
    df["cycle_size"] = [found.get(t, none)[1] for t in df["time_s"]]
    df["in_cycle"] = [r in found.get(t, none)[0] for t, r in zip(df["time_s"], df["robot_id"])]
    return df


def edge_set(samples):
    blocked = samples[samples["blocked_by"].notna()]
    return set(zip(blocked["robot_id"], blocked["blocked_by"]))


def max_edge_persistence(samples) -> float:
    """Longest run, in consecutive 1 Hz samples, of one robot's unchanged blocker."""
    best = 0
    last = {}  # robot -> (blocker, time, run)
    for t, robot, blocker in zip(samples["time_s"], samples["robot_id"], samples["blocked_by"]):
        if not isinstance(blocker, str):
            last.pop(robot, None)
            continue
        prev = last.get(robot)
        same = prev and prev[0] == blocker and t - prev[1] <= 1.5
        run = prev[2] + 1 if same else 1
        last[robot] = (blocker, t, run)
        best = max(best, run)
    return float(best)


def count_in_windows(df, mask, starts, window_s):
    times = df.loc[mask, "time_s"].to_numpy(dtype=float)
    return np.array([hi - lo for lo, hi in slices(times, starts, window_s)], dtype=float)


def network_features(obs, robot_id, starts, window_s):
    df = obs["NetworkHealthSample"]
    df = df[df["robot_id"] == robot_id]
    latency, loss, rssi = (df[c].to_numpy(dtype=float) for c in
                           ("latency_ms", "packet_loss_fraction", "rssi_dbm"))
    down = ~df["connected"].to_numpy(dtype=bool)
    rows = []
    for lo, hi in slices(df["time_s"], starts, window_s):
        if lo == hi:
            rows.append(dict.fromkeys(NETWORK, np.nan))
            continue
        rows.append(dict(zip(NETWORK, (
            latency[lo:hi].mean(), latency[lo:hi].max(), loss[lo:hi].mean(),
            rssi[lo:hi].min(), down[lo:hi].mean()))))
    return rows


@lru_cache(maxsize=None)
def graph_stats(edges: frozenset) -> tuple:
    """(longest blocking chain in robots, number of AGVs whose blocker is blocked).

    Chain length counts robots on the longest simple path, so a loop of 3 is 3.
    Graphs have at most 5 nodes, so brute-force DFS is cheap.
    """
    out = {}
    for a, b in edges:
        out.setdefault(a, []).append(b)

    def longest(node, seen):
        best = len(seen)
        for nxt in out.get(node, []):
            if nxt not in seen:
                best = max(best, longest(nxt, seen | {nxt}))
        return best

    chain = max((longest(n, frozenset([n])) for n in out), default=0)
    chained = sum(1 for a, b in edges if b in out)
    return chain, chained


def longest_run(times, mask, gap=1.5) -> float:
    """Longest run of consecutive 1 Hz timestamps where mask is True."""
    best = run = 0
    last = None
    for t, m in zip(times, mask):
        if not m:
            run, last = 0, None
            continue
        run = run + 1 if last is not None and t - last <= gap else 1
        last = t
        best = max(best, run)
    return float(best)


def run_lengths(times, mask, gap=1.5) -> np.ndarray:
    """At each sample, how many consecutive 1 Hz samples up to and including it
    have mask True (0 where False). Looks back only."""
    out = np.zeros(len(times))
    run, last = 0, None
    for i, (t, m) in enumerate(zip(times, mask)):
        if not m:
            run, last = 0, None
            continue
        run = run + 1 if last is not None and t - last <= gap else 1
        last = t
        out[i] = run
    return out


def age_at_window_end(times, ages, starts, window_s):
    """Value of `ages` at the last sample before each window end (0 if none).
    Uses history before the window start too, never data after the end."""
    times = np.asarray(times, dtype=float)
    idx = np.searchsorted(times, np.asarray(starts) + window_s, "left") - 1
    return np.where(idx >= 0, np.asarray(ages, dtype=float)[np.maximum(idx, 0)], 0.0)
