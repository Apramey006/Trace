"""Benchmark integrity and the five new scenarios, seed 0 pinned."""

from __future__ import annotations

from trace_agent.library import Library
from trace_agent.sim import (
    SCENARIOS,
    benchmark,
    congestion_scenario,
    firmware_mismatch_scenario,
    gripper_wear_scenario,
    problem_sku_scenario,
    upstream_starvation_scenario,
)
from trace_agent.tools import ToolContext, run_tool

LIB = Library.load()


def _ctx(sc):
    return ToolContext(store=sc.store, incident=sc.incident, library=LIB, history=sc.history)


def test_benchmark_split_and_integrity():
    train, holdout = benchmark()
    assert len(train) == 30 and len(holdout) == 10
    ids = [sc.incident.incident_id for sc in train + holdout]
    assert len(set(ids)) == 40
    for sc in train + holdout:
        assert sc.truth.cause_id in LIB.modes
        # diagnosability: a scenario never drops a source its true cause requires
        present = sc.store.sources_present(sc.incident.window_start, sc.incident.window_end)
        assert set(LIB.get(sc.truth.cause_id).required_sources) <= present, sc.incident.incident_id


def test_benchmark_has_variation():
    train, holdout = benchmark()
    both = train + holdout
    fleet_sizes = {len([e for e in sc.store.get_entities() if e.kind == "agv"]) for sc in both}
    assert len(fleet_sizes) > 1  # fleet size varies across seeds
    expected = {"picker", "agv_fleet", "palletizer", "wms", "network"}
    dropped = [sc for sc in both
               if not expected <= sc.store.sources_present(sc.incident.window_start, sc.incident.window_end)]
    assert dropped  # some seeds are missing a non-essential source


def test_problem_sku_scenario():
    sc = problem_sku_scenario()
    res = run_tool("run_library_test", _ctx(sc), {"mode_id": "problem_sku", "signal_id": "sku_concentration"})
    assert res.data["result"] == "pass" and len(res.event_ids) == 9
    # not a retry loop: the grasp is recomputed each attempt
    res = run_tool("run_library_test", _ctx(sc), {"mode_id": "grasp_retry_loop", "signal_id": "same_pose_repeat"})
    assert res.data["result"] == "fail"


def test_gripper_wear_scenario():
    sc = gripper_wear_scenario()
    res = run_tool("run_library_test", _ctx(sc), {"mode_id": "gripper_wear", "signal_id": "vacuum_drift"})
    assert res.data["result"] == "pass"
    met = run_tool("get_metric", _ctx(sc), {"metric": "vacuum_kpa"})
    assert met.data["slope_per_min"] < -0.5
    # and the healthy retry-loop scenario does not trip the wear test (see test_tools)
    res = run_tool("run_library_test", _ctx(sc), {"mode_id": "problem_sku", "signal_id": "sku_concentration"})
    assert res.data["result"] == "fail"  # failures spread across SKUs


def test_upstream_starvation_scenario():
    sc = upstream_starvation_scenario()
    base = run_tool("compare_to_baseline", _ctx(sc), {"metric": "queue_depth"})
    assert base.data["z_score"] > 3
    graph = run_tool("get_wait_graph", _ctx(sc), {"at": "2026-11-10T10:04:00"})
    assert graph.data["cycles"] == []
    starved = sc.store.query_events(event_types=["idle_starved"])[0]
    ready = sc.store.query_events(event_types=["load_ready"])[0]
    order = run_tool("check_order", _ctx(sc), {"event_a": starved.event_id, "event_b": ready.event_id})
    assert order.data["a_before_b"]  # starvation began long before the load was ready


def test_firmware_mismatch_scenario():
    sc = firmware_mismatch_scenario()
    changes = run_tool("what_changed_before", _ctx(sc), {"lookback_hours": 24})
    assert changes.data["count"] == 1 and changes.data["changes"][0]["change_type"] == "firmware_update"
    fw_id = changes.event_ids[0]
    first_error = sc.store.query_events(event_types=["agv_state"])
    first_error = [e for e in first_error if e.payload.get("state") == "error"][0]
    order = run_tool("check_order", _ctx(sc), {"event_a": fw_id, "event_b": first_error.event_id})
    assert order.data["a_before_b"]


def test_congestion_scenario():
    sc = congestion_scenario()
    graph = run_tool("get_wait_graph", _ctx(sc), {"at": "2026-11-10T10:03:35"})
    assert graph.data["cycles"] == [] and graph.data["longest_chain"] == 3
    stops = run_tool("get_events", _ctx(sc), {"event_types": ["safety_stop"]})
    assert stops.data["count"] == 1 and stops.data["events"][0]["payload"]["reason"] == "obstacle_in_path"


def test_verifier_accepts_pre_window_maintenance_evidence():
    from trace_agent.schema import Evidence, Findings, HypothesisFinding
    from trace_agent.verifier import verify

    sc = firmware_mismatch_scenario()
    ctx = _ctx(sc)
    changes = run_tool("what_changed_before", ctx, {"lookback_hours": 24})
    fw_id = changes.event_ids[0]
    findings = Findings(
        incident_id=sc.incident.incident_id,
        hypotheses=[HypothesisFinding(
            id="firmware_mismatch", status="supported",
            evidence=[Evidence(signal_id="recent_firmware_change", event_ids=[fw_id],
                               claim="AGV-02 firmware updated 6h before the incident", direction="supports")],
        )],
    )
    verified, log = verify(findings, ctx)
    assert verified.hypotheses[0].status.value == "supported" and not log
