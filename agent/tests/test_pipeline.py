"""Offline tests: simulator, tools, verifier, scorer and a scripted end-to-end run."""

from __future__ import annotations

import json

from trace_agent.library import Library
from trace_agent.llm import LLMResponse, ScriptedLLM, ToolCall
from trace_agent.pipeline import run_incident
from trace_agent.sim import dead_zone_scenario, deadlock_scenario, grasp_retry_loop_scenario
from trace_agent.tools import ToolContext, run_tool


def _ctx(sc):
    return ToolContext(store=sc.store, incident=sc.incident, library=Library.load())


def _last_tool_data(messages):
    return json.loads([m for m in messages if m["role"] == "tool"][-1]["content"])


ALL_MODES = {
    "fleet_deadlock", "network_dead_zone", "grasp_retry_loop", "problem_sku",
    "gripper_wear", "upstream_starvation", "firmware_mismatch", "congestion_blocked_aisle",
    "vacuum_leak",  # data_generation's second MVP fault
}


def test_library_loads_all_eight_modes():
    lib = Library.load()
    assert set(lib.modes) == ALL_MODES
    assert "station_starved" in lib.get("fleet_deadlock").symptoms
    # every symptom maps to 3-6 candidates, the briefing's budget
    for symptom in {s for m in lib.modes.values() for s in m.symptoms}:
        assert 3 <= len(lib.candidates(symptom)) <= 6, symptom
    # playbook ids are unique signals of their mode; no empty support lists
    for m in lib.modes.values():
        assert m.support and m.playbooks and m.required_sources


def test_wait_graph_finds_cycle_in_deadlock_only():
    dl = _ctx(deadlock_scenario())
    res = run_tool("get_wait_graph", dl, {"at": "2026-11-10T10:02:45"})
    assert res.ok and len(res.data["cycles"]) == 1 and set(res.data["cycles"][0]) == {"AGV-03", "AGV-04", "AGV-05"}

    dz = _ctx(dead_zone_scenario())
    res = run_tool("get_wait_graph", dz, {"at": "2026-11-10T10:02:45"})
    assert res.data["cycles"] == []


def test_check_order():
    sc = dead_zone_scenario()
    ctx = _ctx(sc)
    disc = sc.store.query_events(event_types=["disconnected"])[0]
    stop = sc.store.query_events(event_types=["agv_state"])[0]
    res = run_tool("check_order", ctx, {"event_a": disc.event_id, "event_b": stop.event_id})
    assert res.data["a_before_b"] and res.data["gap_s"] == 10.0


def test_get_pick_attempts_finds_retry_loop():
    sc = grasp_retry_loop_scenario()
    res = run_tool("get_pick_attempts", _ctx(sc), {"entity": "PICK-01"})
    assert res.ok and res.data["count"] == 13 and res.data["failed"] == 8
    assert res.data["max_same_pose_fail_streak"] == 8
    assert res.data["by_sku"]["SKU-4471"] == {"attempts": 8, "failed": 8}
    assert res.data["by_sku"]["SKU-BOX-S"]["failed"] == 0
    assert len(res.event_ids) == 13

    sku_only = run_tool("get_pick_attempts", _ctx(sc), {"sku": "SKU-4471"})
    assert sku_only.data["count"] == 8 and sku_only.data["distinct_pose_hashes"] == 1


def test_retry_loop_scenario_shape():
    sc = grasp_retry_loop_scenario()
    assert sc.truth.cause_id == "grasp_retry_loop"
    assert sc.incident.symptom == "pick_failures"
    assert Library.load().get("grasp_retry_loop") is not None


