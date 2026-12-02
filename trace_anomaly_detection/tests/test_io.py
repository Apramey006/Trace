import gzip
from pathlib import Path

import pytest

from trace_ad import io


def test_record_counts_match_manifest(cfg):
    root = cfg["DATA_ROOT"]
    splits = io.load_splits(root)
    for ep in splits["train"][:2] + splits["validation"][:1]:
        meta = io.load_meta(root, ep)
        assert set(meta.records) == set(io.STREAMS)
        for stream, n in meta.records.items():
            assert len(io.load_stream(root, ep, stream)) == n, (ep, stream)


def test_splits(cfg):
    s = io.load_splits(cfg["DATA_ROOT"])
    # batch_004
    assert [len(s[k]) for k in ("train", "validation", "test")] == [120, 90, 90]
    assert len({e for v in s.values() for e in v}) == 300


def test_io_never_opens_forbidden_files(cfg, opened_files):
    root = cfg["DATA_ROOT"]
    ep = io.load_splits(root)["train"][0]
    io.load_meta(root, ep)
    io.load_observations(root, ep)
    rel = {str(Path(p).relative_to(root)) for p in opened_files if str(p).startswith(str(root))}
    allowed = {"split_manifest.json", f"data/{ep}/manifest.json"}
    allowed |= {f"data/{ep}/obs/{s}.jsonl.gz" for s in io.STREAMS}
    assert rel == allowed


def test_meta_hides_outcome_fields(cfg):
    ep = io.load_splits(cfg["DATA_ROOT"])["train"][0]
    assert set(vars(io.load_meta(cfg["DATA_ROOT"], ep))) == {
        "episode_id", "duration_s", "records", "code_sha256"}


@pytest.mark.parametrize("ep,stream", [("ep_0000/../ep_0001", "RobotState"),
                                       ("ep_0000", "../truth/faults")])
def test_rejects_path_tricks(cfg, ep, stream):
    with pytest.raises(ValueError):
        io.load_stream(cfg["DATA_ROOT"], ep, stream)


def test_placeholder_position_not_loaded():
    assert all("position_m" not in cols for cols in io.STREAMS.values())


def test_empty_stream_is_valid(tmp_path):
    d = tmp_path / "data" / "ep_0000" / "obs"
    d.mkdir(parents=True)
    with gzip.open(d / "SafetyControllerEvent.jsonl.gz", "wt"):
        pass
    df = io.load_stream(tmp_path, "ep_0000", "SafetyControllerEvent")
    assert df.empty and list(df.columns) == io.STREAMS["SafetyControllerEvent"]


def test_data_root_env_override(monkeypatch, tmp_path):
    from trace_ad.settings import load_settings
    monkeypatch.setenv("TRACE_DATA_ROOT", str(tmp_path))
    assert load_settings()["DATA_ROOT"] == tmp_path.resolve()
