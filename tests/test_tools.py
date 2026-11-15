"""Unit tests for the analysis tools against simulator scenarios."""

from __future__ import annotations

from trace_agent.library import Library
from trace_agent.sim import dead_zone_scenario, deadlock_scenario, grasp_retry_loop_scenario
from trace_agent.tools import ToolContext, run_tool


def _ctx(sc):
    return ToolContext(store=sc.store, incident=sc.incident, library=Library.load(), history=sc.history)


def test_get_metric_rssi_catches_the_drop():
    sc = dead_zone_scenario()
    res = run_tool("get_metric", _ctx(sc), {"metric": "rssi_dbm", "entity": "AGV-03"})
    assert res.ok and res.data["min"] == -82.0 and res.data["n"] > 5
    assert set(res.event_ids) <= set(sc.store._by_id)

    bad = run_tool("get_metric", _ctx(sc), {"metric": "nope"})
    assert not bad.ok and "unknown metric" in bad.error


def test_get_metric_vacuum_on_retry_loop_is_flat():
    res = run_tool("get_metric", _ctx(grasp_retry_loop_scenario()), {"metric": "vacuum_kpa"})
    assert res.ok and res.data["n"] == 13
    assert 79 <= res.data["mean"] <= 83
    assert res.data["change_point"] is None


def test_compare_to_baseline():
    sc = dead_zone_scenario()
    res = run_tool("compare_to_baseline", _ctx(sc), {"metric": "rssi_dbm", "entity": "AGV-03"})
    assert res.ok and res.data["n_baseline"] >= 3 and res.data["baseline_days"] == 3
    assert res.data["z_score"] < 0  # the -82 dBm reading drags the window mean down

    vac = run_tool("compare_to_baseline", _ctx(grasp_retry_loop_scenario()), {"metric": "vacuum_kpa"})
    assert vac.ok and abs(vac.data["z_score"]) < 2  # healthy vacuum, no wear signal


def test_what_changed_before_empty_when_no_changes():
    res = run_tool("what_changed_before", _ctx(deadlock_scenario()), {"lookback_hours": 48})
    assert res.ok and res.data["count"] == 0 and res.event_ids == []


def test_find_similar_incidents_uses_history():
    res = run_tool("find_similar_incidents", _ctx(dead_zone_scenario()), {})
    assert res.ok and res.data["count"] == 2
    assert {i["confirmed_cause"] for i in res.data["incidents"]} == {"network_dead_zone"}

    none = run_tool("find_similar_incidents", _ctx(deadlock_scenario()), {})
    assert none.data["count"] == 0


def test_run_library_test_same_pose_repeat():
    res = run_tool("run_library_test", _ctx(grasp_retry_loop_scenario()),
                   {"mode_id": "grasp_retry_loop", "signal_id": "same_pose_repeat"})
    assert res.ok and res.data["result"] == "pass" and len(res.event_ids) == 8

    # deadlock day has no pick attempts in the window
    res = run_tool("run_library_test", _ctx(deadlock_scenario()),
                   {"mode_id": "grasp_retry_loop", "signal_id": "same_pose_repeat"})
    assert res.data["result"] == "untestable"


def test_run_library_test_stale_reservation():
    res = run_tool("run_library_test", _ctx(deadlock_scenario()),
                   {"mode_id": "fleet_deadlock", "signal_id": "stale_reservation"})
    assert res.ok and res.data["result"] == "fail"  # network was healthy

    bad = run_tool("run_library_test", _ctx(deadlock_scenario()),
                   {"mode_id": "fleet_deadlock", "signal_id": "made_up"})
    assert not bad.ok
