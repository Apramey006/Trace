import pytest

from trace_ad.labels import (label_window, matching_entities, phase, relevant_confounders)

DEADLOCK = {"type": "deadlock", "t0": 100.0, "actual_end_s": 220.0,
            "targets": ["agv_1", "agv_0", "agv_4"], "wait_for_cycle": ["agv_0", "agv_1", "agv_4"]}
LEAK = {"type": "vacuum_leak", "t0": 100.0, "actual_end_s": 220.0, "targets": ["picker_0"]}


@pytest.mark.parametrize("start,frac,anomaly,mask", [
    (40, 0.0, 0, False),        # touches t0 only: half-open, no overlap
    (41, 1 / 60, 0, True),
    (69.9, 29.9 / 60, 0, True),
    (70, 0.5, 1, False),        # exactly 50% is positive
    (120, 1.0, 1, False),
    (190, 0.5, 1, False),
    (191, 29 / 60, 0, True),
    (220, 0.0, 0, False),       # starts at the fault end
])
def test_half_overlap_rule_and_mask(start, frac, anomaly, mask):
    got = label_window(start, start + 60, DEADLOCK, True)
    assert got[0] == pytest.approx(frac)
    assert got[1:] == (anomaly, mask)


def test_non_matching_rows_are_unmasked_negatives():
    assert label_window(120, 180, DEADLOCK, False)[1:] == (0, False)
    assert label_window(50, 110, DEADLOCK, False)[1:] == (0, False)
    assert label_window(0, 60, None, False) == (0.0, 0, False)


def test_deadlock_entities_come_from_targets():
    fault = {**DEADLOCK, "wait_for_cycle": ["agv_0", "agv_1"]}  # batch_004: can differ
    assert matching_entities(fault) == {"fleet", "agv_0", "agv_1", "agv_4"}


def test_matching_entities():
    assert matching_entities(DEADLOCK) == {"fleet", "agv_0", "agv_1", "agv_4"}
    assert matching_entities(LEAK) == {"fleet", "picker_0"}
    assert matching_entities(None) == set()


@pytest.mark.parametrize("fault_t,start,expected", [
    ((300, 400), 119, "none"), ((300, 400), 120, "pre"), ((300, 400), 240, "pre"),
    ((300, 400), 241, "active"), ((300, 400), 399, "active"),
    ((300, 400), 400, "recovery"), ((300, 400), 520, "recovery"),
    ((300, 400), 521, "none")])
def test_phase(fault_t, start, expected):
    assert phase(start, start + 60, *fault_t) == expected


def test_confounders_follow_target():
    c = [{"target": "agv_0"}, {"target": "picker_0"}]
    assert relevant_confounders(c, "fleet") == c
    assert relevant_confounders(c, "agv_0") == c[:1]
    assert relevant_confounders(c, "agv_1") == []
