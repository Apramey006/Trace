"""Analysis tools: metrics, baselines, change history, similar incidents, canned library tests.

All return ToolResult with structured fields and event IDs only.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Callable

from ..schema import Event, ToolResult
from .context import ToolContext
from .core import MAX_EVENTS, _ts

# metric name -> (event types carrying it, payload key)
METRICS: dict[str, tuple[list[str], str]] = {
    "rssi_dbm": (["heartbeat", "rssi_low", "network_sample"], "rssi_dbm"),
    "vacuum_kpa": (["pick_attempt"], "vacuum_kpa"),
    "seal_time_ms": (["pick_attempt"], "seal_time_ms"),
    "queue_depth": (["queue_depth"], "depth"),
    # data_generation episode streams
    "pressure_kpa_abs": (["gripper_sample"], "pressure_kpa_abs"),  # absolute kPa; lower is stronger vacuum
    "latency_ms": (["network_sample"], "latency_ms"),
    "packet_loss": (["network_sample"], "packet_loss_fraction"),
    "vision_confidence": (["vision_observation", "pick_attempt"], "vision_confidence"),
    "agv_wait_s": (["agv_state", "agv_telemetry"], "wait_s"),
}

BASELINE_DAYS = 3
CHANGE_TYPES = ["firmware_update", "config_change", "map_update", "maintenance", "hardware_swap"]

# Canned tests re-check claims over the same range the verifier accepts cited
# events from (the incident window plus slack), so a claim near the window edge
# is judged against the same data that backs it.
EVIDENCE_SLACK = timedelta(minutes=3)


def _series(
    ctx: ToolContext, metric: str, entity: str | None, start: datetime, end: datetime
) -> list[Event]:
    event_types, key = METRICS[metric]
    events = ctx.store.query_events(
        start=start,
        end=end,
        entities=[entity] if entity else None,
        event_types=event_types,
        limit=MAX_EVENTS,
    )
    return [e for e in events if isinstance(e.payload.get(key), (int, float))]


def _stats(values: list[float]) -> dict:
    n = len(values)
    mean = sum(values) / n
    var = sum((v - mean) ** 2 for v in values) / n
    return {"n": n, "min": min(values), "max": max(values), "mean": round(mean, 2), "std": round(var**0.5, 2)}


def _slope_per_min(points: list[tuple[datetime, float]]) -> float:
    if len(points) < 2:
        return 0.0
    t0 = points[0][0]
    xs = [(t - t0).total_seconds() / 60 for t, _ in points]
    ys = [v for _, v in points]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    denom = sum((x - mx) ** 2 for x in xs)
    if denom == 0:
        return 0.0
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / denom


def _change_point(points: list[tuple[datetime, float]]) -> dict | None:
    """Single largest mean shift with at least 3 samples on each side."""
    if len(points) < 6:
        return None
    ys = [v for _, v in points]
    best, best_i = 0.0, None
    for i in range(3, len(ys) - 2):
        before, after = ys[:i], ys[i:]
        diff = abs(sum(after) / len(after) - sum(before) / len(before))
        if diff > best:
            best, best_i = diff, i
    if best_i is None:
        return None
    spread = max(ys) - min(ys)
    if spread == 0 or best < 0.3 * spread:
        return None
    before, after = ys[:best_i], ys[best_i:]
    return {
        "at": points[best_i][0].isoformat(),
        "before_mean": round(sum(before) / len(before), 2),
        "after_mean": round(sum(after) / len(after), 2),
    }


def get_metric(
    ctx: ToolContext,
    metric: str,
    entity: str | None = None,
    start: str | None = None,
    end: str | None = None,
) -> ToolResult:
    if metric not in METRICS:
        return ToolResult(tool="get_metric", ok=False, error=f"unknown metric {metric}; available: {sorted(METRICS)}")
    events = _series(ctx, metric, entity, _ts(start, ctx.incident.window_start), _ts(end, ctx.incident.window_end))
    if not events:
        return ToolResult(tool="get_metric", ok=False, error=f"no samples for {metric} in range")
    key = METRICS[metric][1]
    points = [(e.ts, float(e.payload[key])) for e in events]
    data = {"metric": metric, "entity": entity, **_stats([v for _, v in points])}
    data["slope_per_min"] = round(_slope_per_min(points), 3)
    data["change_point"] = _change_point(points)
    return ToolResult(tool="get_metric", data=data, event_ids=[e.event_id for e in events])


def compare_to_baseline(
    ctx: ToolContext,
    metric: str,
    entity: str | None = None,
) -> ToolResult:
    """Incident-window mean vs the same clock window on prior days."""
    if metric not in METRICS:
        return ToolResult(tool="compare_to_baseline", ok=False, error=f"unknown metric {metric}; available: {sorted(METRICS)}")
    inc = ctx.incident
    window = _series(ctx, metric, entity, inc.window_start, inc.window_end)
    if not window:
        return ToolResult(tool="compare_to_baseline", ok=False, error=f"no samples for {metric} in incident window")
    baseline: list[float] = []
    key = METRICS[metric][1]
    for d in range(1, BASELINE_DAYS + 1):
        shift = timedelta(days=d)
        baseline += [float(e.payload[key]) for e in _series(ctx, metric, entity, inc.window_start - shift, inc.window_end - shift)]
    if len(baseline) < 3:
        return ToolResult(tool="compare_to_baseline", ok=False, error=f"no baseline samples for {metric} on prior {BASELINE_DAYS} days")

    values = [float(e.payload[key]) for e in window]
    window_mean = sum(values) / len(values)
    bmean = sum(baseline) / len(baseline)
    bstd = (sum((v - bmean) ** 2 for v in baseline) / len(baseline)) ** 0.5
    z = (window_mean - bmean) / bstd if bstd > 1e-9 else 0.0
    pct = 100 * sum(1 for v in baseline if v <= window_mean) / len(baseline)
    return ToolResult(
        tool="compare_to_baseline",
        data={
            "metric": metric,
            "entity": entity,
            "window_mean": round(window_mean, 2),
            "baseline_mean": round(bmean, 2),
            "baseline_std": round(bstd, 2),
            "z_score": round(z, 2),
            "percentile": round(pct, 1),
            "n_window": len(values),
            "n_baseline": len(baseline),
            "baseline_days": BASELINE_DAYS,
        },
        event_ids=[e.event_id for e in window],
    )


def what_changed_before(
    ctx: ToolContext,
    lookback_hours: float = 24,
    entity: str | None = None,
) -> ToolResult:
    """State, deploy, config and maintenance changes before the incident window."""
    end = ctx.incident.window_start
    events = ctx.store.query_events(
        start=end - timedelta(hours=lookback_hours),
        end=end,
        entities=[entity] if entity else None,
        event_types=CHANGE_TYPES,
        limit=MAX_EVENTS,
    )
    changes = [
        {
            "event_id": e.event_id,
            "ts": e.ts.isoformat(),
            "entity_id": e.entity_id,
            "change_type": e.event_type,
            "detail": e.payload,
            "hours_before_window": round((end - e.ts).total_seconds() / 3600, 1),
        }
        for e in events
    ]
    return ToolResult(
        tool="what_changed_before",
        data={"count": len(changes), "lookback_hours": lookback_hours, "changes": changes},
        event_ids=[e.event_id for e in events],
    )


def find_similar_incidents(
    ctx: ToolContext,
    zone: str | None = None,
    symptom: str | None = None,
    limit: int = 3,
) -> ToolResult:
    """Past incidents with confirmed causes, same zone first. No filters: match this incident's zone or symptom."""
    inc = ctx.incident
    if zone or symptom:
        hits = [h for h in ctx.history if (not zone or h.zone == zone) and (not symptom or h.symptom == symptom)]
    else:
        hits = [h for h in ctx.history if h.zone == inc.zone or h.symptom == inc.symptom]
    hits.sort(key=lambda h: (h.zone != inc.zone, h.symptom != inc.symptom))
    return ToolResult(
        tool="find_similar_incidents",
        data={"count": len(hits[:limit]), "incidents": [h.model_dump() for h in hits[:limit]]},
    )


