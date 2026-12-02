"""AGV features: one row per AGV per window."""
import pandas as pd

from ..windows import AGVS, key_frame, slices, window_starts
from .common import (NETWORK, age_at_window_end, agv_samples, count_in_windows,
                     longest_run, max_edge_persistence, network_features, run_lengths)

BASE = ["frac_waiting", "max_wait_s", "frac_stopped", "mean_speed",
        "n_distinct_blockers", "max_blocked_persistence_s", "in_cycle_seconds",
        "n_stall_events", "n_task_completed", "n_task_delayed", "n_task_failed",
        *NETWORK]
# How long this AGV has been in a loop (looks back across windows, never forward).
LOOP = ["cycle_age_s", "max_cycle_run_s"]
FEATURES = BASE + LOOP
NULLABLE = []


def build(obs, episode_id, split, duration_s, window_s=60, stride_s=15, samples=None):
    keys = key_frame(episode_id, split, "agv", duration_s, window_s, stride_s)
    starts = window_starts(duration_s, window_s, stride_s)
    samples = agv_samples(obs) if samples is None else samples
    tasks, safety = obs["WarehouseTaskEvent"], obs["SafetyControllerEvent"]

    frames = []
    for agv in AGVS:
        mine = samples[samples["robot_id"] == agv]
        rows = []
        for lo, hi in slices(mine["time_s"], starts, window_s):
            w = mine.iloc[lo:hi]
            rows.append({
                "frac_waiting": w["waiting"].mean(),
                "max_wait_s": w["wait_s"].max(),
                "frac_stopped": w["stopped"].mean(),
                "mean_speed": w["speed"].mean(),
                "n_distinct_blockers": w["blocked_by"].nunique(),
                "max_blocked_persistence_s": max_edge_persistence(w),
                "in_cycle_seconds": w["in_cycle"].sum(),
                "max_cycle_run_s": longest_run(w["time_s"], w["in_cycle"]),
            })
        out = pd.DataFrame(rows)
        out["cycle_age_s"] = age_at_window_end(
            mine["time_s"], run_lengths(mine["time_s"], mine["in_cycle"]), starts, window_s)
        my_tasks = tasks["robot_id"] == agv
        for name, df, mask in (
            ("n_stall_events", safety, (safety["robot_id"] == agv) & (safety["event"] == "stall")),
            ("n_task_completed", tasks, my_tasks & (tasks["event"] == "completed")),
            ("n_task_delayed", tasks, my_tasks & (tasks["event"] == "delayed")),
            ("n_task_failed", tasks, my_tasks & (tasks["event"] == "failed")),
        ):
            out[name] = count_in_windows(df, mask, starts, window_s)
        out = pd.concat([out, pd.DataFrame(network_features(obs, agv, starts, window_s))], axis=1)
        out["entity_id"], out["window_start"] = agv, starts
        frames.append(out)
    merged = keys.merge(pd.concat(frames), on=["window_start", "entity_id"],
                        how="left", validate="one_to_one")
    merged[FEATURES] = merged[FEATURES].astype(float)
    return merged[[*keys.columns, *FEATURES]]
