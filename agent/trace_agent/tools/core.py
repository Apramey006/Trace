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


def get_pick_attempts(
    ctx: ToolContext,
    entity: str | None = None,
    start: str | None = None,
    end: str | None = None,
    sku: str | None = None,
) -> ToolResult:
    events = ctx.store.query_events(
        start=_ts(start, ctx.incident.window_start),
        end=_ts(end, ctx.incident.window_end),
        entities=[entity] if entity else None,
        event_types=["pick_attempt"],
        limit=MAX_EVENTS,
    )
    if sku:
        events = [e for e in events if e.payload.get("sku") == sku]

    attempts = []
    by_sku: dict[str, dict[str, int]] = {}
    streak = best_streak = 0
    prev_pose: str | None = None
    for e in events:  # store returns time order
        p = e.payload
        failed = p.get("outcome") != "success"
        attempts.append({
            "event_id": e.event_id,
            "ts": e.ts.isoformat(),
            "task_id": p.get("task_id"),
            "sku": p.get("sku"),
            "pose_hash": p.get("pose_hash"),
            "retry_index": p.get("retry_index"),
            "vacuum_kpa": p.get("vacuum_kpa"),
            "seal_time_ms": p.get("seal_time_ms"),
            "outcome": p.get("outcome"),
        })
        s = by_sku.setdefault(p.get("sku") or "unknown", {"attempts": 0, "failed": 0})
        s["attempts"] += 1
        if failed:
            s["failed"] += 1
            # a same-pose streak needs a real pose hash; sources without one never match
            same_pose = p.get("pose_hash") is not None and p.get("pose_hash") == prev_pose
            streak = streak + 1 if same_pose else 1
            best_streak = max(best_streak, streak)
        else:
            streak = 0
        prev_pose = p.get("pose_hash")

    return ToolResult(
        tool="get_pick_attempts",
        data={
            "count": len(attempts),
            "failed": sum(1 for a in attempts if a["outcome"] != "success"),
            "distinct_pose_hashes": len({a["pose_hash"] for a in attempts}),
            "max_same_pose_fail_streak": best_streak,
            "by_sku": by_sku,
            "attempts": attempts,
        },
        event_ids=[a["event_id"] for a in attempts],
    )


def _wait_edges(latest: dict[str, Event]) -> dict[str, str]:
    return {
        agv: e.payload.get("waiting_on")
        for agv, e in latest.items()
        if e.payload.get("state") == "waiting" and e.payload.get("waiting_on")
    }


def _find_cycles(edges: dict[str, str]) -> list[list[str]]:
    cycles: list[list[str]] = []
    seen: set[frozenset[str]] = set()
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
    return cycles


def _chain_len(edges: dict[str, str], n: str) -> int:
    visited, k = set(), 0
    while n in edges and n not in visited:
        visited.add(n)
        n, k = edges[n], k + 1
    return k


def get_wait_graph(
    ctx: ToolContext,
    at: str | None = None,
    start: str | None = None,
    end: str | None = None,
    lookback_s: float = 300,
) -> ToolResult:
    if at:
        return _wait_graph_snapshot(ctx, at, lookback_s)

    # Scan mode (default): replay agv_state over the range so a cycle that forms
    # and resolves inside the window is still found.
    lo = _ts(start, ctx.incident.window_start)
    hi = _ts(end, ctx.incident.window_end)
    states = ctx.store.query_events(start=lo, end=hi, event_types=["agv_state"], limit=10_000)
    latest: dict[str, Event] = {}
    found: dict[frozenset[str], dict] = {}
    max_chain, max_chain_at = 0, None
    waiting_ids: list[str] = []
    for e in states:
        latest[e.entity_id] = e  # events are time-ordered
        edges = _wait_edges(latest)
        if e.entity_id in edges:
            waiting_ids.append(e.event_id)
        for cycle in _find_cycles(edges):
            key = frozenset(cycle)
            if key not in found:
                found[key] = {
                    "agvs": sorted(cycle),
                    "first_seen": e.ts.isoformat(),
                    "last_seen": e.ts.isoformat(),
                    "duration_s": 0.0,
                    "event_ids": [latest[a].event_id for a in cycle],
                    "_t0": e.ts,
                }
            else:
                found[key]["last_seen"] = e.ts.isoformat()
                found[key]["duration_s"] = round((e.ts - found[key]["_t0"]).total_seconds(), 1)
        longest = max((_chain_len(edges, a) for a in edges), default=0)
        if longest > max_chain:
            max_chain, max_chain_at = longest, e.ts.isoformat()

    cycles = sorted(found.values(), key=lambda c: c["first_seen"])
    for c in cycles:
        c.pop("_t0", None)
    cycle_ids = [eid for c in cycles for eid in c["event_ids"]]
    return ToolResult(
        tool="get_wait_graph",
        data={
            "start": lo.isoformat(),
            "end": hi.isoformat(),
            "events_scanned": len(states),
            "cycles": cycles,
            "longest_chain": {"length": max_chain, "at": max_chain_at},
        },
        event_ids=cycle_ids if cycle_ids else waiting_ids[-20:],
    )


def _wait_graph_snapshot(ctx: ToolContext, at: str, lookback_s: float) -> ToolResult:
    t = datetime.fromisoformat(at)
    states = ctx.store.query_events(start=t - timedelta(seconds=lookback_s), end=t, event_types=["agv_state"], limit=MAX_EVENTS)
    latest: dict[str, Event] = {}
    for e in states:
        latest[e.entity_id] = e  # events are time-ordered
    edges = _wait_edges(latest)
    used = [latest[a].event_id for a in edges]
    return ToolResult(
        tool="get_wait_graph",
        data={
            "at": t.isoformat(),
            "edges": [{"agv": a, "waiting_on": b, "event_id": latest[a].event_id} for a, b in edges.items()],
            "cycles": _find_cycles(edges),
            "longest_chain": max((_chain_len(edges, a) for a in edges), default=0),
        },
        event_ids=used,
    )