# ---------------------------------------------------------------------------
# Canned library tests
# ---------------------------------------------------------------------------

CannedTest = Callable[[ToolContext], tuple[str, str, list[str]]]  # -> (result, detail, event_ids)


def _stale_reservation(ctx: ToolContext) -> tuple[str, str, list[str]]:
    inc = ctx.incident
    waits = [
        e
        for e in ctx.store.query_events(start=inc.window_start - EVIDENCE_SLACK, end=inc.window_end + EVIDENCE_SLACK, event_types=["agv_state"], limit=MAX_EVENTS)
        if e.payload.get("state") == "waiting"
    ]
    drops = ctx.store.query_events(start=inc.window_start - EVIDENCE_SLACK, end=inc.window_end + EVIDENCE_SLACK, event_types=["disconnected"], limit=MAX_EVENTS)
    for w in waits:
        for d in drops:
            if d.entity_id == w.entity_id and d.ts <= w.ts:
                return "pass", f"{w.entity_id} was waiting after a network drop", [d.event_id, w.event_id]
    return "fail", "no waiting AGV had a network drop in the window", [e.event_id for e in waits[:5]]


def _same_pose_repeat(ctx: ToolContext) -> tuple[str, str, list[str]]:
    inc = ctx.incident
    attempts = ctx.store.query_events(start=inc.window_start - EVIDENCE_SLACK, end=inc.window_end + EVIDENCE_SLACK, event_types=["pick_attempt"], limit=MAX_EVENTS)
    if not attempts:
        return "untestable", "no pick attempts in the window", []
    if not any(e.payload.get("pose_hash") for e in attempts):
        return "untestable", "attempts carry no pose hashes; cannot test grasp repetition", []
    streak: list[Event] = []
    best: list[Event] = []
    prev_pose = None
    for e in attempts:
        p = e.payload
        if p.get("outcome") != "success" and p.get("pose_hash") == prev_pose:
            streak.append(e)
        elif p.get("outcome") != "success":
            streak = [e]
        else:
            streak = []
        prev_pose = p.get("pose_hash")
        if len(streak) > len(best):
            best = list(streak)
    if len(best) >= 3:
        return "pass", f"{len(best)} consecutive failures with pose hash {best[0].payload.get('pose_hash')}", [e.event_id for e in best]
    return "fail", f"longest same-pose failure streak is {len(best)}", [e.event_id for e in best]


