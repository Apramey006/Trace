"""Choose the all-IF detector and baseline thresholds on validation only.

1. R1 (baseline): best (cycle-seconds, min loop size) within its budget.
2. All-IF: every candidate feature set x post-processing x budget, scored with
   episode-grouped CV (each fold's threshold comes from the other folds). The
   fleet + picker pair that meets config targets with the fewest false alarms
   wins (ties: lower latency). If none meets them all, the pair within the
   false-alarm target that misses the fewest faults wins. Its final threshold
   uses all validation episodes.
3. Baselines: v2 picker threshold (v2's method) and the earlier all-IF recipe.

Writes models/thresholds.json, models/<kind>.joblib, models/baselines/baselines.json,
reports/tune_validation.md and reports/tune_grid_<kind>.csv.
"""
import itertools
import json
import shutil

import joblib
import numpy as np
import pandas as pd

from trace_ad import compare, metrics
from trace_ad.baselines import baseline_dir, candidate_path
from trace_ad.evaluate import md
from trace_ad.models import score
from trace_ad.postprocess import Grouped
from trace_ad.settings import load_settings
from trace_ad.tables import base_rule_params, load_features, load_labels, rule_sweep
from trace_ad.thresholds import (best_f1_threshold, budget_thresholds, choose_r1,
                                 cross_validated_flags, false_alarm_threshold, fault_bounds,
                                 off_fault_hours)

FAULT = {"fleet": "deadlock", "picker": "vacuum_leak"}


def post_grid(det):
    g = det["post_grid"]
    return [{"smooth": s, "k": k, "n": n, "hold": h}
            for s in g["smooth"] for k, n in g["k_of_n"] for h in g["hold"]]


def cv_rows(kind, name, table, scores, events, det, cfg):
    rows = []
    for post in post_grid(det):
        flags, g, _ = cross_validated_flags(table, scores, events, kind, post, det["budgets"],
                                            det["cv_folds"], cfg["window_s"])
        for budget in det["budgets"]:
            inc = compare.incidents_from_runs(g, flags[budget], kind, cfg["window_s"])
            s = compare.score(inc, events, cfg["window_s"])
            label = "deadlock" if kind == "fleet" else "leak"
            n_faults = int((events["kind"] == FAULT[kind]).sum())
            rows.append({"kind": kind, "features": name, **post, "budget/h": budget,
                         "caught": int(s[f"{label} caught"].split("/")[0]),
                         "faults": n_faults,
                         "mild": s["mild leaks caught"] if kind == "picker" else "-",
                         "p50 s": s[f"{label} p50 s"], "p90 s": s[f"{label} p90 s"],
                         "alerts/fault": s[f"alerts per {label}"],
                         "false alarms": s["false alarms"], "FA/h": s["FA/h"]})
    return rows


def meets(row, t):
    """Per-entity targets: everything caught, latency, mild leaks."""
    if row["caught"] < row["faults"]:
        return False
    if row["kind"] == "fleet":
        return row["p90 s"] <= t["deadlock_p90_s"]
    got, n = map(int, row["mild"].split("/"))
    return row["p90 s"] <= t["leak_p90_s"] and got >= t["mild_leaks_min_frac"] * n


def choose(grid, t):
    """Pair with the fewest total false alarms that meets every target, then
    the lowest combined latency. Falls back to the closest pair if none does."""
    fleet, picker = grid[grid["kind"] == "fleet"], grid[grid["kind"] == "picker"]
    ok_f, ok_p = fleet[fleet.apply(meets, axis=1, t=t)], picker[picker.apply(meets, axis=1, t=t)]
    pairs = []
    for (_, f), (_, p) in itertools.product(ok_f.iterrows(), ok_p.iterrows()):
        total = f["FA/h"] + p["FA/h"]
        if total <= t["total_false_alarms_per_hour"]:
            lat = f["p90 s"] / t["deadlock_p90_s"] + p["p90 s"] / t["leak_p90_s"]
            pairs.append((total, lat, f.name, p.name))
    if pairs:
        _, _, fi, pi = min(pairs)
        return grid.loc[fi], grid.loc[pi], True

    # Fallback: keep the false-alarm target and miss as few faults as possible
    # (then mild leaks, then latency vs target, then fewer false alarms).
    pairs = []
    for (_, f), (_, p) in itertools.product(fleet.iterrows(), picker.iterrows()):
        total = f["FA/h"] + p["FA/h"]
        lat = f["p90 s"] / t["deadlock_p90_s"] + p["p90 s"] / t["leak_p90_s"]
        mild = int(p["mild"].split("/")[0])
        pairs.append((total > t["total_false_alarms_per_hour"], -(f["caught"] + p["caught"]),
                      -mild, lat, total, f.name, p.name))
    *_, fi, pi = min(pairs)
    return grid.loc[fi], grid.loc[pi], False


def post_of(row):
    return {k: int(row[k]) for k in ("smooth", "k", "n", "hold")}


