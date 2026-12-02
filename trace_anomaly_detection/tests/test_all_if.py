"""All-IF detector: no look-ahead in features or post-processing, thresholds
that respect their budget, and the per-batch test-split guard."""
import numpy as np
import pandas as pd
import pytest

from trace_ad import io
from trace_ad.evaluate import batch_line, scored_test_report
from trace_ad.features import build_episode
from trace_ad.postprocess import Grouped, apply
from trace_ad.thresholds import budget_thresholds, classify_runs


def table(n_eps=3, n=40, entities=("fleet",)):
    rows = [(f"ep_{e:04d}", ent, i * 15.0) for e in range(n_eps) for ent in entities
            for i in range(n)]
    return pd.DataFrame(rows, columns=["episode_id", "entity_id", "window_start"])


POSTS = [{"smooth": 1, "k": 1, "n": 1, "hold": 0}, {"smooth": 3, "k": 2, "n": 3, "hold": 4},
         {"smooth": 2, "k": 3, "n": 4, "hold": 0}]


@pytest.mark.parametrize("post", POSTS)
def test_postprocessing_never_looks_ahead(post):
    t = table(entities=("agv_0", "agv_1"))
    rng = np.random.default_rng(0)
    s = rng.random(len(t))
    base = apply(t, s, 0.7, post)
    g = Grouped(t)
    for cut in (5, 17, 33):
        later = s.copy()
        # Change every window after `cut` in every episode/entity.
        later[t["window_start"].to_numpy() > cut * 15.0] = rng.random(
            (t["window_start"] > cut * 15.0).sum())
        changed = apply(t, later, 0.7, post)
        upto = t["window_start"].to_numpy() <= cut * 15.0
        assert (base[upto] == changed[upto]).all(), cut
    assert len(g.ep) == len(t)


def test_postprocessing_semantics():
    t = table(n_eps=1, n=8)
    s = np.array([0, 1, 0, 1, 1, 0, 0, 0], float)
    assert apply(t, s, 0.5).tolist() == [0, 1, 0, 1, 1, 0, 0, 0]
    assert apply(t, s, 0.5, {"k": 2, "n": 2}).tolist() == [0, 0, 0, 0, 1, 0, 0, 0]
    assert apply(t, s, 0.5, {"k": 2, "n": 2, "hold": 2}).tolist() == [0, 0, 0, 0, 1, 1, 1, 0]


def test_postprocessing_restarts_per_entity():
    t = table(n_eps=1, n=3, entities=("agv_0", "agv_1"))
    s = np.where(t["entity_id"] == "agv_0", 1.0, 0.0)
    f = apply(t, s, 0.5, {"hold": 5})
    assert f[t["entity_id"] == "agv_1"].sum() == 0


def test_budget_threshold_respects_budget():
    t = table(n_eps=4, n=200)
    s = np.random.default_rng(3).random(len(t))
    g = Grouped(t)
    nan = np.full(len(t), np.nan)
    hours = 4 * 200 * 15 / 3600
    post = {"smooth": 1, "k": 1, "n": 1, "hold": 0}
    for budget, thr in budget_thresholds(g, g.sorted(s), nan, nan, hours, post,
                                         [0.5, 2.0, 5.0]).items():
        _, det, act = classify_runs(g, g.sorted(s) > thr, nan, nan)
        assert (~det & ~act).sum() / hours <= budget


def test_features_never_look_ahead(cfg):
    """Cutting every stream at T leaves windows ending by T unchanged, including
    the history features (cycle_age_s, last-N grasps, last 5 minutes)."""
    root = cfg["DATA_ROOT"]
    ep = io.load_splits(root)["train"][0]
    obs = io.load_observations(root, ep)
    dur = io.load_meta(root, ep).duration_s
    full = build_episode(obs, ep, "train", dur)
    cut_t = 900.0
    cut = build_episode({k: v[v["time_s"] < cut_t].reset_index(drop=True)
                         for k, v in obs.items()}, ep, "train", dur)
    for kind in full:
        done = full[kind]["window_end"] <= cut_t
        pd.testing.assert_frame_equal(full[kind][done].reset_index(drop=True),
                                      cut[kind][done].reset_index(drop=True))


def test_test_guard_is_per_batch(tmp_path):
    this = {"master_seed": 4, "simulator_code_sha256": "aaa"}
    other = {"master_seed": 2, "simulator_code_sha256": "bbb"}
    old = tmp_path / "old.md"       # written before batch lines: simulator hash only
    old.write_text("# Evaluation: test\n- Simulator `code_sha256`: bbb\n")
    assert scored_test_report([old], this) is None
    assert scored_test_report([old], other) == old
    new = tmp_path / "new.md"
    new.write_text(f"# Evaluation: test\n{batch_line(this)}\n")
    assert scored_test_report([new], this) == new
    assert scored_test_report([new], {**this, "master_seed": 5}) is None
    assert scored_test_report([tmp_path / "missing.md"], this) is None