def _sku_concentration(ctx: ToolContext) -> tuple[str, str, list[str]]:
    inc = ctx.incident
    attempts = ctx.store.query_events(start=inc.window_start - EVIDENCE_SLACK, end=inc.window_end + EVIDENCE_SLACK, event_types=["pick_attempt"], limit=MAX_EVENTS)
    fails = [e for e in attempts if e.payload.get("outcome") != "success"]
    if not attempts:
        return "untestable", "no pick attempts in the window", []
    if len(fails) < 3:
        return "fail", f"only {len(fails)} failed attempts", [e.event_id for e in fails]
    by_sku: dict[str, list[Event]] = {}
    for e in fails:
        by_sku.setdefault(e.payload.get("sku") or "unknown", []).append(e)
    sku, top = max(by_sku.items(), key=lambda kv: len(kv[1]))
    share = len(top) / len(fails)
    top_tasks = {e.payload.get("task_id") for e in top}
    if len(top_tasks) < 2:
        return "fail", (f"all failures on {sku} come from one task; a problem SKU fails "
                        "across separate picks, this is a single retried item"), [e.event_id for e in top]
    if share >= 0.7:
        return "pass", f"{len(top)} of {len(fails)} failures ({round(100 * share)}%) are on {sku}", [e.event_id for e in top]
    return "fail", f"failures spread across {len(by_sku)} SKUs; top share {round(100 * share)}%", [e.event_id for e in fails[:5]]


def _vacuum_drift(ctx: ToolContext) -> tuple[str, str, list[str]]:
    res = compare_to_baseline(ctx, metric="vacuum_kpa")
    if not res.ok:
        return "untestable", res.error or "no vacuum data", []
    d = res.data
    if d["z_score"] <= -2 or d["percentile"] <= 10:
        return "pass", f"window vacuum mean {d['window_mean']} kPa vs baseline {d['baseline_mean']} (z={d['z_score']})", res.event_ids
    return "fail", f"window vacuum mean {d['window_mean']} kPa is near baseline {d['baseline_mean']} (z={d['z_score']})", res.event_ids


