"""Store interface the agent depends on, plus an in-memory mock.

Infra will provide the real implementation. Keep the protocol small so swapping is easy.
"""

from __future__ import annotations

from datetime import datetime
from typing import Iterable, Protocol

from .schema import Entity, Event


class Store(Protocol):
    def query_events(
        self,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
        entities: Iterable[str] | None = None,
        zone: str | None = None,
        event_types: Iterable[str] | None = None,
        sources: Iterable[str] | None = None,
        limit: int = 200,
    ) -> list[Event]: ...

    def get_event(self, event_id: str) -> Event | None: ...

    def get_entities(self) -> list[Entity]: ...

    def sources_present(self, start: datetime, end: datetime) -> set[str]: ...


class InMemoryStore:
    def __init__(self, events: list[Event], entities: list[Entity] | None = None) -> None:
        self._events = sorted(events, key=lambda e: e.ts)
        self._by_id = {e.event_id: e for e in self._events}
        self._entities = entities or []

    def query_events(
        self,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
        entities: Iterable[str] | None = None,
        zone: str | None = None,
        event_types: Iterable[str] | None = None,
        sources: Iterable[str] | None = None,
        limit: int = 200,
    ) -> list[Event]:
        ents = set(entities) if entities else None
        types = set(event_types) if event_types else None
        srcs = set(sources) if sources else None
        out: list[Event] = []
        for e in self._events:
            if start and e.ts < start:
                continue
            if end and e.ts > end:
                continue
            if ents is not None and e.entity_id not in ents:
                continue
            if zone and e.zone != zone:
                continue
            if types is not None and e.event_type not in types:
                continue
            if srcs is not None and e.source not in srcs:
                continue
            out.append(e)
            if len(out) >= limit:
                break
        return out

    def get_event(self, event_id: str) -> Event | None:
        return self._by_id.get(event_id)

    def get_entities(self) -> list[Entity]:
        return list(self._entities)

    def sources_present(self, start: datetime, end: datetime) -> set[str]:
        return {e.source for e in self._events if start <= e.ts <= end}
