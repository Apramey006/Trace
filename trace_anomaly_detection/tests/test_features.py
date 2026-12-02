import ast
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import trace_ad
from trace_ad import io
from trace_ad.features import BUILDERS, FEATURES, NULLABLE, build_episode
from trace_ad.features.common import cycle_members, max_edge_persistence
from trace_ad.features.fleet import segment_dwells
from trace_ad.windows import KEYS, n_windows, slices

SRC = Path(trace_ad.__file__).parent
BANNED = {"robot_id", "task_id", "route_id", "resource_id", "segment_id", "node",
          "attempt_id", "object_id", "sequence", "timestamp", "schema_version", "position_m"}


@pytest.mark.parametrize("duration,n", [(3600, 237), (1800, 117), (60, 1), (59, 0)])
def test_window_count(duration, n):
    assert n_windows(duration) == n


def test_windows_are_half_open():
    assert slices([0, 14.9, 15, 59.9, 60, 74.9, 75], [0.0, 15.0]) == [(0, 4), (2, 6)]


def test_cycle_detection():
    abc = frozenset({("a", "b"), ("b", "c"), ("c", "a"), ("d", "a")})
    assert cycle_members(abc) == (frozenset("abc"), 3)
    assert cycle_members(frozenset({("a", "b"), ("b", "c")})) == (frozenset(), 0)


def test_edge_persistence_resets_on_gap_and_change():
    df = pd.DataFrame({"time_s": [0, 1, 2, 3, 4, 5, 6.], "robot_id": ["r"] * 7,
                       "blocked_by": ["x", "x", None, "x", "y", "y", "y"]})
    assert max_edge_persistence(df) == 3


def test_dwell_is_timed_at_release():
    df = pd.DataFrame({"time_s": [1., 2., 70.], "robot_id": ["r"] * 3,
                       "event": ["granted", "released", "released"],
                       "resource_id": ["s", "s", "s"]})
    assert segment_dwells(df).values.tolist() == [[2.0, 1.0]]


def test_one_episode(cfg, opened_files):
    root = cfg["DATA_ROOT"]
    splits = io.load_splits(root)
    ep = splits["train"][0]
    meta = io.load_meta(root, ep)
    tables = build_episode(io.load_observations(root, ep), ep, "train", meta.duration_s)
    n = n_windows(meta.duration_s)
    for kind, rows in (("fleet", n), ("agv", 5 * n), ("picker", n)):
        t = tables[kind]
        assert len(t) == rows
        assert list(t.columns) == KEYS + FEATURES[kind]
        assert not t.duplicated(["window_id", "entity_id"]).any()
        never_null = [f for f in FEATURES[kind] if f not in NULLABLE[kind]]
        assert not t[never_null].isna().any().any()
        assert np.isfinite(t[never_null].to_numpy()).all()
    data_files = [p for p in opened_files if str(p).startswith(str(root))]
    assert all("/obs/" in p or p.endswith(("manifest.json",)) for p in data_files)
    assert not any("/truth/" in p or "/config." in p for p in data_files)


def test_no_identifier_features():
    for names in FEATURES.values():
        assert not BANNED & set(names)


def test_feature_code_has_no_file_access():
    """Features may import only numeric/graph libraries and sibling pure modules."""
    allowed = {"functools", "networkx", "numpy", "pandas", "windows", "common", "", "agv",
               "fleet", "picker"}
    for path in [*sorted((SRC / "features").glob("*.py")), SRC / "windows.py"]:
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Import):
                assert {a.name.split(".")[0] for a in node.names} <= allowed | {"math"}, path
            elif isinstance(node, ast.ImportFrom):
                assert (node.module or "") in allowed, (path, node.module)
            elif isinstance(node, ast.Call):
                name = getattr(node.func, "id", getattr(node.func, "attr", ""))
                assert name != "open" and not name.startswith("read_"), path


def test_only_labels_module_mentions_truth_files():
    for path in sorted(SRC.rglob("*.py")):
        if path.name == "labels.py":
            continue
        strings = [n.value for n in ast.walk(ast.parse(path.read_text()))
                   if isinstance(n, ast.Constant) and isinstance(n.value, str)]
        for banned in ("truth", "faults.json", "confounders.json", "wait_cycles.json",
                       "generation_plan.json", "validation_report.json", "realism_report.json"):
            assert not any(banned in s for s in strings), (path, banned)