def _pressure_stays_above_seal_threshold(ctx: ToolContext) -> tuple[str, str, list[str]]:
    """Vacuum leak signature: failed grasps whose gripper pressure never crossed the seal threshold."""
    from ..episode import SEAL_THRESHOLD_KPA_ABS

    inc = ctx.incident
    fails = [
        e for e in ctx.store.query_events(start=inc.window_start - EVIDENCE_SLACK, end=inc.window_end + EVIDENCE_SLACK,
                                          event_types=["pick_attempt"], limit=MAX_EVENTS)
        if e.payload.get("outcome") != "success"
    ]
    samples = ctx.store.query_events(start=inc.window_start - EVIDENCE_SLACK, end=inc.window_end + EVIDENCE_SLACK,
                                     event_types=["gripper_sample"], limit=1000)
    by_attempt: dict[str, list[Event]] = {}
    for s in samples:
        if isinstance(s.payload.get("pressure_kpa_abs"), (int, float)) and s.payload.get("attempt_id"):
            by_attempt.setdefault(s.payload["attempt_id"], []).append(s)
    if not fails:
        return "untestable", "no failed pick attempts in the window", []
    if not by_attempt:
        return "untestable", "no gripper pressure samples in the window", []

    never_sealed, evidence = 0, []
    matched = 0
    for f in fails:
        traces = by_attempt.get(f.payload.get("attempt_id"), [])
        if not traces:
            continue
        matched += 1
        low = min(traces, key=lambda s: s.payload["pressure_kpa_abs"])
        if low.payload["pressure_kpa_abs"] > SEAL_THRESHOLD_KPA_ABS:
            never_sealed += 1
            evidence += [f.event_id, low.event_id]
    if matched == 0:
        return "untestable", "failed attempts have no linked gripper samples", []
    failed_tasks = {f.payload.get("task_id") for f in fails}
    if len(failed_tasks) < 3:
        return "fail", (f"failed picks are confined to {len(failed_tasks)} task(s); a vacuum leak "
                        "degrades every pick, so this looks like task-level noise"), evidence
    if matched >= 2 and never_sealed / matched >= 0.8:
        return "pass", (f"{never_sealed} of {matched} failed attempts never reached the "
                        f"{SEAL_THRESHOLD_KPA_ABS} kPa seal threshold"), evidence
    return "fail", f"only {never_sealed} of {matched} failed attempts stayed above the seal threshold", evidence


def _seal_failures_normal_vision(ctx: ToolContext) -> tuple[str, str, list[str]]:
    """Leak, not perception: grasps fail while vision confidence stays normal."""
    inc = ctx.incident
    fails = [
        e for e in ctx.store.query_events(start=inc.window_start - EVIDENCE_SLACK, end=inc.window_end + EVIDENCE_SLACK,
                                          event_types=["pick_attempt"], limit=MAX_EVENTS)
        if e.payload.get("outcome") != "success"
    ]
    scored = [e for e in fails if isinstance(e.payload.get("vision_confidence"), (int, float))]
    if not scored:
        return "untestable", "no failed attempts with vision confidence in the window", []
    confident = [e for e in scored if e.payload["vision_confidence"] >= 0.75]
    frac = len(confident) / len(scored)
    ids = [e.event_id for e in scored[:8]]
    if frac >= 0.8:
        return "pass", f"{len(confident)} of {len(scored)} failed attempts had normal vision confidence", ids
    return "fail", f"only {round(100 * frac)}% of failed attempts had normal vision confidence; perception is suspect", ids


# Injected deadlocks persist 93 s or longer in the validation batches; ordinary
# traffic produces mutual waits that resolve within about 20 s.
MIN_CYCLE_PERSIST_S = 30.0


def _wait_cycle(ctx: ToolContext) -> tuple[str, str, list[str]]:
    """Deadlock signature: a cycle in the AGV wait graph that persists."""
    from .core import get_wait_graph

    inc = ctx.incident
    res = get_wait_graph(ctx, start=(inc.window_start - EVIDENCE_SLACK).isoformat(),
                         end=(inc.window_end + EVIDENCE_SLACK).isoformat())
    if res.data["events_scanned"] == 0:
        return "untestable", "no agv_state events in the window", []
    cycles = res.data["cycles"]
    persistent = [c for c in cycles if c["duration_s"] >= MIN_CYCLE_PERSIST_S]
    if persistent:
        c = persistent[0]
        return "pass", (f"wait cycle {c['agvs']} persisted {c['duration_s']} s "
                        f"({c['first_seen']} to {c['last_seen']})"), [
            eid for cy in persistent for eid in cy["event_ids"]
        ]
    if cycles:
        longest = max(c["duration_s"] for c in cycles)
        return "fail", (f"only transient mutual waits (longest {longest} s); a deadlock "
                        f"persists {MIN_CYCLE_PERSIST_S:.0f} s or more"), [
            eid for cy in cycles for eid in cy["event_ids"]
        ]
    return "fail", "no wait cycle formed at any point in the window", res.event_ids[:5]


def _network_drop_events(ctx: ToolContext) -> tuple[list[Event], int]:
    inc = ctx.incident
    events = ctx.store.query_events(start=inc.window_start - EVIDENCE_SLACK, end=inc.window_end + EVIDENCE_SLACK,
                                    sources=["network"], limit=2000)
    drops = [
        e for e in events
        if e.event_type == "disconnected"
        or e.payload.get("connected") is False
        or (isinstance(e.payload.get("packet_loss_fraction"), (int, float))
            and e.payload["packet_loss_fraction"] >= 0.5)
    ]
    return drops, len(events)


