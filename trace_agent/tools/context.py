from __future__ import annotations

from dataclasses import dataclass, field

from ..library import Library
from ..schema import Incident
from ..store import Store


@dataclass
class ToolContext:
    store: Store
    incident: Incident
    library: Library
    seen_event_ids: set[str] = field(default_factory=set)  # IDs the model may cite this run
