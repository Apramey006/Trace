"""Tool registry: maps tool names to functions and the JSON schemas the model sees.

Implemented: get_events, check_order, get_wait_graph, get_pick_attempts.
TODO (see docs/agent-spec.md): get_metric, compare_to_baseline, what_changed_before,
find_similar_incidents, run_library_test, ask_camera.
"""

from __future__ import annotations

from typing import Any, Callable

from ..schema import ToolResult
from .context import ToolContext
from .core import check_order, get_events, get_pick_attempts, get_wait_graph

ToolFn = Callable[..., ToolResult]

TOOLS: dict[str, tuple[ToolFn, dict[str, Any]]] = {
    "get_events": (
        get_events,
        {
            "name": "get_events",
            "description": "Events in a time range, filtered by entity, zone, type or source. Returns fields and event IDs, capped at 200.",
            "parameters": {
                "type": "object",
                "properties": {
                    "start": {"type": "string", "description": "ISO timestamp; defaults to incident window start"},
                    "end": {"type": "string", "description": "ISO timestamp; defaults to incident window end"},
                    "entities": {"type": "array", "items": {"type": "string"}},
                    "zone": {"type": "string"},
                    "event_types": {"type": "array", "items": {"type": "string"}},
                    "sources": {"type": "array", "items": {"type": "string"}},
                },
            },
        },
    ),
    "check_order": (
        check_order,
        {
            "name": "check_order",
            "description": "Whether event A happened before event B, and the gap in seconds.",
            "parameters": {
                "type": "object",
                "properties": {
                    "event_a": {"type": "string"},
                    "event_b": {"type": "string"},
                    "max_gap_s": {"type": "number"},
                },
                "required": ["event_a", "event_b"],
            },
        },
    ),
    "get_pick_attempts": (
        get_pick_attempts,
        {
            "name": "get_pick_attempts",
            "description": "Pick attempts with pose hash, retry index, vacuum, seal time, outcome and SKU, plus per-SKU failure counts and the longest same-pose failure streak.",
            "parameters": {
                "type": "object",
                "properties": {
                    "entity": {"type": "string", "description": "picker entity id"},
                    "start": {"type": "string", "description": "ISO timestamp; defaults to incident window start"},
                    "end": {"type": "string", "description": "ISO timestamp; defaults to incident window end"},
                    "sku": {"type": "string", "description": "filter to one SKU"},
                },
            },
        },
    ),
    "get_wait_graph": (
        get_wait_graph,
        {
            "name": "get_wait_graph",
            "description": "Which AGVs are waiting on which at a time, any cycles (deadlock), and the longest wait chain.",
            "parameters": {
                "type": "object",
                "properties": {
                    "at": {"type": "string", "description": "ISO timestamp"},
                    "lookback_s": {"type": "number", "default": 60},
                },
                "required": ["at"],
            },
        },
    ),
}


def run_tool(name: str, ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    if name not in TOOLS:
        return ToolResult(tool=name, ok=False, error=f"unknown tool {name}")
    fn, _ = TOOLS[name]
    try:
        result = fn(ctx, **args)
    except TypeError as exc:  # bad arguments from the model
        return ToolResult(tool=name, ok=False, error=f"bad arguments: {exc}")
    ctx.seen_event_ids.update(result.event_ids)
    return result


def tool_schemas() -> list[dict[str, Any]]:
    return [schema for _, schema in TOOLS.values()]


__all__ = ["TOOLS", "ToolContext", "run_tool", "tool_schemas"]
