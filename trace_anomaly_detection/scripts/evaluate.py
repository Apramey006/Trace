"""Evaluate a split -> reports/, plus alerts/ when the models are included.

A batch's test split is scored once. Every report records its batch (seed and
simulator version); --split test is refused if a test report for the same batch
already exists in reports/.
"""
import argparse
import hashlib
import json

import joblib
import pandas as pd

from trace_ad import compare, io
from trace_ad.alerts import build_alerts, write_jsonl
from trace_ad.baselines import all_incidents
from trace_ad.detect import run
from trace_ad.evaluate import batch_line, md, report_body, scored_test_report, shortcut_check
from trace_ad.settings import load_settings
from trace_ad.tables import load_features, load_labels, rule_sweep
from trace_ad.incidents import find_incidents
from trace_ad.windows import ENTITIES


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def comparison(features, labels, thresholds, detections, cfg, split) -> list:
    """Every detector under the same scoring rules (trace_ad.compare)."""
    events = labels["events"]
    inc = {"all-IF (this detector)": pd.concat(
        [find_incidents(d["table"], d["flags"]["final"], cfg["stride_s"])
         for d in detections.values() if "final" in d["flags"]], ignore_index=True)}
    inc.update(all_incidents(features, thresholds, cfg))
    summary = pd.DataFrame([{"detector": k, **compare.score(v, events, cfg["window_s"])}
                            for k, v in inc.items()])
    entity = pd.DataFrame([{"detector": k, **r} for k, v in inc.items()
                           for r in compare.by_entity(v, events, cfg["window_s"])])
    note = ("Thresholds were set on this validation data, so these are in-sample; see "
            "reports/tune_validation.md for cross-validated numbers. "
            if split == "validation" else
            "Every detector is frozen: nothing was fit or tuned on this split. ")
    out = ["## 8. Comparison: all-IF vs baselines\n",
           note + "Same rules for every detector: an alert detects a fault if its entity "
           "matches (fleet or an AGV in the loop for deadlocks, picker for leaks) and its "
           "first window ends in (t0, end + 60 s); everything else is a false alarm, over "
           "all hours outside faults (+60 s).\n",
           md(summary.set_index("detector").T.reset_index().rename(columns={"index": "metric"}), 2),
           "### False alarms by entity\n", md(entity, 2)]
    for kind in ("fleet", "picker"):
        name = "all-IF (this detector)"
        part = inc[name][inc[name]["entity_type"] == kind]
        out += [f"### {kind}: confounders behind all-IF false alarms\n",
                md(compare.confounders_of_false_alarms(part, labels[kind], events,
                                                       cfg["window_s"]), 1)]
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=["validation", "test"], required=True)
    parser.add_argument("--rules-only", action="store_true")
    args = parser.parse_args()
    cfg = load_settings()
    dirs, split = cfg["dirs"], args.split
    dirs["reports"].mkdir(parents=True, exist_ok=True)
    report = dirs["reports"] / f"eval_{split}{'_rules' if args.rules_only else ''}.md"
    if split == "test":
        if args.rules_only:
            parser.error("test is scored once, with the full detector")
        spent = scored_test_report(
            [report],
            io.batch_identity(cfg["DATA_ROOT"]))
        if spent:
            parser.error(f"this batch's test split has already been scored ({spent}); "
                         "use new held-out episodes")

    thresholds = json.loads((dirs["models"] / "thresholds.json").read_text())
    bundles = None if args.rules_only else {
        k: joblib.load(dirs["models"] / f"{k}.joblib") for k in ENTITIES}
    features, labels = load_features(cfg, split), load_labels(cfg, split)
    detections = run(features, thresholds, bundles, cfg["alert_sources"])

    hashes = sorted({io.load_meta(cfg["DATA_ROOT"], e).code_sha256
                     for e in labels["events"]["episode_id"]})
    frozen = [dirs["models"] / "thresholds.json"]
    frozen += [] if args.rules_only else [dirs["models"] / f"{k}.joblib" for k in ENTITIES]
    out = [f"# Evaluation: {split}{' (rules only)' if args.rules_only else ''}\n",
           f"- Episodes: {labels['events']['kind'].value_counts().sort_index().to_dict()}",
           batch_line(io.batch_identity(cfg["DATA_ROOT"])),
           f"- Simulator `code_sha256`: {', '.join(hashes)}",
           "- `git_sha` is null and the data schemas are `draft-1`.",
           "- Frozen inputs (SHA-256 prefix): "
           + ", ".join(f"{p.name} `{sha(p)}`" for p in frozen),
           f"- Rules: `{json.dumps(thresholds['rules'])}`"]
    if bundles:
        out += [f"- IF thresholds (flag when score > threshold): `{json.dumps(thresholds['if'])}`"]
    out += [""]
    out += report_body(split, detections, labels, thresholds, cfg, dirs["reports"] / "plots")

    if split == "validation":
        out += ["## 6. Rule sweeps (validation)\n",
                "R1: 30 cycle-seconds is the baseline. The selected value has the most "
                "detections within 1 false alarm/h, then the lowest median latency. R2 is "
                "fixed at 0.5.\n",
                "**R1, minimum cycle-seconds**\n", md(rule_sweep(cfg, "r1", features, labels), 2),
                "**R2, maximum success rate**\n", md(rule_sweep(cfg, "r2", features, labels), 2)]
        if bundles:
            check = shortcut_check(features, labels, bundles, cfg["shortcut_auc"])
            out += ["## 7. Shortcut check (validation)\n",
                    "ROC-AUC of each feature alone, whichever direction separates better. "
                    "Flagged features nearly solve the task by themselves.\n", md(check)]
    if bundles:
        out += ["## Features the IF cannot use\n",
                "IF cannot split on a feature that is constant in train, so those are left "
                "out of its inputs.\n",
                md([{"entity": k, "feature set": b.get("feature_set", "-"),
                     "inputs": len(b["inputs"]),
                     "constant in train": ", ".join(b["constant_in_train"]) or "-"}
                    for k, b in bundles.items()])]
        out += comparison(features, labels, thresholds, detections, cfg, split)
        alerts = build_alerts(detections, bundles, thresholds, cfg)
        write_jsonl(alerts, dirs["alerts"] / f"{split}.jsonl")
        scores = pd.concat([d["table"][["episode_id", "window_id", "entity_id"]].assign(
            score=d["scores"]["if"], alerting=d["flags"].get("final", False))
            for d in detections.values()], ignore_index=True)
        scores.to_parquet(dirs["reports"] / f"scores_{split}.parquet", index=False)
        print(f"{len(alerts)} alerts")
    report.write_text("\n".join(out) + "\n")
    print(f"wrote {report}")


if __name__ == "__main__":
    main()
