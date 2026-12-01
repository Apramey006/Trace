from __future__ import annotations

from dataclasses import dataclass, field

from ..library import Library
from ..schema import Incident, LabeledIncident
from ..store import Store


@dataclass
class ToolContext:
    store: Store
    incident: Incident
    library: Library
    seen_event_ids: set[str] = field(default_factory=set)  # IDs the model may cite this run
    history: list[LabeledIncident] = field(default_factory=list)  # past incidents with confirmed causes
