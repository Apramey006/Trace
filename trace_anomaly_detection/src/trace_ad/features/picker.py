"""Picker features: one row per window.

Every value uses only records with time_s < window_end. History features look
back past the window start (last N grasps, last 5 minutes), never forward.
"""
import numpy as np
import pandas as pd

from ..windows import key_frame, slices, window_starts
from .common import NETWORK, count_in_windows, network_features

PICKER = "picker_0"
LOOKBACK_S = 300.0
LAST_N = 10
FROM_ATTEMPTS = ["success_rate", "mean_attempt_duration_s", "max_attempt_number"]
FROM_GRIPPER = ["min_pressure_kpa", "mean_pressure_kpa", "frac_seal_true", "max_slip",
                "mean_force_n"]
# Features of the v2 detector (batch_002), kept for baselines and comparison.
BASE = ["n_attempts", "no_attempts", "n_seal_failed", "n_slip", *FROM_ATTEMPTS,
        *FROM_GRIPPER, "n_retry_samples", "n_task_failed_grasp",
        "mean_vision_confidence", *NETWORK]
# Grasp history: separates an ongoing leak from a one-off or short burst of bad seals.
HISTORY = ["success_rate_last10", "fail_streak", "fails_last_5min", "min_p_last5_mean",
           "min_p_last10_slope", "seal_time_last5_mean", "idle_pressure_mean",
           "mean_torque_in_grasp"]
FEATURES = BASE + HISTORY
# Undefined without attempts / in-grasp gripper samples / detections. Left as NaN
# here; the model pipeline imputes the train median (fit on train only).
NULLABLE = [*FROM_ATTEMPTS, *FROM_GRIPPER, "mean_vision_confidence", "success_rate_last10",
            "min_p_last5_mean", "min_p_last10_slope", "seal_time_last5_mean",
            "idle_pressure_mean", "mean_torque_in_grasp"]


def attempt_history(attempts, gripper):
    """Per attempt, available at its end (GraspAttempt.time_s): min pressure,
    time to first seal, failure flag and failure streak."""
    in_att = gripper[gripper["attempt_id"].notna()]
    per = in_att.groupby("attempt_id").agg(min_p=("pressure_kpa_abs", "min"),
                                           t_first=("time_s", "min"))
    first_seal = in_att[in_att["seal"].astype(bool)].groupby("attempt_id")["time_s"].min()
    per["seal_time"] = first_seal - per["t_first"]
    att = attempts.join(per, on="attempt_id")
    att["seal_time"] = att["seal_time"].fillna(att["duration_s"])  # never sealed
    att["fail"] = att["outcome"] != "success"
    streak, run = [], 0
    for f in att["fail"]:
        run = run + 1 if f else 0
        streak.append(run)
    att["streak"] = streak
    return att.reset_index(drop=True)


def history_rows(att, idle, starts, window_s):
    t_att = att["time_s"].to_numpy(dtype=float)
    rows = []
    for start, (ilo, ihi) in zip(starts, slices(idle["time_s"], starts, window_s)):
        end = start + window_s
        k = int(np.searchsorted(t_att, end, "left"))  # attempts finished before end
        last = att.iloc[max(0, k - LAST_N):k]
        last5 = att.iloc[max(0, k - 5):k]
        recent = att[(att["time_s"] >= end - LOOKBACK_S) & (att["time_s"] < end)]
        slope = np.nan
        if len(last) >= 3 and last["min_p"].notna().sum() >= 3:
            x = np.arange(len(last), dtype=float)
            y = last["min_p"].to_numpy(dtype=float)
            ok = ~np.isnan(y)
            slope = float(np.polyfit(x[ok], y[ok], 1)[0])
        i = idle.iloc[ilo:ihi]
        rows.append({
            "success_rate_last10": 1.0 - last["fail"].mean() if len(last) else np.nan,
            "fail_streak": float(att["streak"].iloc[k - 1]) if k else 0.0,
            "fails_last_5min": float(recent["fail"].sum()),
            "min_p_last5_mean": last5["min_p"].mean() if len(last5) else np.nan,
            "min_p_last10_slope": slope,
            "seal_time_last5_mean": last5["seal_time"].mean() if len(last5) else np.nan,
            "idle_pressure_mean": i["pressure_kpa_abs"].mean() if len(i) else np.nan,
        })
    return rows


def build(obs, episode_id, split, duration_s, window_s=60, stride_s=15):
    keys = key_frame(episode_id, split, "picker", duration_s, window_s, stride_s)
    starts = window_starts(duration_s, window_s, stride_s)
    attempts = obs["GraspAttempt"]
    all_gripper = obs["GripperSensorSample"]
    gripper = all_gripper[all_gripper["attempt_id"].notna()]
    vision = obs["VisionObservation"]

    rows = []
    for (alo, ahi), (glo, ghi), (vlo, vhi) in zip(
            slices(attempts["time_s"], starts, window_s),
            slices(gripper["time_s"], starts, window_s),
            slices(vision["time_s"], starts, window_s)):
        a, g, v = attempts.iloc[alo:ahi], gripper.iloc[glo:ghi], vision.iloc[vlo:vhi]
        row = dict.fromkeys(FROM_ATTEMPTS + FROM_GRIPPER + ["mean_vision_confidence"], np.nan)
        row.update(n_attempts=len(a), no_attempts=len(a) == 0,
                   n_seal_failed=(a["outcome"] == "seal_failed").sum(),
                   n_slip=(a["outcome"] == "slip").sum())
        if len(a):
            row.update(success_rate=(a["outcome"] == "success").mean(),
                       mean_attempt_duration_s=a["duration_s"].mean(),
                       max_attempt_number=a["attempt_number"].max())
        if len(g):
            row.update(min_pressure_kpa=g["pressure_kpa_abs"].min(),
                       mean_pressure_kpa=g["pressure_kpa_abs"].mean(),
                       frac_seal_true=g["seal"].astype(bool).mean(),
                       max_slip=g["slip"].max(), mean_force_n=g["force_n"].mean(),
                       mean_torque_in_grasp=g["torque_nm"].abs().mean())
        if len(v):
            row["mean_vision_confidence"] = v["confidence"].mean()
        rows.append(row)
    out = pd.DataFrame(rows)
    if "mean_torque_in_grasp" not in out:
        out["mean_torque_in_grasp"] = np.nan
    hist = history_rows(attempt_history(attempts, all_gripper),
                        all_gripper[all_gripper["attempt_id"].isna()], starts, window_s)
    out = pd.concat([out, pd.DataFrame(hist, index=out.index)], axis=1)

    states, tasks = obs["RobotState"], obs["WarehouseTaskEvent"]
    out["n_retry_samples"] = count_in_windows(
        states, (states["robot_id"] == PICKER) & (states["status"] == "RETRY"), starts, window_s)
    out["n_task_failed_grasp"] = count_in_windows(
        tasks, (tasks["event"] == "failed") & (tasks["reason"] == "grasp_attempts_exhausted"),
        starts, window_s)
    out = pd.concat([out, pd.DataFrame(network_features(obs, PICKER, starts, window_s))], axis=1)
    return pd.concat([keys, out[FEATURES].astype(float)], axis=1)
