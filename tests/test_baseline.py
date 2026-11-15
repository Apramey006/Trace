"""Offline test of the raw-logs baseline with a ScriptedLLM."""

from __future__ import annotations

from evals.baseline import dump_raw, run_baseline_incident
from evals.metrics import summarize
from trace_agent.library import Library
from trace_agent.llm import LLMResponse, ScriptedLLM
from trace_agent.sim import deadlock_scenario


def test_baseline_scores_a_scripted_ranking():
    sc = deadlock_scenario()
    lib = Library.load()

    llm = ScriptedLLM([lambda m: LLMResponse(content='{"ranking": ["fleet_deadlock", "network_dead_zone"]}')])
    report = run_baseline_incident(sc, llm, lib)
    assert report.ranking[0].id == "fleet_deadlock"
    assert summarize([(report, sc.truth)])["top1"] == 1.0

    # raw dump really is raw: every window event, including heartbeats
    raw = dump_raw(sc)
    assert "heartbeat" in raw and "agv_state" in raw


def test_baseline_handles_garbage_reply():
    sc = deadlock_scenario()
    llm = ScriptedLLM([lambda m: LLMResponse(content="I think it was ghosts.")])
    report = run_baseline_incident(sc, llm, Library.load())
    assert report.ranking == []
    assert summarize([(report, sc.truth)])["top1"] == 0.0


def test_baseline_filters_invented_cause_ids():
    sc = deadlock_scenario()
    llm = ScriptedLLM([lambda m: LLMResponse(content='{"ranking": ["gremlins", "fleet_deadlock"]}')])
    report = run_baseline_incident(sc, llm, Library.load())
    assert [r.id for r in report.ranking] == ["fleet_deadlock"]
