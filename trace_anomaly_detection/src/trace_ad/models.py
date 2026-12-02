"""Isolation Forests per entity type, fit on fault-free train rows only.

A bundle holds one or more IFs ("sets"), each on its own feature list. With one
set the score is that IF's anomaly score; with several it is the max of each
IF's score normalised by its train p50 -> p99 range.
"""
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import RobustScaler

from .feature_sets import resolve
from .features import FEATURES

# Spreads at or below this are floating-point noise, so they count as zero.
MIN_SCALE = 1e-6


def fit(kind, train, cfg, feature_set=None, keep_constants=False) -> dict:
    """`feature_set`: a name in feature_sets.SETS (default: "all").
    Features constant in train are dropped (IF cannot split on them) unless
    `keep_constants`, which reproduces the v2 models exactly."""
    if set(train["split"]) != {"train"}:
        raise ValueError("models are fit on the train split only")
    name = feature_set or "all"
    sets = []
    for inputs in resolve(kind, name):
        if not keep_constants:
            inputs = [f for f in inputs if train[f].nunique() > 1]
        pipeline = make_pipeline(SimpleImputer(strategy="median"), RobustScaler(),
                                 IsolationForest(**cfg["isolation_forest"]))
        x = train[inputs].to_numpy(dtype=float)
        pipeline.fit(x)
        s = -pipeline.score_samples(x)
        p50, p99 = np.percentile(s, [50, 99])
        sets.append({"inputs": inputs, "pipeline": pipeline, "center": float(p50),
                     "scale": float(max(p99 - p50, 1e-9))})

    # Reference stats for explanations cover every feature of the entity type.
    x = train[FEATURES[kind]]
    median, std = x.median(), x.std(ddof=0)
    iqr = x.quantile(0.75) - x.quantile(0.25)
    scale = iqr.where(iqr > MIN_SCALE, std.where(std > MIN_SCALE, 1.0))
    return {"kind": kind, "feature_set": name, "sets": sets,
            "inputs": list(dict.fromkeys(f for s in sets for f in s["inputs"])),
            "median": median.to_dict(), "scale": scale.to_dict(),
            "constant_in_train": [f for f in FEATURES[kind] if x[f].nunique() <= 1]}


def score(bundle, table) -> np.ndarray:
    """Anomaly score: higher is more anomalous."""
    if "sets" not in bundle:  # v1/v2 bundles: a single pipeline
        return -bundle["pipeline"].score_samples(table[bundle["inputs"]].to_numpy(dtype=float))
    out = []
    for s in bundle["sets"]:
        raw = -s["pipeline"].score_samples(table[s["inputs"]].to_numpy(dtype=float))
        out.append(raw if len(bundle["sets"]) == 1 else (raw - s["center"]) / s["scale"])
    return np.max(out, axis=0)


def robust_z(bundle, table):
    """(x - train median) / train IQR; std, then 1.0, where the IQR is zero."""
    names = list(bundle["median"])
    return (table[names] - bundle["median"]) / bundle["scale"]


def top_features(bundle, rows, k=3) -> list:
    """Largest |robust z| over an incident's windows, one entry per feature."""
    z = robust_z(bundle, rows)
    peak = z.abs().max().fillna(0.0).sort_values(ascending=False, kind="stable").head(k)
    out = []
    for name in peak.index[peak > 0]:
        at = z[name].abs().idxmax()
        out.append({"name": name, "value": round(float(rows.loc[at, name]), 4),
                    "robust_z": round(float(z.loc[at, name]), 2)})
    return out
