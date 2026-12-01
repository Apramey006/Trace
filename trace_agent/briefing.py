"""Builds the compact context package for the investigator. Deterministic; no raw logs."""

from __future__ import annotations

from .tools.context import ToolContext

# Left out of the digest; still available through tools. Covers both the internal mini-sim
# (heartbeat, task_created, queue_depth) and data_generation episodes (telemetry repeats,
# per-sample sensor streams, routine task/route lifecycle).
ROUTINE_TYPES = {
    "heartbeat", "task_created", "queue_depth",
    "agv_telemetry", "picker_state", "picker_telemetry",
    "gripper_sample", "network_sample", "vision_observation",
    "task_assigned", "task_started", "task_completed",
    "route_planned", "route_requested", "route_granted", "route_released",
}
MAX_DIGEST = 40


def build_briefing(ctx: ToolContext) -> str:
    inc = ctx.incident
    lines: list[str] = []

    lines += [
        "## Incident",
        f"- id: {inc.incident_id}",
        f"- symptom: {inc.symptom}",
        f"- primary entity: {inc.primary_entity}",
        f"- zone: {inc.zone}",
        f"- window: {inc.window_start.isoformat()} to {inc.window_end.isoformat()}",
        f"- detector hits: {', '.join(inc.detector_hits) or 'none'}",
        "",
    ]

    events = ctx.store.query_events(start=inc.window_start, end=inc.window_end, limit=2000)
    notable = [e for e in events if e.event_type not in ROUTINE_TYPES][:MAX_DIGEST]
    ctx.seen_event_ids.update(e.event_id for e in notable)
    lines.append(f"## Timeline digest ({len(notable)} notable of {len(events)} events; routine telemetry omitted)")
    for e in notable:
        payload = ", ".join(f"{k}={v}" for k, v in e.payload.items())
        lines.append(f"- {e.event_id} {e.ts.time().isoformat()} {e.source}/{e.entity_id} {e.event_type} {payload}")
    lines.append("")

    lines.append("## Candidate hypotheses")
    for m in ctx.library.candidates(inc.symptom):
        lines.append(f"### {m.id}: {m.name}")
        lines.append(m.description)
        lines += [f"- support `{s.id}` ({s.weight}): {s.desc} [test: {s.test}]" for s in m.support]
        lines += [f"- refute `{s.id}` ({s.weight}): {s.desc} [test: {s.test}]" for s in m.refute]
        lines.append(f"- playbooks: {', '.join(m.playbooks)}")
        lines.append(f"- required sources: {', '.join(m.required_sources)}")
    lines.append("")

    entities = ctx.store.get_entities()
    if entities:
        lines.append("## Site context")
        for ent in entities:
            meta = ", ".join(f"{k}={v}" for k, v in ent.model_dump(exclude={"entity_id"}).items() if v)
            lines.append(f"- {ent.entity_id}: {meta}")
        lines.append("")

    similar = [h for h in ctx.history if h.zone == inc.zone or h.symptom == inc.symptom][:3]
    if similar:
        lines.append("## Similar past incidents (engineer-confirmed)")
        for h in similar:
            lines.append(
                f"- {h.incident_id} zone={h.zone} symptom={h.symptom} cause={h.confirmed_cause}"
                f" action={h.action_taken} recurred={h.recurred}"
            )
        lines.append("")

    present = ctx.store.sources_present(inc.window_start, inc.window_end)
    expected = {"picker", "agv_fleet", "palletizer", "wms", "network"}
    lines.append("## Data coverage")
    lines.append(f"- present: {', '.join(sorted(present))}")
    lines.append(f"- missing: {', '.join(sorted(expected - present)) or 'none'}")
    lines.append("- firmware versions: " + ("present" if any(e.firmware for e in entities) else "missing"))
    # TODO: alignment confidence per source.
    return "\n".join(lines)
