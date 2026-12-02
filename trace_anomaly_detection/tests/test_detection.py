import numpy as np
import pandas as pd
import pytest

from trace_ad.incidents import find_incidents
from trace_ad.metrics import (classify_incident, eval_rows, event_results, event_summary,
                              window_metrics)
from trace_ad.rules import r1, r2
from trace_ad.thresholds import best_f1_threshold, choose_r1, false_alarm_threshold


def windows(n, episode="ep_0001", entity="fleet"):
    start = np.arange(n) * 15.0
    return pd.DataFrame({"episode_id": episode, "entity_type": entity.split("_")[0],
                         "entity_id": entity, "window_start": start, "window_end": start + 60,
                         "window_id": [f"{episode}_w{i:04d}" for i in range(n)]})


def test_rules():
    fleet = pd.DataFrame({"cycle_seconds": [30, 29, 40], "max_cycle_size": [3, 3, 2]})
    assert r1(fleet, 30).tolist() == [True, False, False]
    picker = pd.DataFrame({"n_attempts": [2, 1, 0, 4], "success_rate": [.5, 0, np.nan, .75]})
    assert r2(picker, 0.5).tolist() == [True, False, False, False]


def test_incidents_merge_only_consecutive_windows_of_one_entity():
    t = pd.concat([windows(4, entity="agv_0"), windows(4, entity="agv_1")], ignore_index=True)
    inc = find_incidents(t, [1, 1, 0, 1, 1, 0, 0, 0])
    got = inc[["entity_id", "start_s", "first_end_s", "end_s"]].values.tolist()
    assert got == [["agv_0", 0, 60, 75], ["agv_0", 45, 105, 105], ["agv_1", 0, 60, 60]]
    assert find_incidents(t, np.zeros(8)).empty


@pytest.mark.parametrize("first_end,end,expected", [
    (1650, 1800, "detects"),             # start_s = 1590 is before t0: still a detection
    (1619.3, 1700, "already_active"),    # raised exactly at t0
    (1605, 1619.3, "unrelated"),         # over by t0
    (1619.4, 1619.4, "detects"),
    (1820.2, 1900, "detects"),
    (1820.3, 1900, "unrelated"),         # first window starts at the fault end
])
def test_detection_timing(first_end, end, expected):
    assert classify_incident(first_end, end, 1619.3, 1760.3) == expected


def test_event_results_need_matching_entity():
    events = pd.DataFrame([{"episode_id": "ep_0001", "kind": "deadlock", "t0": 50.0,
                            "end_s": 200.0, "severity": 1.0, "duration_s": 1800.0,
                            "entities": ["agv_0", "fleet"]}])
    flags = np.arange(8) == 2  # window [30, 90): 40 s of the fault
    wrong = find_incidents(windows(8, entity="agv_3"), flags)
    right = find_incidents(windows(8, entity="agv_0"), flags)
    assert not event_results(wrong, events)["detected"].any()
    res = event_results(right, events, "agv")
    assert res.loc[0, "latency_s"] == 40 and res.loc[0, "first_overlap"] == pytest.approx(40 / 60)
    assert event_results(right, events, "picker").empty
    assert event_summary(res, {"ep_0001": 70.0})["from 1st failed grasp median"] == 20


def test_eval_rows_drop_masked_and_other_fault():
    labels = pd.DataFrame({"mask": [False, True, False, False], "is_anomaly": [1, 0, 1, 0],
                           "fault_type": ["deadlock", "deadlock", "vacuum_leak", None]})
    assert eval_rows(labels).tolist() == [True, False, True, True]
    assert eval_rows(labels, "deadlock").tolist() == [True, False, False, True]


def test_window_metrics():
    m = window_metrics([1, 1, 0, 0], [1, 0, 1, 0], [.9, .4, .5, .1])
    assert (m["precision"], m["recall"], m["F1"]) == (0.5, 0.5, 0.5)
    assert m["ROC-AUC"] == 0.75


def test_fa_threshold_stops_at_first_breach():
    # Two separate peaks breach a 1/h budget; lower still, they merge back into one.
    t, s = windows(5), np.array([0.1, 0.9, 0.5, 0.8, 0.2])
    threshold, rate = false_alarm_threshold(t, s, hours=1.0, max_per_hour=1.0)
    assert threshold == 0.8 and rate == 1.0
    assert (s > threshold).sum() == 1


def test_f1_threshold_is_strict():
    y, s = np.array([0, 0, 1, 1]), np.array([.1, .2, .3, .4])
    assert ((s > best_f1_threshold(y, s)) == (y == 1)).all()


def test_choose_r1():
    sweep = pd.DataFrame({"threshold": [5, 10, 20, 30], "detected": [25, 25, 25, 25],
                          "latency median": [10., 10., 20., 30.],
                          "false alarms/h": [2., 0., 0., 0.]})
    assert choose_r1(sweep, 1.0) == (10, 3)  # no size column: v2's 3+ AGVs


def test_choose_r1_prefers_larger_min_size_on_ties():
    sweep = pd.DataFrame({"threshold": [10, 10, 30], "min size": [2, 3, 3],
                          "detected": [25, 25, 25], "latency median": [17., 17., 38.],
                          "false alarms/h": [0.9, 0.7, 0.]})
    assert choose_r1(sweep, 1.0) == (10, 3)
    assert choose_r1(sweep, 0.5) == (30, 3)


def test_event_summary_with_no_detections():
    events = pd.DataFrame([{"episode_id": "ep_0001", "kind": "vacuum_leak", "t0": 50.0,
                            "end_s": 200.0, "severity": 1.0, "duration_s": 1800.0,
                            "entities": ["fleet", "picker_0"]}])
    none = find_incidents(windows(3), np.zeros(3))
    s = event_summary(event_results(none, events), {"ep_0001": 70.0})
    assert s["detected"] == 0 and np.isnan(s["from 1st failed grasp median"])
