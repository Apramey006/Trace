"""Deterministic checks on every claim in the findings. Failures are stripped and logged."""

from __future__ import annotations

from datetime import timedelta

from .schema import Evidence, Findings, HypothesisFinding, HypothesisStatus
from .tools.analysis import CANNED_TESTS, EVIDENCE_SLACK
from .tools.context import ToolContext

# Injected faults run 100-220 s, so 3 minutes of slack covers precursors and
# aftermath without letting a neighboring, unrelated fault into the evidence.
# The same slack bounds the canned tests' re-check range (EVIDENCE_SLACK).
WINDOW_SLACK = EVIDENCE_SLACK
# Change events (firmware, config, maintenance) legitimately precede the window by hours or days.
PRE_WINDOW_SLACK = {"maintenance": timedelta(days=7)}


def verify(findings: Findings, ctx: ToolContext) -> tuple[Findings, list[str]]:
    log: list[str] = []
    lib, store, inc = ctx.library, ctx.store, ctx.incident
    hi = inc.window_end + WINDOW_SLACK

    def check_evidence(h: HypothesisFinding, ev: Evidence) -> bool:
        mode = lib.get(h.id)
        if mode is not None and mode.signal(ev.signal_id) is None:
            log.append(f"{h.id}: unknown signal_id {ev.signal_id}")
            return False
        for eid in ev.event_ids:
            e = store.get_event(eid)
            if e is None:
                log.append(f"{h.id}/{ev.signal_id}: event {eid} does not exist")
                return False
            if eid not in ctx.seen_event_ids:
                log.append(f"{h.id}/{ev.signal_id}: event {eid} was never returned to the agent")
                return False
            lo = inc.window_start - PRE_WINDOW_SLACK.get(e.source, WINDOW_SLACK)
            if not lo <= e.ts <= hi:
                log.append(f"{h.id}/{ev.signal_id}: event {eid} outside incident window")
                return False
        if ev.claimed_order:
            evs = [store.get_event(i) for i in ev.claimed_order]
            if any(x is None for x in evs) or any(evs[i].ts > evs[i + 1].ts for i in range(len(evs) - 1)):
                log.append(f"{h.id}/{ev.signal_id}: claimed order {ev.claimed_order} does not match timestamps")
                return False
        # Signals with a canned test are re-run: the claim must agree with the data,
        # not just cite real events. A supporting claim needs the test to pass and a
        # refuting claim needs it to fail; a claim the data cannot re-check is not
        # verified evidence and is stripped either way.
        canned = CANNED_TESTS.get((h.id, ev.signal_id))
        if canned is not None:
            result, detail, _ = canned(ctx)
            if ev.direction == "supports" and result != "pass":
                log.append(f"{h.id}/{ev.signal_id}: canned test does not pass ({result}: {detail})")
                return False
            if ev.direction == "refutes" and result != "fail":
                log.append(f"{h.id}/{ev.signal_id}: canned test does not fail ({result}: {detail})")
                return False
        return True

    kept: list[HypothesisFinding] = []
    for h in findings.hypotheses:
        if lib.get(h.id) is None and not (findings.novel and h.id.startswith("novel_")):
            log.append(f"dropped unknown hypothesis {h.id}")
            continue
        good = [ev for ev in h.evidence if check_evidence(h, ev)]
        status = h.status
        if status in (HypothesisStatus.supported, HypothesisStatus.refuted) and not good:
            log.append(f"{h.id}: no surviving evidence, status {status.value} -> untested")
            status = HypothesisStatus.untested
        kept.append(h.model_copy(update={"evidence": good, "status": status}))

    playbooks = lib.playbook_ids()
    actions = [a for a in findings.recommended_actions if a.playbook_id in playbooks]
    for a in findings.recommended_actions:
        if a.playbook_id not in playbooks:
            log.append(f"stripped unknown playbook {a.playbook_id}")

    return findings.model_copy(update={"hypotheses": kept, "recommended_actions": actions}), log
