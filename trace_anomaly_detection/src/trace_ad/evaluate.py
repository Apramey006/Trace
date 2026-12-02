"""Build the evaluation report for one split."""
import pandas as pd
from sklearn.metrics import roc_auc_score

from . import io, metrics, plots
from .features import FEATURES
from .incidents import find_incidents

CASES = [("fleet", "deadlock"), ("fleet", "vacuum_leak"), ("agv", "deadlock"),
         ("picker", "vacuum_leak")]
DETECTORS = ["rules", "if", "combined", "final"]  # final = what raises alerts
SLICES = {
    "vacuum_leak": ("severity", [("0.2-0.4", 0.2, 0.4), ("0.4-0.7", 0.4, 0.7),
                                 ("0.7-1.0", 0.7, float("inf"))]),
    "deadlock": ("duration_s", [("<120 s", 0, 120), ("120-180 s", 120, 180.000001),
                                (">180 s", 180.000001, float("inf"))]),
}


def batch_line(identity) -> str:
    return (f"- Batch: `master_seed={identity['master_seed']}` "
            f"`simulator={identity['simulator_code_sha256']}`")


def scored_test_report(paths, identity):
    """First existing test report for this batch, else None. Reports written
    before batch lines existed are matched by their simulator code hash."""
    line = batch_line(identity)
    for p in paths:
        if not p.exists():
            continue
        text = p.read_text()
        if line in text or ("- Batch:" not in text
                            and str(identity["simulator_code_sha256"]) in text):
            return p
    return None


def md(rows, digits=3) -> str:
    df = rows if isinstance(rows, pd.DataFrame) else pd.DataFrame(rows)
    if df.empty:
        return "_None._\n"

    def cell(v):
        if isinstance(v, float):
            return "-" if pd.isna(v) else f"{v:.{digits}f}"
        return str(v)
    return df.map(cell).to_markdown(index=False, disable_numparse=True) + "\n"


def first_failed_grasps(data_root, events) -> dict:
    """First non-success attempt inside each leak, from the observable stream."""
    out = {}
    for ev in events[events["kind"] == "vacuum_leak"].itertuples():
        g = io.load_stream(data_root, ev.episode_id, "GraspAttempt")
        bad = g[(g["time_s"] >= ev.t0) & (g["time_s"] < ev.end_s) & (g["outcome"] != "success")]
        out[ev.episode_id] = bad["time_s"].min()
    return out


def shortcut_check(features, labels, bundles, limit) -> pd.DataFrame:
    """Single-feature ROC-AUC, direction-agnostic. Validation only."""
    rows = []
    for kind, fault in CASES:
        keep = metrics.eval_rows(labels[kind], fault)
        y = labels[kind].loc[keep, "is_anomaly"]
        x = features[kind].loc[keep, FEATURES[kind]].fillna(bundles[kind]["median"])
        for name in FEATURES[kind]:
            auc = roc_auc_score(y, x[name])
            rows.append({"entity": kind, "fault": fault, "feature": name,
                         "AUC": max(auc, 1 - auc), "direction": "high" if auc >= 0.5 else "low",
                         "flag": f">{limit}" if max(auc, 1 - auc) > limit else ""})
    return pd.DataFrame(rows).sort_values(["entity", "fault", "AUC"],
                                          ascending=[True, True, False], kind="stable")


def all_incidents(detections, detector, stride_s):
    """Incidents per entity type, for the types this detector covers."""
    return {k: find_incidents(d["table"], d["flags"][detector], stride_s)
            for k, d in detections.items() if detector in d["flags"]}