def _loss_precedes_stop(ctx: ToolContext) -> tuple[str, str, list[str]]:
    drops, total = _network_drop_events(ctx)
    if total == 0:
        return "untestable", "no network events in the window", []
    if drops:
        return "pass", f"{len(drops)} connectivity drops in the window", [e.event_id for e in drops[:8]]
    return "fail", f"all {total} network samples in the window show connected with no loss", []


def _location_bound_recurrence(ctx: ToolContext) -> tuple[str, str, list[str]]:
    drops, total = _network_drop_events(ctx)
    if total == 0:
        return "untestable", "no network events in the window", []
    entities = {e.entity_id for e in drops}
    if len(drops) >= 2 and len(entities) >= 2:
        return "pass", f"drops recur across {len(entities)} robots", [e.event_id for e in drops[:8]]
    return "fail", (f"no recurring location-bound drops ({len(drops)} drop(s) "
                    f"across {len(entities)} robot(s))"), [e.event_id for e in drops[:8]]


def _safety_stop_obstacle(ctx: ToolContext) -> tuple[str, str, list[str]]:
    inc = ctx.incident
    stops = ctx.store.query_events(start=inc.window_start - EVIDENCE_SLACK, end=inc.window_end + EVIDENCE_SLACK,
                                   event_types=["safety_stop"], limit=MAX_EVENTS)
    obstacle = [e for e in stops if "obstacle" in str(e.payload.get("reason", ""))]
    if obstacle:
        return "pass", f"{len(obstacle)} safety stops with an obstacle reason", [e.event_id for e in obstacle]
    return "fail", "no safety-scanner stop with an obstacle reason in the window", [e.event_id for e in stops[:5]]


def _recent_change(ctx: ToolContext) -> tuple[str, str, list[str]]:
    res = what_changed_before(ctx, lookback_hours=24)
    changes = res.data["changes"]
    if changes:
        return "pass", f"{len(changes)} change event(s) in the 24 h lookback", res.event_ids
    return "fail", "no firmware, config or map change events in the 24 h before the window", []


CANNED_TESTS: dict[tuple[str, str], CannedTest] = {
    ("network_dead_zone", "loss_precedes_stop"): _loss_precedes_stop,
    ("network_dead_zone", "location_bound_recurrence"): _location_bound_recurrence,
    ("congestion_blocked_aisle", "safety_stop_obstacle"): _safety_stop_obstacle,
    ("firmware_mismatch", "recent_firmware_change"): _recent_change,
    ("firmware_mismatch", "errors_started_after_change"): _recent_change,
    ("fleet_deadlock", "wait_cycle"): _wait_cycle,
    ("fleet_deadlock", "stale_reservation"): _stale_reservation,
    ("grasp_retry_loop", "same_pose_repeat"): _same_pose_repeat,
    ("problem_sku", "sku_concentration"): _sku_concentration,
    ("gripper_wear", "vacuum_drift"): _vacuum_drift,
    ("vacuum_leak", "pressure_stays_above_seal_threshold"): _pressure_stays_above_seal_threshold,
    ("vacuum_leak", "seal_failures_normal_vision"): _seal_failures_normal_vision,
}


def run_library_test(ctx: ToolContext, mode_id: str, signal_id: str) -> ToolResult:
    mode = ctx.library.get(mode_id)
    if mode is None:
        return ToolResult(tool="run_library_test", ok=False, error=f"unknown failure mode {mode_id}")
    if mode.signal(signal_id) is None:
        return ToolResult(tool="run_library_test", ok=False, error=f"{mode_id} has no signal {signal_id}")

    inc = ctx.incident
    present = ctx.store.sources_present(inc.window_start, inc.window_end)
    missing = [s for s in mode.required_sources if s not in present]
    base = {"mode": mode_id, "signal": signal_id}
    if missing:
        return ToolResult(tool="run_library_test", data={**base, "result": "untestable", "detail": f"missing required sources: {missing}"})

    fn = CANNED_TESTS.get((mode_id, signal_id))
    if fn is None:
        sig = mode.signal(signal_id)
        return ToolResult(
            tool="run_library_test",
            data={**base, "result": "untestable", "detail": f"no canned test registered; use the {sig.test} tool directly"},
        )
    result, detail, event_ids = fn(ctx)
    return ToolResult(tool="run_library_test", data={**base, "result": result, "detail": detail}, event_ids=event_ids)
