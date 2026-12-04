"""The episode adapter against the committed data_generation examples: load, tools, end-to-end."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

import pytest

from trace_agent.episode import episode_base_ts, incident_from_alert, incidents_from_truth, load_episode
from trace_agent.library import Library
from trace_agent.llm import LLMResponse, ScriptedLLM, ToolCall
from trace_agent.pipeline import run_incident
from trace_agent.tools import ToolContext, run_tool

EXAMPLES = Path(__file__).resolve().parents[2] / "data_generation" / "examples"  # repo root / data_generation
LIB = Library.load()

pytestmark = pytest.mark.skipif(not EXAMPLES.exists(), reason="data_generation examples not present")


def _ctx(episode: str, which: int = 0):
    store = load_episode(EXAMPLES / episode)
    incident, truth = incidents_from_truth(EXAMPLES / episode)[which]
    return ToolContext(store=store, incident=incident, library=LIB), incident, truth


def test_load_episode_maps_all_streams():
    store = load_episode(EXAMPLES / "deadlock")
    kinds = {e.kind for e in store.get_entities()}
    assert kinds == {"agv", "picker"}
    types = {e.event_type for e in store._events}
    assert {"agv_state", "agv_telemetry", "pick_attempt", "gripper_sample",
            "network_sample", "vision_observation"} <= types
    assert len({e.event_id for e in store._events}) == len(store._events)  # ids unique
    # change-only state events are a small fraction of the raw 1 Hz samples
    states = [e for e in store._events if e.event_type == "agv_state"]
    telemetry = [e for e in store._events if e.event_type == "agv_telemetry"]
    assert states and len(states) < len(telemetry)


def test_incidents_from_truth():
    pairs = incidents_from_truth(EXAMPLES / "combined")
    assert [(t.cause_id, i.symptom) for i, t in pairs] == [
        ("fleet_deadlock", "agv_stopped"), ("vacuum_leak", "pick_failures")]
    assert incidents_from_truth(EXAMPLES / "normal") == []


def test_wait_graph_finds_the_real_deadlock_cycle():
    ctx, incident, truth = _ctx("deadlock")
    fault = json.loads((EXAMPLES / "deadlock" / "truth" / "faults.json").read_text())[0]
    base = episode_base_ts(EXAMPLES / "deadlock")
    mid = base + timedelta(seconds=(fault["actual_start_s"] + fault["actual_end_s"]) / 2)
    res = run_tool("get_wait_graph", ctx, {"at": mid.isoformat()})
    assert res.ok and any(set(c) == set(fault["targets"]) for c in res.data["cycles"])


def test_wait_graph_scan_finds_cycle_that_resolves_inside_window():
    ctx, incident, truth = _ctx("deadlock")
    fault = json.loads((EXAMPLES / "deadlock" / "truth" / "faults.json").read_text())[0]
    # The window-scan default must find the cycle with no timestamp argument at all,
    # the call an investigator that does not know when the cycle formed would make.
    res = run_tool("get_wait_graph", ctx, {})
    assert res.ok
    match = [c for c in res.data["cycles"] if set(c["agvs"]) == set(fault["targets"])]
    assert match, res.data
    assert match[0]["first_seen"] <= match[0]["last_seen"]
    assert set(match[0]["event_ids"]) <= set(res.event_ids)
    # A snapshot at the window end misses it: the fleet recovered before then.
    snap = run_tool("get_wait_graph", ctx, {"at": incident.window_end.isoformat()})
    assert snap.ok and snap.data["cycles"] == []


def test_vacuum_leak_canned_tests_on_real_episodes():
    ctx, _, truth = _ctx("vacuum_leak")
    assert truth.cause_id == "vacuum_leak"
    res = run_tool("run_library_test", ctx,
                   {"mode_id": "vacuum_leak", "signal_id": "pressure_stays_above_seal_threshold"})
    assert res.data["result"] == "pass" and res.event_ids
    vision = run_tool("run_library_test", ctx,
                      {"mode_id": "vacuum_leak", "signal_id": "seal_failures_normal_vision"})
    assert vision.data["result"] == "pass"
    # pose hashes do not exist in this data, so the retry-loop test abstains instead of lying
    pose = run_tool("run_library_test", ctx, {"mode_id": "grasp_retry_loop", "signal_id": "same_pose_repeat"})
    assert pose.data["result"] == "untestable"


def test_pressure_metric_reads_episode_gripper_stream():
    ctx, _, _ = _ctx("vacuum_leak")
    res = run_tool("get_metric", ctx, {"metric": "pressure_kpa_abs"})
    assert res.ok and res.data["n"] > 10 and res.data["min"] > 0


def test_end_to_end_on_real_deadlock_episode(tmp_path):
    store = load_episode(EXAMPLES / "deadlock")
    incident, truth = incidents_from_truth(EXAMPLES / "deadlock")[0]

    def step1(messages):
        fault = json.loads((EXAMPLES / "deadlock" / "truth" / "faults.json").read_text())[0]
        base = episode_base_ts(EXAMPLES / "deadlock")
        mid = base + timedelta(seconds=(fault["actual_start_s"] + fault["actual_end_s"]) / 2)
        return LLMResponse(tool_calls=[ToolCall("c1", "get_wait_graph", {"at": mid.isoformat()})])

    def step2(messages):
        data = json.loads([m for m in messages if m["role"] == "tool"][-1]["content"])["data"]
        cycle_ids = [e["event_id"] for e in data["edges"]]
        findings = {
            "hypotheses": [
                {"id": "fleet_deadlock", "status": "supported",
                 "evidence": [{"signal_id": "wait_cycle", "event_ids": cycle_ids,
                               "claim": "AGVs wait on each other in a cycle", "direction": "supports"}]},
            ],
            "operator_summary": "Circular wait between three AGVs stalled their tasks.",
        }
        return LLMResponse(tool_calls=[ToolCall("c2", "submit_findings", findings)])

    report, traj = run_incident(incident, store, ScriptedLLM([step1, step2]), save_dir=str(tmp_path))
    assert report.ranking[0].id == truth.cause_id == "fleet_deadlock"
    assert report.ranking[0].score == 3.0 and not report.verifier_log  # real RobotState ids verify cleanly


ALERTS = Path(__file__).resolve().parents[2] / "trace_anomaly_detection" / "alerts" / "validation.jsonl"


@pytest.mark.skipif(not ALERTS.exists(), reason="anomaly-detection alerts not present")
def test_incident_from_real_detector_alert():
    base = episode_base_ts(EXAMPLES / "deadlock")
    alerts = [json.loads(line) for line in ALERTS.read_text().splitlines() if line.strip()]
    picker = next(a for a in alerts if a["entity_type"] == "picker")
    inc = incident_from_alert(picker, base, episode_id=picker["episode_id"])
    assert inc.symptom == "pick_failures"
    assert inc.primary_entity == picker["implicated_robots"][0]
    assert inc.window_start == base + timedelta(seconds=picker["evidence_window"]["start_s"])
    assert inc.window_end == base + timedelta(seconds=picker["evidence_window"]["end_s"])
    assert inc.detector_hits[0] == "isolation_forest_picker"  # rule_hits is always [] in all-IF
    assert any(h.startswith("min_p") or "pressure" in h or "seal" in h for h in inc.detector_hits)

    fleet = next(a for a in alerts if a["entity_type"] == "fleet")
    finc = incident_from_alert(fleet, base, episode_id=fleet["episode_id"])
    assert finc.symptom == "agv_stopped"
    assert finc.primary_entity.startswith("agv_")  # first implicated robot, not the fleet pseudo-entity


def test_incident_from_alert_mapping():
    base = episode_base_ts(EXAMPLES / "deadlock")
    inc = incident_from_alert(
        {"alert_id": "al-1", "entity_type": "picker", "entity_id": "picker_0",
         "window_start_s": 300, "window_end_s": 360, "rule_hits": ["seal_failure_rate"]},
        base, episode_id="ep")
    assert inc.symptom == "pick_failures" and inc.primary_entity == "picker_0"
    assert inc.window_start == base + timedelta(seconds=180)  # 120 s of history before the window
    assert inc.detector_hits == ["seal_failure_rate"]


def test_verifier_reruns_canned_tests_and_strips_wrong_claims():
    from trace_agent.schema import Evidence, Findings, HypothesisFinding
    from trace_agent.verifier import verify

    ctx, incident, _ = _ctx("deadlock")
    res = run_tool("get_wait_graph", ctx, {})
    assert res.data["cycles"], "the deadlock episode must contain a persistent cycle"
    eid = res.event_ids[0]
    ctx.seen_event_ids.add(eid)
    # The cycle genuinely persists, so a refuting wait_cycle claim contradicts the
    # data and must be stripped; so must a supporting claim on a signal whose
    # canned test cannot pass here (no failed picks means the vacuum pressure
    # signature is untestable, and an untestable claim is not verified evidence).
    findings = Findings(
        incident_id=incident.incident_id,
        hypotheses=[
            HypothesisFinding(
                id="fleet_deadlock", status="supported", explanation="x",
                evidence=[Evidence(signal_id="wait_cycle", direction="refutes",
                                   claim="no cycle formed", event_ids=[eid])],
            ),
            HypothesisFinding(
                id="vacuum_leak", status="supported", explanation="x",
                evidence=[Evidence(signal_id="pressure_stays_above_seal_threshold",
                                   direction="supports", claim="pressure never sealed",
                                   event_ids=[eid])],
            ),
        ],
    )
    verified, log = verify(findings, ctx)
    assert all(h.evidence == [] for h in verified.hypotheses)
    assert any("canned test does not fail" in line for line in log)
    assert any("canned test does not pass" in line for line in log)
