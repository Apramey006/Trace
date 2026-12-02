"""v2-style IF threshold sweep on validation -> reports/if_sweep_validation.md.

Raw window scores, no post-processing, false alarms on normal episodes only:
the method v2 was chosen with. Comparison only; the all-IF detector is chosen
by scripts/tune.py. Never reads test rows or changes models/thresholds.json.
"""
import json

import joblib
import pandas as pd

from trace_ad import metrics
from trace_ad.detect import run
from trace_ad.evaluate import CASES, md
from trace_ad.incidents import find_incidents
from trace_ad.settings import load_settings
from trace_ad.tables import load_features, load_labels
from trace_ad.thresholds import false_alarm_threshold
from trace_ad.windows import ENTITIES

# False alarms allowed on validation normal episodes, per entity type.
ALLOWED = [10, 7, 5, 3, 2, 1, 0]
IF_SETS = [("fleet", "agv", "picker"), ("fleet", "picker"), ("picker",)]


def summarize(incidents, events, fault, kind=None):
    res = metrics.event_results(incidents, events[events["kind"] == fault], kind)
    return res, metrics.event_summary(res)


def main():
    cfg = load_settings()
    stride = cfg["stride_s"]
    thresholds = json.loads((cfg["dirs"]["models"] / "thresholds.json").read_text())
    bundles = {k: joblib.load(cfg["dirs"]["models"] / f"{k}.joblib") for k in ENTITIES}
    features, labels = load_features(cfg, "validation"), load_labels(cfg, "validation")
    events = labels["events"]
    hours = metrics.normal_hours(events)
    normal = set(events.loc[events["kind"] == "normal", "episode_id"])
    det = run(features, thresholds, bundles)

    cuts = {}
    for kind, d in det.items():
        mask = d["table"]["episode_id"].isin(normal).to_numpy()
        for n in ALLOWED:
            cuts[kind, n], _ = false_alarm_threshold(
                d["table"][mask], d["scores"]["if"][mask], hours, n / hours, stride)

    def flags(kind, n, use_if, use_rules):
        d = det[kind]
        out = pd.Series(False, index=d["table"].index)
        if use_if:
            out |= d["scores"]["if"] > cuts[kind, n]
        if use_rules and "rules" in d["flags"]:
            out |= d["flags"]["rules"]
        return out.to_numpy()

    rows = []
    for kind, fault in CASES:
        keep = metrics.eval_rows(labels[kind], fault)
        y = labels[kind].loc[keep, "is_anomaly"]
        for n in ALLOWED:
            f = flags(kind, n, True, False)
            inc = find_incidents(det[kind]["table"], f, stride)
            _, s = summarize(inc, events, fault, kind)
            w = metrics.window_metrics(y, f[keep])
            rows.append({"entity": kind, "fault": fault, "allowed": n,
                         "threshold": cuts[kind, n],
                         "FA/h": len(metrics.false_alarms(inc, events)) / hours,
                         "detected": f"{s['detected']}/{s['faults']}",
                         "median lat": s["latency median"], "p90 lat": s["latency p90"],
                         "precision": w["precision"], "recall": w["recall"], "F1": w["F1"]})
    per_entity = pd.DataFrame(rows)

    rows = []

    def add(name, types, n, use_if, use_rules):
        parts = [find_incidents(det[k]["table"], flags(k, n, use_if and k in types, use_rules),
                                stride) for k in det]
        inc = pd.concat([p for p in parts if len(p)], ignore_index=True)
        _, dl = summarize(inc, events, "deadlock")
        leak, lk = summarize(inc, events, "vacuum_leak")
        mild = leak[leak["severity"] < 0.4]
        rows.append({"detector": name, "IF on": "+".join(types) if use_if else "-",
                     "allowed each": n if use_if else "-",
                     "deadlocks": dl["detected"], "leaks": lk["detected"],
                     "mild leaks": f"{int(mild['detected'].sum())}/{len(mild)}",
                     "FA/h": len(metrics.false_alarms(inc, events)) / hours,
                     "deadlock median": dl["latency median"],
                     "leak median": lk["latency median"], "leak p90": lk["latency p90"]})

    add("rules", (), 0, False, True)
    for types in IF_SETS:
        for n in ALLOWED:
            if types != ("picker",):  # picker IF alone cannot see deadlocks
                add("IF only", types, n, True, False)
            add("rules + IF", types, n, True, True)
    system = pd.DataFrame(rows)

    text = "\n".join([
        "# IF threshold sweep (validation only)\n",
        "v2-style sweep (raw scores, no post-processing), for comparison. The all-IF "
        "detector is chosen in tune_validation.md.\n\n"
        f"`allowed` is the number of false alarms permitted per entity type over {hours:.1f} "
        "normal hours. 10 was the original setting (at most 1/h); picker IF now uses 2. 0 sets the threshold at the "
        "highest normal validation score, so its 0 FA/h is by construction and is not an "
        "estimate of the rate on new data.\n",
        "## IF alone, per entity type\n", md(per_entity),
        "## Whole system\n", md(system, 2)])
    path = cfg["dirs"]["reports"] / "if_sweep_validation.md"
    path.write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