def report_body(split, detections, labels, thresholds, cfg, plot_dir) -> list:
    """Markdown sections 1-5 plus figures."""
    events = labels["events"]
    hours = metrics.normal_hours(events)
    failures = first_failed_grasps(cfg["DATA_ROOT"], events)
    present = [n for n in DETECTORS if any(n in d["flags"] for d in detections.values())]
    incidents = {n: all_incidents(detections, n, cfg["stride_s"]) for n in present}
    pooled = {n: pd.concat([i for i in inc.values() if len(i)], ignore_index=True)
              for n, inc in incidents.items()}

    out = ["## 1. Window level\n",
           "Masked rows are excluded. Each row's negatives leave out the other fault's "
           "positives. `final` is what raises alerts (see `alert_sources` in config.yaml); "
           "`rules`, `if` and `combined` (either one) are comparisons. Only `rules` and "
           "`if` have their own scores, so only they have AUCs.\n"]
    rows = []
    panels = []
    for kind, fault in CASES:
        d, keep = detections[kind], metrics.eval_rows(labels[kind], fault)
        y = labels[kind].loc[keep, "is_anomaly"].to_numpy()
        for name in present:
            if name in d["flags"]:
                score = d["scores"].get(name)
                rows.append({"entity": kind, "fault": fault, "detector": name,
                             **metrics.window_metrics(y, d["flags"][name][keep],
                                                      None if score is None else score[keep])})
        if "if" in d["scores"]:
            cut = thresholds["if"][kind]["f1_threshold"]
            s = d["scores"]["if"][keep]
            rows.append({"entity": kind, "fault": fault, "detector": "if @ max-F1 (reference)",
                         **metrics.window_metrics(y, s > cut, s)})
        if d["scores"]:
            panels.append((f"{kind} / {fault.replace('_', ' ')}", y,
                           {n: s[keep] for n, s in d["scores"].items()}))
    out += [md(rows)]

    out += ["## 2. Event level\n",
            "A fault counts as detected if, on a matching entity, an alert's first flagged "
            "window ends in `(t0, actual_end_s + 60)`. Latency is that `window_end - t0`. "
            "`already active` counts faults with an alert raised at or before t0 and still on "
            "afterwards; that alert earns no credit. `<50% first overlap` counts detections "
            "whose first window is under half fault. Those include real fast detections and "
            "possible lucky false alarms. `system` accepts any matching entity. Times are in "
            "seconds. Time from the first failed grasp is approximate: that failure can be an "
            "ordinary one, and the value can be negative.\n"]
    rows, system = [], {}
    for fault in ("deadlock", "vacuum_leak"):
        faults = events[events["kind"] == fault]
        for kind in [k for k, f in CASES if f == fault] + [None]:
            for name in present:
                if kind and kind not in incidents[name]:
                    continue
                inc = incidents[name][kind] if kind else pooled[name]
                res = metrics.event_results(inc, faults, kind, cfg["window_s"])
                if kind is None:
                    system[fault, name] = res
                rows.append({"fault": fault, "entity": kind or "system", "detector": name,
                             **metrics.event_summary(
                                 res, failures if fault == "vacuum_leak" else None)})
    out += [md(rows, 2)]

    out += ["## 3. Slices (system level)\n"]
    rows = []
    for (fault, name), res in system.items():
        column, bins = SLICES[fault]
        for label, lo, hi in bins:
            part = res[(res[column] >= lo) & (res[column] < hi)]
            s = metrics.event_summary(part)
            rows.append({"fault": fault, "slice": label, "detector": name,
                         **{k: s[k] for k in ("faults", "detected", "rate", "latency median",
                                              "latency p90")}})
    out += [md(rows, 2)]

    out += ["## 4. False alarms on normal episodes\n",
            f"{(events['kind'] == 'normal').sum()} episodes, {hours:.2f} hours. The "
            "IF limits are set per entity type on validation (see config.yaml). Rates "
            "here are on the same data, so expect higher rates on new data. Rules and "
            "combined rates are not capped.\n"]
    rows = []
    for name in present:
        row = {"detector": name}
        for kind in detections:
            inc = incidents[name].get(kind)
            row[f"{kind} /h"] = (len(metrics.false_alarms(inc, events)) / hours
                                 if inc is not None else float("nan"))
        row["total /h"] = len(metrics.false_alarms(pooled[name], events)) / hours
        rows.append(row)
    out += [md(rows, 2)]
    out += ["### By confounder\n",
            "Based on the window that triggered each alert, which is as long as the background "
            "windows. An alert can overlap several types. Compare `% of alerts` with `% of all "
            "windows`: similar values suggest coincidence. Robots match by target; fleet "
            "matches any target.\n"]
    final = present[-1]
    for kind, inc in incidents[final].items():
        out += [f"**{kind}, {final}** ({len(metrics.false_alarms(inc, events))} alerts)\n",
                md(metrics.confounder_breakdown(inc, labels[kind], events), 2)]

    plot_dir.mkdir(parents=True, exist_ok=True)
    suffix = split if "if" in present else f"{split}_rules"
    pr_path = plot_dir / f"pr_{suffix}.png"
    plots.pr_curves(panels, pr_path)
    out += ["## 5. Plots\n", f"![PR curves]({plot_dir.name}/{pr_path.name})\n"]
    if "if" in present:
        for kind in ("normal", "deadlock", "vacuum_leak"):
            ev = next(events[events["kind"] == kind].sort_values("episode_id").itertuples())
            path = plot_dir / f"timeline_{split}_{kind}.png"
            plots.timeline(ev, detections, thresholds, path)
            out += [f"![{kind} timeline]({plot_dir.name}/{path.name})\n"]
    return out
