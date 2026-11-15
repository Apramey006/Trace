"""Core tools. Each returns a ToolResult with structured fields and event IDs only."""

from __future__ import annotations

from datetime import datetime, timedelta

from ..schema import Event, ToolResult
from .context import ToolContext

MAX_EVENTS = 200


def _ts(value: str | None, default: datetime) -> datetime:
    return datetime.fromisoformat(value) if value else default


def _brief(e: Event) -> dict:
    return {
        "event_id": e.event_id,
        "ts": e.ts.isoformat(),
        "source": e.source,
        "entity_id": e.entity_id,
        "zone": e.zone,
        "event_type": e.event_type,
        "payload": e.payload,
    }


def get_events(
    ctx: ToolContext,
    start: str | None = None,
    end: str | None = None,
    entities: list[str] | None = None,
    zone: str | None = None,
    event_types: list[str] | None = None,
    sources: list[str] | None = None,
) -> ToolResult:
    events = ctx.store.query_events(
        start=_ts(start, ctx.incident.window_start),
        end=_ts(end, ctx.incident.window_end),
        entities=entities,
        zone=zone,
        event_types=event_types,
        sources=sources,
        limit=MAX_EVENTS,
    )
    return ToolResult(
        tool="get_events",
        data={"count": len(events), "truncated": len(events) >= MAX_EVENTS, "events": [_brief(e) for e in events]},
        event_ids=[e.event_id for e in events],
    )


def check_order(ctx: ToolContext, event_a: str, event_b: str, max_gap_s: float | None = None) -> ToolResult:
    a, b = ctx.store.get_event(event_a), ctx.store.get_event(event_b)
    if not a or not b:
        missing = [i for i, e in ((event_a, a), (event_b, b)) if not e]
        return ToolResult(tool="check_order", ok=False, error=f"unknown event ids: {missing}")
    gap = (b.ts - a.ts).total_seconds()
    data = {"a_before_b": gap > 0, "gap_s": round(gap, 1)}
    if max_gap_s is not None:
        data["within_max_gap"] = 0 < gap <= max_gap_s
    return ToolResult(tool="check_order", data=data, event_ids=[event_a, event_b])


def get_wait_graph(ctx: ToolContext, at: str, lookback_s: float = 60) -> ToolResult:
    t = datetime.fromisoformat(at)
    states = ctx.store.query_events(start=t - timedelta(seconds=lookback_s), end=t, event_types=["agv_state"], limit=MAX_EVENTS)
    latest: dict[str, Event] = {}
    for e in states:
        latest[e.entity_id] = e  # events are time-ordered
    edges = {
        agv: e.payload.get("waiting_on")
        for agv, e in latest.items()
        if e.payload.get("state") == "waiting" and e.payload.get("waiting_on")
    }

    cycles: list[list[str]] = []
    seen: set[str] = set()
    for startnode in edges:
        path, node = [], startnode
        while node in edges and node not in path:
            path.append(node)
            node = edges[node]
        if node in path:
            cycle = path[path.index(node):]
            key = frozenset(cycle)
            if key not in seen:
                seen.add(key)
                cycles.append(cycle)

    def chain_len(n: str) -> int:
        visited, k = set(), 0
        while n in edges and n not in visited:
            visited.add(n)
            n, k = edges[n], k + 1
        return k

    used = [latest[a].event_id for a in edges]
    return ToolResult(
        tool="get_wait_graph",
        data={
            "at": t.isoformat(),
            "edges": [{"agv": a, "waiting_on": b, "event_id": latest[a].event_id} for a, b in edges.items()],
            "cycles": cycles,
            "longest_chain": max((chain_len(a) for a in edges), default=0),
        },
        event_ids=used,
    )
