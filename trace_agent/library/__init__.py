"""Failure-mode library: YAML entries define signals, tests, weights and playbooks."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

WEIGHTS = {"strong": 3.0, "moderate": 2.0, "weak": 1.0}
ENTRIES_DIR = Path(__file__).parent / "entries"


class Signal(BaseModel):
    id: str
    desc: str
    test: str | None = None
    weight: Literal["strong", "moderate", "weak"] = "moderate"


class FailureMode(BaseModel):
    id: str
    name: str
    description: str = ""
    applies_to: list[str] = Field(default_factory=list)
    symptoms: list[str] = Field(default_factory=list)
    support: list[Signal] = Field(default_factory=list)
    refute: list[Signal] = Field(default_factory=list)
    leading_indicators: list[str] = Field(default_factory=list)
    playbooks: list[str] = Field(default_factory=list)
    required_sources: list[str] = Field(default_factory=list)

    def signal(self, signal_id: str) -> Signal | None:
        for s in self.support + self.refute:
            if s.id == signal_id:
                return s
        return None

    def is_refute_signal(self, signal_id: str) -> bool:
        return any(s.id == signal_id for s in self.refute)


class Library:
    def __init__(self, modes: list[FailureMode]) -> None:
        self.modes = {m.id: m for m in modes}

    @classmethod
    def load(cls, directory: Path = ENTRIES_DIR) -> "Library":
        modes = [FailureMode.model_validate(yaml.safe_load(p.read_text())) for p in sorted(directory.glob("*.yaml"))]
        return cls(modes)

    def get(self, mode_id: str) -> FailureMode | None:
        return self.modes.get(mode_id)

    def candidates(self, symptom: str, limit: int = 6) -> list[FailureMode]:
        return [m for m in self.modes.values() if symptom in m.symptoms][:limit]

    def playbook_ids(self) -> set[str]:
        return {p for m in self.modes.values() for p in m.playbooks}

    @staticmethod
    def weight(signal: Signal) -> float:
        return WEIGHTS[signal.weight]
