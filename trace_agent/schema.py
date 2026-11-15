"""Data contracts shared by the simulator, tools, agent and evals.

Event, Entity and Incident mirror the schema and infra workstreams' contracts.
Confirm field changes with those owners before editing.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

# ---------------------------------------------------------------------------
# Inputs (owned by schema and infra workstreams)
# ---------------------------------------------------------------------------

Source = Literal["picker", "agv_fleet", "palletizer", "wms", "network", "camera", "maintenance"]


class Event(BaseModel):
    event_id: str
    ts: datetime  # clock-aligned
    source: Source
    entity_id: str
    zone: str | None = None
    event_type: str
    payload: dict[str, Any] = Field(default_factory=dict)
    raw_ref: str | None = None  # pointer back to the original log line


class Entity(BaseModel):
    entity_id: str
    kind: Literal["agv", "picker", "palletizer", "station", "access_point", "camera"]
    zone: str | None = None
    vendor: str | None = None
    model: str | None = None
    firmware: str | None = None


class Incident(BaseModel):
    incident_id: str
    symptom: str  # e.g. station_starved, agv_stopped, pick_failures
    primary_entity: str
    zone: str | None = None
    window_start: datetime
    window_end: datetime
    detector_hits: list[str] = Field(default_factory=list)


class LabeledIncident(BaseModel):
    """A past incident with an engineer-confirmed cause. Mirrors infra's labeled incident store."""

    incident_id: str
    symptom: str
    zone: str | None = None
    primary_entity: str | None = None
    confirmed_cause: str  # library failure-mode id
    action_taken: str | None = None  # playbook id
    recurred: bool = False


# ---------------------------------------------------------------------------
# Tool results
# ---------------------------------------------------------------------------


class ToolResult(BaseModel):
    tool: str
    ok: bool = True
    data: dict[str, Any] = Field(default_factory=dict)
    event_ids: list[str] = Field(default_factory=list)  # every ID the model may now cite
    error: str | None = None


# ---------------------------------------------------------------------------
# Agent output
# ---------------------------------------------------------------------------


class Evidence(BaseModel):
    signal_id: str  # must exist in the library entry for this hypothesis
    event_ids: list[str] = Field(default_factory=list)
    claim: str
    direction: Literal["supports", "refutes"]
    claimed_order: list[str] | None = None  # event IDs the agent claims are in chronological order


class HypothesisStatus(str, Enum):
    supported = "supported"
    refuted = "refuted"
    untested = "untested"
    inconclusive = "inconclusive"


class HypothesisFinding(BaseModel):
    id: str  # library failure-mode id, or novel_* when findings.novel is true
    status: HypothesisStatus
    evidence: list[Evidence] = Field(default_factory=list)
    explanation: str = ""
    missing_data: list[str] = Field(default_factory=list)


class RecommendedAction(BaseModel):
    playbook_id: str
    params: dict[str, Any] = Field(default_factory=dict)
    why: str = ""


class UnverifiedAction(BaseModel):
    action: str
    why: str = ""


class Findings(BaseModel):
    incident_id: str
    hypotheses: list[HypothesisFinding]
    novel: bool = False
    recommended_actions: list[RecommendedAction] = Field(default_factory=list)
    unverified_actions: list[UnverifiedAction] = Field(default_factory=list)
    operator_summary: str = ""
    clarifying_question: str | None = None
    data_gaps: list[str] = Field(default_factory=list)

    @field_validator("unverified_actions")
    @classmethod
    def _max_two(cls, v: list[UnverifiedAction]) -> list[UnverifiedAction]:
        return v[:2]


# ---------------------------------------------------------------------------
# Judge, scoring, report
# ---------------------------------------------------------------------------

Verdict = Literal["well_supported", "weakly_supported", "unsupported"]


class JudgeVerdict(BaseModel):
    verdicts: dict[str, Verdict] = Field(default_factory=dict)
    missed_alternative: str | None = None  # library id if testable
    reason: str = ""


class RankedCause(BaseModel):
    id: str
    score: float
    label: Literal["Strong", "Moderate", "Weak"]


class Report(BaseModel):
    incident_id: str
    ranking: list[RankedCause]
    findings: Findings
    judge: JudgeVerdict | None = None
    verifier_log: list[str] = Field(default_factory=list)
    close_call: bool = False


class GroundTruth(BaseModel):
    incident_id: str
    cause_id: str
