"""ask_user pause/resume with checkpointed state, and the judge-triggered extra round."""

from __future__ import annotations

import json

from trace_agent.llm import LLMResponse, ScriptedLLM, ToolCall
from trace_agent.pipeline import PausedRun, resume_incident, run_incident
from trace_agent.sim import deadlock_scenario


def _last_tool_data(messages):
    return json.loads([m for m in messages if m["role"] == "tool"][-1]["content"])


def _ask(call_id="c1", question="Was aisle C physically blocked at the time?"):
    return lambda messages: LLMResponse(tool_calls=[ToolCall(call_id, "ask_user", {"question": question})])


def _wait_graph_step(messages):
    return LLMResponse(tool_calls=[ToolCall("g1", "get_wait_graph", {"at": "2026-11-10T10:02:45"})])


def _submit_deadlock_step(messages):
    data = _last_tool_data(messages)["data"]
    cycle_ids = [e["event_id"] for e in data["edges"]]
    findings = {
        "hypotheses": [
            {"id": "fleet_deadlock", "status": "supported",
             "evidence": [{"signal_id": "wait_cycle", "event_ids": cycle_ids,
                           "claim": "three AGVs wait on each other at N7", "direction": "supports"}],
             "explanation": "Wait cycle at N7 starved PAL-02."},
            {"id": "network_dead_zone", "status": "untested", "evidence": []},
        ],
        "operator_summary": "Deadlock at N7.",
    }
    return LLMResponse(tool_calls=[ToolCall("s1", "submit_findings", findings)])


def test_ask_user_pauses_checkpoints_and_resumes(tmp_path):
    sc = deadlock_scenario()
    paused = run_incident(sc.incident, sc.store, ScriptedLLM([_ask()]), save_dir=str(tmp_path))
    assert isinstance(paused, PausedRun)
    assert paused.question == "Was aisle C physically blocked at the time?"
    assert paused.checkpoint_path.exists()
    cp = json.loads(paused.checkpoint_path.read_text())
    assert cp["state"]["asked_user"] and cp["state"]["pending_call_id"] == "c1"
    assert cp["seen_event_ids"]  # briefing digest ids survive the pause

    resume_llm = ScriptedLLM([_wait_graph_step, _submit_deadlock_step])
    report, traj = resume_incident(paused.checkpoint_path, "No, the aisle was clear.", sc.store, resume_llm,
                                   save_dir=str(tmp_path))
    assert report.ranking[0].id == "fleet_deadlock"
    kinds = [r["kind"] for r in traj.records]
    assert "run_start" in kinds and "paused" in kinds and "ask_user_answered" in kinds  # one continuous trajectory
    assert traj.run_id == cp["run_id"]
    # the answer reached the loop as the ask_user tool result
    answered = [r for r in traj.records if r["kind"] == "ask_user_answered"]
    assert answered[0]["answer"] == "No, the aisle was clear."


def test_second_ask_user_is_rejected(tmp_path):
    sc = deadlock_scenario()
    paused = run_incident(sc.incident, sc.store, ScriptedLLM([_ask()]), save_dir=str(tmp_path))

    def ask_again(messages):
        return LLMResponse(tool_calls=[ToolCall("c2", "ask_user", {"question": "one more thing?"})])

    def submit_after_rejection(messages):
        last = _last_tool_data(messages)
        assert not last["ok"] and "one question per run" in last["error"]
        return LLMResponse(tool_calls=[ToolCall("s9", "submit_findings", {
            "hypotheses": [{"id": "fleet_deadlock", "status": "untested", "evidence": []}],
            "operator_summary": "n/a",
        })])

    report, _ = resume_incident(paused.checkpoint_path, "answer", sc.store,
                                ScriptedLLM([ask_again, submit_after_rejection]), save_dir=str(tmp_path))
    assert report.incident_id == sc.incident.incident_id


def _judge(missed, reason="network was never checked"):
    payload = {"verdicts": {"fleet_deadlock": "well_supported"}, "missed_alternative": missed, "reason": reason}
    return ScriptedLLM([lambda m: LLMResponse(content=json.dumps(payload))])


def test_judge_triggers_extra_round(tmp_path):
    sc = deadlock_scenario()

    def extra_check_network(messages):
        assert "Second round" in messages[1]["content"]  # fresh conversation carries the judge's flag
        return LLMResponse(tool_calls=[ToolCall("x1", "get_events", {"event_types": ["disconnected", "rssi_low"]})])

    def extra_submit(messages):
        data = _last_tool_data(messages)["data"]
        assert data["count"] == 0  # network was healthy
        findings = {
            "hypotheses": [
                {"id": "fleet_deadlock", "status": "supported",
                 "evidence": [{"signal_id": "wait_cycle", "event_ids": [],
                               "claim": "wait cycle at N7", "direction": "supports"}]},
                {"id": "network_dead_zone", "status": "refuted",
                 "evidence": [{"signal_id": "no_network_drop", "event_ids": [],
                               "claim": "no disconnects or weak-signal events in the window", "direction": "supports"}]},
            ],
            "operator_summary": "Deadlock at N7; network ruled out.",
        }
        return LLMResponse(tool_calls=[ToolCall("x2", "submit_findings", findings)])

    inv = ScriptedLLM([_wait_graph_step, _submit_deadlock_step, extra_check_network, extra_submit])
    report, traj = run_incident(sc.incident, sc.store, inv, judge=_judge("network_dead_zone"), save_dir=str(tmp_path))

    kinds = [r["kind"] for r in traj.records]
    assert "extra_round_start" in kinds and "extra_round_verified" in kinds
    statuses = {h.id: h.status.value for h in report.findings.hypotheses}
    assert statuses["network_dead_zone"] == "refuted"
    ranking = {r.id: r.score for r in report.ranking}
    assert report.ranking[0].id == "fleet_deadlock" and ranking["network_dead_zone"] < 0


def test_no_extra_round_for_unknown_or_tested_alternative(tmp_path):
    sc = deadlock_scenario()
    inv = ScriptedLLM([_wait_graph_step, _submit_deadlock_step])  # no extra steps scripted: an extra round would crash
    report, traj = run_incident(sc.incident, sc.store, inv, judge=_judge("gremlins"), save_dir=str(tmp_path))
    assert "extra_round_start" not in [r["kind"] for r in traj.records]
    assert report.ranking[0].id == "fleet_deadlock"
