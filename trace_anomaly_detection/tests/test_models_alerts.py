import copy

import numpy as np
import pandas as pd
import pytest

from trace_ad import io
from trace_ad.alerts import implicated_robots, validate
from trace_ad.features import FEATURES
from trace_ad.models import fit, score, top_features


@pytest.fixture
def train():
    rng = np.random.default_rng(0)
    t = pd.DataFrame(rng.normal(size=(400, len(FEATURES["fleet"]))), columns=FEATURES["fleet"])
    t[["cycle_seconds", "max_cycle_size"]] = 0.0
    t.loc[0, "p95_segment_dwell_s"] = np.nan
    return t.assign(split="train")


def test_fit_rejects_other_splits(train, cfg):
    train.loc[5, "split"] = "validation"
    with pytest.raises(ValueError):
        fit("fleet", train, cfg)


def test_scores_repeat_and_drop_features_constant_in_train(train, cfg):
    a, b = fit("fleet", train, cfg), fit("fleet", train, cfg)
    assert (score(a, train) == score(b, train)).all()
    assert (score(a, train.assign(cycle_seconds=60.0)) == score(a, train)).all()
    outlier = train.head(1).assign(max_wait_s=50.0, mean_wait_s=50.0)
    assert score(a, outlier)[0] > np.median(score(a, train))


def test_features_that_vary_in_train_are_used(train, cfg):
    t = train.assign(cycle_seconds=np.random.default_rng(2).integers(0, 25, len(train)))
    b = fit("fleet", t, cfg)
    assert "cycle_seconds" in b["inputs"] and "max_cycle_size" not in b["inputs"]
    assert score(b, t.head(1).assign(cycle_seconds=200.0))[0] > score(b, t.head(1))[0]


def test_explanations_fall_back_when_iqr_is_zero(train, cfg):
    top = top_features(fit("fleet", train, cfg), train.head(3).assign(cycle_seconds=60.0))
    assert top[0] == {"name": "cycle_seconds", "value": 60.0, "robust_z": 60.0}
    assert len(top) == 3


def test_implicated_robots_prefers_cycle_members():
    s = pd.DataFrame({"time_s": [1., 1., 2.], "robot_id": ["agv_0", "agv_1", "agv_2"],
                      "blocked_by": ["agv_1", "agv_0", "agv_3"], "in_cycle": [True, True, False]})
    assert implicated_robots(s, 0, 5) == ["agv_0", "agv_1"]
    assert implicated_robots(s.assign(in_cycle=False), 2, 5) == ["agv_2", "agv_3"]
    assert implicated_robots(s, 3, 5) == []


ALERT = {"alert_id": "ep_0042_a003", "episode_id": "ep_0042", "start_s": 1605.0,
         "end_s": 1785.0, "window_ids": ["ep_0042_w0107"], "entity_type": "fleet",
         "entity_ids": ["fleet"], "implicated_robots": ["agv_0"], "max_score": 0.71,
         "threshold": 0.58, "rule_hits": ["R1_cycle"],
         "top_features": [{"name": "cycle_seconds", "value": 60.0, "robust_z": 60.0}],
         "evidence_window": {"start_s": 1485.0, "end_s": 1800.0}}


def test_alert_schema_rejects_extra_fields():
    validate(ALERT)
    for path in ((), ("evidence_window",)):
        bad = copy.deepcopy(ALERT)
        target = bad
        for key in path:
            target = target[key]
        target["severity"] = 1.0
        with pytest.raises(ValueError):
            validate(bad)


def test_alert_code_never_opens_truth(cfg, opened_files):
    from trace_ad.alerts import build_alerts
    from trace_ad.detect import run
    from trace_ad.features import build_episode
    root = cfg["DATA_ROOT"]
    ep = io.load_splits(root)["train"][0]
    tables = build_episode(io.load_observations(root, ep), ep, "train",
                           io.load_meta(root, ep).duration_s)
    bundles = {k: fit(k, t, cfg) for k, t in tables.items()}
    thresholds = {"rules": {"r1_cycle_seconds": 5, "r1_min_cycle_size": 3,
                            "r2_max_success_rate": 0.5, "r2_min_attempts": 2},
                  "if": {k: {"threshold": float(np.quantile(score(bundles[k], t), 0.98))}
                         for k, t in tables.items()}}
    thresholds["rules"]["r1_min_cycle_size"] = 0  # rules fire everywhere: they must not
    thresholds["rules"]["r1_cycle_seconds"] = 0   # raise alerts (all-IF)
    det = run(tables, thresholds, bundles, cfg["alert_sources"])
    alerts = build_alerts(det, bundles, thresholds, cfg)
    assert {a["entity_type"] for a in alerts} == {"fleet", "picker"}
    assert all(a["rule_hits"] == [] for a in alerts)
    for kind in ("fleet", "picker"):
        assert (det[kind]["flags"]["final"] == det[kind]["flags"]["if"]).all()
    assert not (det["fleet"]["flags"]["final"] == det["fleet"]["flags"]["rules"]).all()
    assert "final" not in det["agv"]["flags"]
    data_files = [p for p in opened_files if str(p).startswith(str(root))]
    assert data_files and not any("/truth/" in p or "/config." in p for p in data_files)


def test_float_noise_iqr_counts_as_zero(train, cfg):
    train["mean_wait_s"] = 3.3 + np.random.default_rng(1).normal(size=len(train)) * 1e-12
    assert fit("fleet", train, cfg)["scale"]["mean_wait_s"] == 1.0
