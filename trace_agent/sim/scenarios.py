"""Fault-injection scenarios for the pick-to-pallet workflow.

Each scenario returns events in the shared schema, the incident the detector would open,
and the ground-truth cause. This is a deliberately small starting point; the next step is a
discrete-event simulator with parameters (fleet size, timing, noise, missing sources).
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from ..schema import Entity, Event, GroundTruth, Incident, LabeledIncident
from ..store import InMemoryStore

BASE = datetime(2026, 11, 10, 10, 0, 0)
DAY = 86400


@dataclass
class Scenario:
    name: str
    store: InMemoryStore
    incident: Incident
    truth: GroundTruth
    history: list[LabeledIncident] = field(default_factory=list)


def _entities(zone: str) -> list[Entity]:
    ents = [Entity(entity_id=f"AGV-0{i}", kind="agv", zone=zone, vendor="VendorA", model="M1") for i in range(1, 6)]
    ents += [
        Entity(entity_id="PICK-01", kind="picker", zone=zone, vendor="VendorB"),
        Entity(entity_id="PAL-02", kind="palletizer", zone=zone, vendor="VendorC"),
        Entity(entity_id="AP-07", kind="access_point", zone=zone),
    ]
    return ents


class _Builder:
    def __init__(self, seed: int) -> None:
        self.rng = random.Random(seed)
        self.raw: list[dict] = []

    def add(self, sec: float, source: str, entity: str, zone: str, etype: str, **payload) -> None:
        self.raw.append(dict(ts=BASE + timedelta(seconds=sec), source=source, entity_id=entity, zone=zone,
                             event_type=etype, payload=payload))

    def background(
        self,
        zone: str,
        rssi_drop_for: set[str] | None = None,
        drop_window: tuple[float, float] | None = None,
        queue_depth: list[int] | None = None,
        baseline_days: int = 3,
        baseline_vacuum: float = 81.0,
    ) -> None:
        """Routine telemetry for the incident day plus sparser baseline on prior days."""
        agvs = [f"AGV-0{i}" for i in range(1, 6)]
        for agv in agvs:
            for sec in range(0, 900, 30):
                jitter = self.rng.uniform(-2, 2)
                rssi = -55 + self.rng.uniform(-4, 4)
                if rssi_drop_for and agv in rssi_drop_for and drop_window and drop_window[0] <= sec <= drop_window[1]:
                    continue  # no heartbeat while disconnected
                self.add(sec + jitter, "network", agv, zone, "heartbeat", rssi_dbm=round(rssi, 1), ap="AP-07")
        for i, sec in enumerate(range(20, 900, 120)):
            self.add(sec, "wms", "PAL-02", zone, "task_created", task_id=f"T-{100 + i}")
        depths = queue_depth or [self.rng.randint(1, 3) for _ in range(0, 900, 120)]
        for i, sec in enumerate(range(0, 900, 120)):
            self.add(sec + 5, "wms", "PICK-01", zone, "queue_depth", depth=depths[i % len(depths)])

        # prior-day baseline for compare_to_baseline: same clock window, normal behavior
        for d in range(1, baseline_days + 1):
            off = -d * DAY
            for agv in agvs:
                for sec in range(0, 900, 120):
                    self.add(off + sec + self.rng.uniform(-2, 2), "network", agv, zone, "heartbeat",
                             rssi_dbm=round(-55 + self.rng.uniform(-4, 4), 1), ap="AP-07")
            for sec in range(0, 900, 180):
                self.add(off + sec + 5, "wms", "PICK-01", zone, "queue_depth", depth=self.rng.randint(1, 3))
            for j, sec in enumerate(range(0, 900, 90)):
                self.add(off + sec, "picker", "PICK-01", zone, "pick_attempt",
                         task_id=f"B{d}-{j}", sku="SKU-BOX-S", pose_hash=f"ph-d{d}{j}", retry_index=0,
                         vacuum_kpa=round(baseline_vacuum + self.rng.uniform(-1.5, 1.5), 1),
                         seal_time_ms=int(120 + self.rng.uniform(-10, 10)), outcome="success")

    def build(self, name: str, zone: str, incident: Incident, cause: str,
              history: list[LabeledIncident] | None = None) -> Scenario:
        self.raw.sort(key=lambda r: r["ts"])
        events = [Event(event_id=f"EVT-{n:04d}", raw_ref=f"{r['source']}.log:{n}", **r) for n, r in enumerate(self.raw, 1)]
        return Scenario(name, InMemoryStore(events, _entities(zone)), incident,
                        GroundTruth(incident_id=incident.incident_id, cause_id=cause), history or [])


def deadlock_scenario(seed: int = 0) -> Scenario:
    """Three AGVs wait on each other at node N7; palletizer starves. Network is healthy."""
    zone = "C"
    b = _Builder(seed)
    b.background(zone)
    b.add(90, "picker", "PICK-01", zone, "load_ready", task_id="T-101")
    b.add(95, "agv_fleet", "AGV-03", zone, "task_assigned", task_id="T-101", dest="PAL-02")
    for agv, other in [("AGV-03", "AGV-04"), ("AGV-04", "AGV-05"), ("AGV-05", "AGV-03")]:
        b.add(130, "agv_fleet", agv, zone, "agv_state", state="waiting", waiting_on=other, node="N7")
        b.add(160, "agv_fleet", agv, zone, "agv_state", state="waiting", waiting_on=other, node="N7")
    b.add(180, "palletizer", "PAL-02", zone, "idle_starved", awaiting_task="T-101")
    b.add(600, "agv_fleet", "AGV-04", zone, "deadlock_recovery", action="manual_clear")
    b.add(640, "palletizer", "PAL-02", zone, "resumed", task_id="T-101")
    inc = Incident(incident_id="INC-DL-%d" % seed, symptom="station_starved", primary_entity="PAL-02", zone=zone,
                   window_start=BASE, window_end=BASE + timedelta(minutes=15), detector_hits=["palletizer_idle_with_open_task"])
    return b.build("deadlock", zone, inc, "fleet_deadlock")


def dead_zone_scenario(seed: int = 0) -> Scenario:
    """AGV-03 loses Wi-Fi in Zone B, stalls mid-delivery, palletizer starves."""
    zone = "B"
    b = _Builder(seed)
    b.background(zone, rssi_drop_for={"AGV-03"}, drop_window=(120, 540))
    b.add(90, "picker", "PICK-01", zone, "load_ready", task_id="T-101")
    b.add(95, "agv_fleet", "AGV-03", zone, "task_assigned", task_id="T-101", dest="PAL-02")
    b.add(115, "network", "AGV-03", zone, "rssi_low", rssi_dbm=-82, ap="AP-07")
    b.add(120, "network", "AGV-03", zone, "disconnected", ap="AP-07")
    b.add(130, "agv_fleet", "AGV-03", zone, "agv_state", state="stopped", reason="comm_timeout", node="N4")
    b.add(180, "palletizer", "PAL-02", zone, "idle_starved", awaiting_task="T-101")
    b.add(540, "network", "AGV-03", zone, "reconnected", ap="AP-07")
    b.add(560, "agv_fleet", "AGV-03", zone, "agv_state", state="moving", node="N4")
    b.add(660, "palletizer", "PAL-02", zone, "resumed", task_id="T-101")
    inc = Incident(incident_id="INC-DZ-%d" % seed, symptom="station_starved", primary_entity="PAL-02", zone=zone,
                   window_start=BASE, window_end=BASE + timedelta(minutes=15), detector_hits=["palletizer_idle_with_open_task"])
    history = [
        LabeledIncident(incident_id="INC-H-21", symptom="agv_stopped", zone=zone, primary_entity="AGV-01",
                        confirmed_cause="network_dead_zone", action_taken="temporary_reroute", recurred=True),
        LabeledIncident(incident_id="INC-H-34", symptom="station_starved", zone=zone, primary_entity="AGV-05",
                        confirmed_cause="network_dead_zone", action_taken="rf_survey", recurred=True),
    ]
    return b.build("dead_zone", zone, inc, "network_dead_zone", history=history)


def grasp_retry_loop_scenario(seed: int = 0) -> Scenario:
    """PICK-01 retries the identical failing grasp on one bin; other SKUs pick fine."""
    zone = "A"
    b = _Builder(seed)
    b.background(zone)

    def ok_vac() -> float:
        return round(81 + b.rng.uniform(-2, 2), 1)  # healthy, matches the prior-day baseline

    for i, sec in enumerate((20, 50, 80)):
        b.add(sec, "picker", "PICK-01", zone, "pick_attempt", task_id=f"T-20{i}", sku="SKU-BOX-S",
              pose_hash=f"ph-a{i}", retry_index=0, vacuum_kpa=ok_vac(), seal_time_ms=120, outcome="success")
    for r in range(8):
        b.add(110 + 20 * r, "picker", "PICK-01", zone, "pick_attempt", task_id="T-210", sku="SKU-4471",
              pose_hash="ph-9f3a", retry_index=r, vacuum_kpa=ok_vac(), seal_time_ms=130, outcome="fail_no_lift")
    b.add(290, "picker", "PICK-01", zone, "routed_to_manual", task_id="T-210", sku="SKU-4471", after_retries=8)
    b.add(320, "palletizer", "PAL-02", zone, "idle_starved", awaiting_task="T-210")
    for i, sec in enumerate((360, 400)):
        b.add(sec, "picker", "PICK-01", zone, "pick_attempt", task_id=f"T-21{i + 1}", sku="SKU-JAR-M",
              pose_hash=f"ph-b{i}", retry_index=0, vacuum_kpa=ok_vac(), seal_time_ms=118, outcome="success")
    inc = Incident(incident_id=f"INC-RL-{seed}", symptom="pick_failures", primary_entity="PICK-01", zone=zone,
                   window_start=BASE, window_end=BASE + timedelta(minutes=15),
                   detector_hits=["repeated_failed_picks_same_task"])
    return b.build("grasp_retry_loop", zone, inc, "grasp_retry_loop")


# TODO: remaining failure-mode scenarios and parameterized variation (fleet size, noise, missing sources).
SCENARIOS = {
    "deadlock": deadlock_scenario,
    "dead_zone": dead_zone_scenario,
    "grasp_retry_loop": grasp_retry_loop_scenario,
}
