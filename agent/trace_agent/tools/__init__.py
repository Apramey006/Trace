"""Tool registry: maps tool names to functions and the JSON schemas the model sees.

Implemented: get_events, check_order, get_wait_graph, get_pick_attempts, get_metric,
compare_to_baseline, what_changed_before, find_similar_incidents, run_library_test.
TODO (see docs/agent-spec.md): ask_camera. ask_user is wired in the loop, not here.
"""

from __future__ import annotations

from typing import Any, Callable

from ..schema import ToolResult
from .analysis import (
    METRICS,
    compare_to_baseline,
    find_similar_incidents,
    get_metric,
    run_library_test,
    what_changed_before,
)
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
            "description": (
                "AGV wait graph. Default: scans the whole time range and reports every wait cycle "
                "(deadlock) that formed at any point, with first/last seen times, plus the longest "
                "wait chain. A cycle can form and resolve inside the window, so prefer the scan over "
                "snapshots. Pass 'at' for a single-instant snapshot instead."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "start": {"type": "string", "description": "ISO timestamp; defaults to incident window start"},
                    "end": {"type": "string", "description": "ISO timestamp; defaults to incident window end"},
                    "at": {"type": "string", "description": "ISO timestamp for a snapshot of who waits on whom at that instant"},
                    "lookback_s": {"type": "number", "default": 300, "description": "snapshot mode: how far back to look for the latest state per AGV"},
                },
            },
        },
    ),
    "get_metric": (
        get_metric,
        {
            "name": "get_metric",
            "description": f"min, max, mean, slope per minute and largest change point of a metric series. Metrics: {sorted(METRICS)}.",
            "parameters": {
                "type": "object",
                "properties": {
                    "metric": {"type": "string", "enum": sorted(METRICS)},
                    "entity": {"type": "string"},
                    "start": {"type": "string", "description": "ISO timestamp; defaults to incident window start"},
                    "end": {"type": "string", "description": "ISO timestamp; defaults to incident window end"},
                },
                "required": ["metric"],
            },
        },
    ),
    "compare_to_baseline": (
        compare_to_baseline,
        {
            "name": "compare_to_baseline",
            "description": "Incident-window mean of a metric vs the same clock window on prior days: z-score and percentile. Answers 'is this unusual'.",
            "parameters": {
                "type": "object",
                "properties": {
                    "metric": {"type": "string", "enum": sorted(METRICS)},
                    "entity": {"type": "string"},
                },
                "required": ["metric"],
            },
        },
    ),
    "what_changed_before": (
        what_changed_before,
        {
            "name": "what_changed_before",
            "description": "Firmware, config, map, maintenance and hardware changes in the hours before the incident window.",
            "parameters": {
                "type": "object",
                "properties": {
                    "lookback_hours": {"type": "number", "default": 24},
                    "entity": {"type": "string"},
                },
            },
        },
    ),
    "find_similar_incidents": (
        find_similar_incidents,
        {
            "name": "find_similar_incidents",
            "description": "Past incidents at this site with engineer-confirmed causes, same zone first. With no filters, matches this incident's zone or symptom.",
            "parameters": {
                "type": "object",
                "properties": {
                    "zone": {"type": "string"},
                    "symptom": {"type": "string"},
                    "limit": {"type": "integer", "default": 3},
                },
            },
        },
    ),
    "run_library_test": (
        run_library_test,
        {
            "name": "run_library_test",
            "description": "Run the canned diagnostic for a library signal. Returns pass, fail or untestable with evidence event IDs.",
            "parameters": {
                "type": "object",
                "properties": {
                    "mode_id": {"type": "string", "description": "failure-mode id from the candidate list"},
                    "signal_id": {"type": "string", "description": "signal id from that mode's entry"},
                },
                "required": ["mode_id", "signal_id"],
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
