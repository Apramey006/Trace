"""Saved-model paths and the comparison detectors (R1 retuned, v2 retrained, and
the earlier all-IF recipe retrained). Uses no labels: flags only."""
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from .incidents import find_incidents
from .models import score
from .postprocess import apply
from .rules import r1


def candidate_path(cfg, kind, name) -> Path:
    safe = name.replace("|", "+")
    return cfg["dirs"]["models"] / "candidates" / f"{kind}__{safe}.joblib"


def baseline_dir(cfg) -> Path:
    return cfg["dirs"]["models"] / "baselines"


def _incidents(table, flags, cfg):
    return find_incidents(table, np.asarray(flags, bool), cfg["stride_s"])


def r1_flags(table, rules):
    return r1(table, rules["r1_cycle_seconds"], rules["r1_min_cycle_size"]).to_numpy()


def all_incidents(features, thresholds, cfg) -> dict:
    """name -> incidents for every comparison detector whose artifacts exist."""
    rules = thresholds["rules"]
    fleet, picker = features["fleet"], features["picker"]
    base = json.loads((baseline_dir(cfg) / "baselines.json").read_text())
    out = {}

    r1_inc = _incidents(fleet, r1_flags(fleet, rules), cfg)
    out["R1 (retuned)"] = r1_inc

    v2 = base["v2"]
    b = joblib.load(baseline_dir(cfg) / "v2_picker.joblib")
    p = score(b, picker) > v2["picker_threshold"]
    out["v2 (R1 + picker IF, retrained)"] = pd.concat(
        [r1_inc, _incidents(picker, p, cfg)], ignore_index=True)

    parts = []
    for kind, table in (("fleet", fleet), ("picker", picker)):
        r = base["b002_recipe"][kind]
        bundle = joblib.load(candidate_path(cfg, kind, r["features"]))
        parts.append(_incidents(table, apply(table, score(bundle, table), r["threshold"],
                                             r["post"]), cfg))
    out["all-IF earlier recipe (retrained)"] = pd.concat(parts, ignore_index=True)
    return out
