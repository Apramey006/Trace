"""Deterministic ranking. The model never assigns scores.

score = site prior + sum(signal weight * direction) + judge_weight * judge term
Labels until calibration data exists: Strong >= 4, Moderate >= 2, else Weak.
A hypothesis with no verified strong supporting signal is capped below Moderate:
strong signals are a mode's signature, and circumstantial evidence alone must not
clear the review bar (this is what lets the agent call a detector false alarm).
TODO: fit judge_weight and calibrate scores once there are 50+ labeled incidents.
"""

from __future__ import annotations

from .library import Library
from .schema import Findings, JudgeVerdict, RankedCause

JUDGE_TERMS = {"well_supported": 1.0, "weakly_supported": 0.0, "unsupported": -1.0}
CLOSE_CALL_MARGIN = 1.0
NO_STRONG_SUPPORT_CAP = 1.9  # just below the Moderate threshold


def _label(score: float) -> str:
    return "Strong" if score >= 4 else "Moderate" if score >= 2 else "Weak"


def score(
    findings: Findings,
    library: Library,
    *,
    priors: dict[str, float] | None = None,
    judge: JudgeVerdict | None = None,
    judge_weight: float = 0.5,
) -> tuple[list[RankedCause], bool]:
    priors = priors or {}
    ranked: list[RankedCause] = []
    for h in findings.hypotheses:
        mode = library.get(h.id)
        total = priors.get(h.id, 0.0)
        for ev in h.evidence:
            sig = mode.signal(ev.signal_id) if mode else None
            w = library.weight(sig) if sig else 1.0
            sign = 1.0 if ev.direction == "supports" else -1.0
            if mode and mode.is_refute_signal(ev.signal_id) and ev.direction == "supports":
                sign = -1.0  # a confirmed refute signal counts against the hypothesis
            total += sign * w
        if judge and h.id in judge.verdicts:
            total += judge_weight * JUDGE_TERMS[judge.verdicts[h.id]]
        has_strong_support = any(
            (sig := mode.signal(ev.signal_id)) is not None
            and library.weight(sig) >= 3
            and ev.direction == "supports"
            and not mode.is_refute_signal(ev.signal_id)
            for ev in h.evidence
        ) if mode else False
        if not has_strong_support:
            total = min(total, NO_STRONG_SUPPORT_CAP)
        ranked.append(RankedCause(id=h.id, score=round(total, 2), label=_label(total)))
    ranked.sort(key=lambda r: r.score, reverse=True)
    close = len(ranked) > 1 and ranked[0].score - ranked[1].score < CLOSE_CALL_MARGIN
    return ranked, close