def main():
    cfg = load_settings()
    det, models = cfg["detector"], cfg["dirs"]["models"]
    features, labels = load_features(cfg, "validation"), load_labels(cfg, "validation")
    events = labels["events"]
    normal = set(events.loc[events["kind"] == "normal", "episode_id"])
    out = ["# Tuning on validation\n",
           "All-IF rows are 5-fold episode-grouped CV: each fold's threshold comes from the "
           "other folds. False alarms count every alert that does not detect its entity's "
           "fault, over all hours outside that fault (+60 s).\n"]

    # 1. R1 baseline.
    rules = base_rule_params(cfg)
    sweep = rule_sweep(cfg, "r1", features, labels)
    rules["r1_cycle_seconds"], rules["r1_min_cycle_size"] = choose_r1(
        sweep, cfg["r1_max_false_alarms_per_hour"])
    out += ["## R1 sweep (baseline; false alarms/h on normal episodes)\n", md(sweep, 2),
            f"Chosen: {rules['r1_cycle_seconds']} s, loops of {rules['r1_min_cycle_size']}+ "
            "AGVs.\n"]

    # 2. All-IF grid.
    rows, raw = [], {}
    for kind, names in det["candidates"].items():
        for name in names:
            bundle = joblib.load(candidate_path(cfg, kind, name))
            raw[kind, name] = score(bundle, features[kind])
            rows += cv_rows(kind, name, features[kind], raw[kind, name], events, det, cfg)
            print(kind, name, "done", flush=True)
    grid = pd.DataFrame(rows)
    for kind in FAULT:
        grid[grid["kind"] == kind].to_csv(cfg["dirs"]["reports"] / f"tune_grid_{kind}.csv",
                                          index=False)
    f_row, p_row, met = choose(grid, det["targets"])

    thresholds = {"rules": rules, "if": {}}
    for kind, row in (("fleet", f_row), ("picker", p_row)):
        post, budget, name = post_of(row), float(row["budget/h"]), row["features"]
        g = Grouped(features[kind])
        t0, t1 = fault_bounds(g, events, kind)
        thr = budget_thresholds(g, g.sorted(raw[kind, name]), t0, t1,
                                off_fault_hours(events, kind, cfg["window_s"]), post,
                                [budget], cfg["window_s"])[budget]
        keep = metrics.eval_rows(labels[kind])
        thresholds["if"][kind] = {
            "threshold": thr, "feature_set": name, "post": post, "budget_per_hour": budget,
            "cv": {k: (None if isinstance(v, float) and np.isnan(v) else v)
                   for k, v in row.drop(["kind"]).to_dict().items()},
            "f1_threshold": best_f1_threshold(labels[kind].loc[keep, "is_anomaly"],
                                              raw[kind, name][keep])}
        shutil.copy(candidate_path(cfg, kind, name), models / f"{kind}.joblib")

    # AGV IF: comparison only, v2's method (normal episodes, AGVs pooled).
    agv = features["agv"]
    s = score(joblib.load(models / "agv.joblib"), agv)
    is_normal = agv["episode_id"].isin(normal).to_numpy()
    cut, rate = false_alarm_threshold(agv[is_normal], s[is_normal], metrics.normal_hours(events),
                                      det["agv"]["max_false_alarms_per_hour"], cfg["stride_s"])
    keep = metrics.eval_rows(labels["agv"])
    thresholds["if"]["agv"] = {"threshold": cut, "validation_false_alarms_per_hour": rate,
                               "f1_threshold": best_f1_threshold(
                                   labels["agv"].loc[keep, "is_anomaly"], s[keep])}
    (models / "thresholds.json").write_text(json.dumps(thresholds, indent=2) + "\n")

    # 3. Baselines.
    base = {}
    pick = features["picker"]
    s = score(joblib.load(baseline_dir(cfg) / "v2_picker.joblib"), pick)
    is_normal = pick["episode_id"].isin(normal).to_numpy()
    cut, _ = false_alarm_threshold(pick[is_normal], s[is_normal], metrics.normal_hours(events),
                                   cfg["baselines"]["v2"]["picker_max_false_alarms_per_hour"],
                                   cfg["stride_s"])
    base["v2"] = {"picker_threshold": cut}
    base["b002_recipe"] = {}
    for kind, r in cfg["baselines"]["b002_recipe"].items():
        g = Grouped(features[kind])
        t0, t1 = fault_bounds(g, events, kind)
        s = score(joblib.load(candidate_path(cfg, kind, r["features"])), features[kind])
        thr = budget_thresholds(g, g.sorted(s), t0, t1,
                                off_fault_hours(events, kind, cfg["window_s"]),
                                r["post"], [r["budget"]], cfg["window_s"])[r["budget"]]
        base["b002_recipe"][kind] = {**r, "threshold": thr}
    baseline_dir(cfg).mkdir(parents=True, exist_ok=True)
    (baseline_dir(cfg) / "baselines.json").write_text(json.dumps(base, indent=2) + "\n")

    # Report.
    show = ["features", "smooth", "k", "n", "hold", "budget/h", "caught", "faults", "mild",
            "p50 s", "p90 s", "alerts/fault", "false alarms", "FA/h"]
    out += ["## Chosen all-IF detector (CV)\n",
            ("Meets every target in config `detector.targets`.\n" if met else
             "**No configuration met every target.** Chosen instead: within the total "
             "false-alarm target, the pair that misses the fewest faults (then mild leaks, "
             "then latency).\n"),
            md(pd.DataFrame([f_row, p_row])[["kind", *show]], 2),
            f"Total false alarms/h (CV): {f_row['FA/h'] + p_row['FA/h']:.2f}\n"]
    for kind in FAULT:
        g = grid[grid["kind"] == kind]
        per_set = (g.sort_values(["caught", "p90 s", "FA/h"], ascending=[False, True, True])
                   .groupby(["features", "budget/h"]).head(1)
                   .sort_values(["budget/h", "caught", "p90 s"], ascending=[True, False, True]))
        out += [f"## {kind}: each feature set's best post-processing, per budget (CV)\n",
                md(per_set[show], 2)]
    (cfg["dirs"]["reports"] / "tune_validation.md").write_text("\n".join(out) + "\n")
    print("\n".join(out[-6:]))
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "cv"}
                      for k, v in thresholds["if"].items()}, indent=2))


if __name__ == "__main__":
    main()
