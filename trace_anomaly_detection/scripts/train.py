"""Fit Isolation Forests on train -> models/.

- models/candidates/<kind>__<set>.joblib: every candidate in config detector.candidates
  (tune.py picks one per entity type and copies it to models/<kind>.joblib)
- models/agv.joblib: AGV IF, comparison only
- models/baselines/v2_picker.joblib: picker IF on v2 features (baseline)
"""
import joblib

from trace_ad.baselines import baseline_dir, candidate_path
from trace_ad.models import fit
from trace_ad.settings import load_settings
from trace_ad.tables import load_features


def main():
    cfg = load_settings()
    features = load_features(cfg, "train")
    det = cfg["detector"]
    jobs = [(kind, name, candidate_path(cfg, kind, name), False)
            for kind, names in det["candidates"].items() for name in names]
    jobs.append(("agv", det["agv"]["features"], cfg["dirs"]["models"] / "agv.joblib", False))
    jobs.append(("picker", cfg["baselines"]["v2"]["picker_features"],
                 baseline_dir(cfg) / "v2_picker.joblib", True))
    for kind, name, path, keep in jobs:
        bundle = fit(kind, features[kind], cfg, feature_set=name, keep_constants=keep)
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(bundle, path)
        print(f"{kind}/{name}: {len(features[kind])} rows, {len(bundle['inputs'])} inputs, "
              f"constant in train: {bundle['constant_in_train']}")


if __name__ == "__main__":
    main()