def _deadlock_script():
    def step1(messages):
        return LLMResponse(tool_calls=[ToolCall("c1", "get_wait_graph", {"at": "2026-11-10T10:02:45"})])

    def step2(messages):
        data = _last_tool_data(messages)["data"]
        cycle_ids = [e["event_id"] for e in data["edges"]]
        findings = {
            "hypotheses": [
                {
                    "id": "fleet_deadlock",
                    "status": "supported",
                    "evidence": [
                        {"signal_id": "wait_cycle", "event_ids": cycle_ids, "claim": "AGV-03, 04, 05 wait on each other at N7", "direction": "supports"},
                        {"signal_id": "wait_cycle", "event_ids": ["EVT-9999"], "claim": "fabricated", "direction": "supports"},
                    ],
                    "explanation": "Three AGVs formed a wait cycle at N7, so the load for PAL-02 never arrived.",
                },
                {"id": "network_dead_zone", "status": "untested", "evidence": []},
            ],
            "recommended_actions": [
                {"playbook_id": "one_way_lane", "params": {"node": "N7"}, "why": "Opposing flows meet at N7"},
                {"playbook_id": "call_xyz_contractors", "params": {}},
            ],
            "operator_summary": "A three-AGV deadlock at N7 starved PAL-02.",
        }
        return LLMResponse(tool_calls=[ToolCall("c2", "submit_findings", findings)])

    return ScriptedLLM([step1, step2])


def test_end_to_end_deadlock(tmp_path):
    sc = deadlock_scenario()
    report, traj = run_incident(sc.incident, sc.store, _deadlock_script(), save_dir=str(tmp_path))

    assert report.ranking[0].id == "fleet_deadlock"
    assert report.ranking[0].score == 3.0  # one strong signal survives verification
    assert report.ranking[0].label == "Moderate"  # Strong needs corroboration (>= 4)
    assert any("EVT-9999" in line for line in report.verifier_log)  # fabricated ID stripped
    assert [a.playbook_id for a in report.findings.recommended_actions] == ["one_way_lane"]  # invented playbook stripped
    assert any(r["kind"] == "tool_result" for r in traj.records)
    assert list(tmp_path.glob("*.jsonl"))


def test_score_caps_hypotheses_without_strong_support():
    from trace_agent.library import Library
    from trace_agent.schema import Evidence, Findings, HypothesisFinding
    from trace_agent.scorer import score

    lib = Library.load()
    # grasp_retry_loop / single_task_concentration is a moderate signal: two of its
    # kind must still land below Moderate when no strong signature signal passed.
    findings = Findings(
        incident_id="i1",
        hypotheses=[HypothesisFinding(
            id="grasp_retry_loop", status="supported", explanation="x",
            evidence=[
                Evidence(signal_id="single_task_concentration", direction="supports",
                         claim="one task", event_ids=["E:1"]),
                Evidence(signal_id="routed_to_manual", direction="supports",
                         claim="routed", event_ids=["E:2"]),
            ],
        )],
    )
    ranked, _ = score(findings, lib)
    assert ranked[0].score < 2 and ranked[0].label == "Weak"


def test_report_falls_back_to_library_playbooks_when_model_omits_actions():
    from trace_agent.library import Library
    from trace_agent.pipeline import _ensure_actions
    from trace_agent.schema import Findings, HypothesisFinding, RankedCause
    from trace_agent.tools import ToolContext

    lib = Library.load()
    ctx = ToolContext(store=None, incident=None, library=lib)
    findings = Findings(incident_id="i1", hypotheses=[
        HypothesisFinding(id="vacuum_leak", status="supported", explanation="x")])

    strong = [RankedCause(id="vacuum_leak", score=5.0, label="Strong")]
    out = _ensure_actions(findings, strong, ctx)
    assert [a.playbook_id for a in out.recommended_actions] == lib.get("vacuum_leak").playbooks[:2]

    # A Weak top cause gets no invented recommendation, and a model that did
    # submit actions keeps its own.
    weak = [RankedCause(id="vacuum_leak", score=1.0, label="Weak")]
    assert _ensure_actions(findings, weak, ctx).recommended_actions == []
    assert _ensure_actions(out, strong, ctx) is out
