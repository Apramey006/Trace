"""The FastAPI backend against the committed data_generation examples."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from evals.export_frontend import SCRIPTS  # noqa: E402
from trace_agent.api import create_app  # noqa: E402

EXAMPLES = Path(__file__).resolve().parents[2] / "data_generation" / "examples"

pytestmark = pytest.mark.skipif(not EXAMPLES.exists(), reason="data_generation examples not present")


@pytest.fixture()
def client():
    return TestClient(create_app())


def test_health(client):
    assert client.get("/health").json() == {"ok": True}


def test_episodes_lists_examples(client):
    names = {e["name"] for e in client.get("/episodes").json()}
    assert {"deadlock", "vacuum_leak", "combined", "normal"} <= names


def test_investigate_deadlock_scripted(client):
    res = client.post("/investigate", json={"episode": "deadlock"})
    assert res.status_code == 200
    runs = res.json()["runs"]
    assert len(runs) == 1
    run = runs[0]
    assert run["truth_cause"] == "fleet_deadlock"
    assert run["report"]["ranking"][0]["id"] == "fleet_deadlock"
    assert run["report"]["verifier_log"] == []
    assert any(e["cited"] for e in run["timeline"])


def test_investigate_normal_is_empty(client):
    res = client.post("/investigate", json={"episode": "normal"})
    assert res.json()["runs"] == []


def test_unknown_episode_404(client):
    assert client.post("/investigate", json={"episode": "nope"}).status_code == 404


def test_upload_then_investigate(client, tmp_path, monkeypatch):
    import trace_agent.api as api_mod

    monkeypatch.setattr(api_mod, "UPLOAD_DIR", tmp_path)
    c = TestClient(api_mod.create_app())
    obs = EXAMPLES / "vacuum_leak" / "obs"
    files = [("files", (p.name, p.read_bytes())) for p in sorted(obs.iterdir())]
    truth = ("truth", ("faults.json", (EXAMPLES / "vacuum_leak" / "truth" / "faults.json").read_bytes()))
    up = c.post("/upload", files=files + [truth])
    assert up.status_code == 200
    episode = up.json()["episode"]
    assert up.json()["has_truth"]
    res = c.post("/investigate", json={"episode": episode})
    assert res.status_code == 200
    assert res.json()["runs"][0]["report"]["ranking"][0]["id"] == "vacuum_leak"


def test_investigate_files_single_request(client):
    obs = EXAMPLES / "deadlock" / "obs"
    files = [("files", (p.name, p.read_bytes())) for p in sorted(obs.iterdir())]
    truth = ("truth", ("faults.json", (EXAMPLES / "deadlock" / "truth" / "faults.json").read_bytes()))
    res = client.post("/investigate_files", files=files + [truth])
    assert res.status_code == 200
    assert res.json()["runs"][0]["report"]["ranking"][0]["id"] == "fleet_deadlock"


def test_investigate_files_without_truth_notes(client):
    obs = EXAMPLES / "deadlock" / "obs"
    files = [("files", (p.name, p.read_bytes())) for p in sorted(obs.iterdir())][:1]
    res = client.post("/investigate_files", files=files)
    assert res.status_code == 200 and res.json()["runs"] == []


def test_alert_requires_model_without_script(client):
    fault = json.loads((EXAMPLES / "vacuum_leak" / "truth" / "faults.json").read_text())[0]
    alert = {"alert_id": "al-1", "entity_type": "picker", "entity_id": "picker_0",
             "window_start_s": fault["actual_start_s"], "window_end_s": fault["actual_end_s"],
             "rule_hits": ["seal_failure_rate"]}
    res = client.post("/alert", json={"episode": "vacuum_leak", "alert": alert})
    assert res.status_code == 400  # scripted demo cannot investigate an arbitrary alert


def test_alert_with_injected_investigator():
    fault = json.loads((EXAMPLES / "vacuum_leak" / "truth" / "faults.json").read_text())[0]
    app = create_app(investigator_factory=lambda incident, model, cause: SCRIPTS["vacuum_leak"](incident))
    c = TestClient(app)
    alert = {"alert_id": "al-1", "entity_type": "picker", "entity_id": "picker_0",
             "window_start_s": fault["actual_start_s"], "window_end_s": fault["actual_end_s"],
             "rule_hits": ["seal_failure_rate"]}
    res = c.post("/alert", json={"episode": "vacuum_leak", "alert": alert})
    assert res.status_code == 200
    run = res.json()
    assert run["truth_cause"] is None
    assert run["report"]["ranking"][0]["id"] == "vacuum_leak"
    assert run["incident"]["detector_hits"] == ["seal_failure_rate"]


def test_model_allowlist_blocks_unlisted_model(client, monkeypatch):
    monkeypatch.setenv("TRACE_ALLOWED_MODELS", "openai/gpt-5-mini")
    res = client.post("/investigate", json={"episode": "deadlock", "model": "openai/gpt-5-pro"})
    assert res.status_code == 400
    assert "not allowed" in res.json()["detail"]
