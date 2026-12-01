"""Fault-injection scenarios for the pick-to-pallet workflow.

Each scenario returns events in the shared schema, the incident the detector would open,
and the ground-truth cause. Seed 0 is the canonical, noise-free variant the unit tests pin
down. Seeds above 0 vary fault timing, fleet size, benign noise events and sometimes drop a
non-essential source, so the benchmark is not 40 copies of the same 8 incidents. A scenario
never drops a source its true cause requires.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from ..schema import Entity, Event, GroundTruth, Incident, LabeledIncident
from ..store import InMemoryStore

BASE = datetime(2026, 11, 10, 10, 0, 0)
DAY = 86400
WINDOW = timedelta(minutes=15)


@dataclass
class Scenario:
    name: str
    store: InMemoryStore
    incident: Incident
    truth: GroundTruth
    history: list[LabeledIncident] = field(default_factory=list)


def _entities(zone: str, n_agvs: int = 5) -> list[Entity]:
    ents = [Entity(entity_id=f"AGV-0{i}", kind="agv", zone=zone, vendor="VendorA", model="M1")
            for i in range(1, n_agvs + 1)]
    ents += [
        Entity(entity_id="PICK-01", kind="picker", zone=zone, vendor="VendorB"),
        Entity(entity_id="PAL-02", kind="palletizer", zone=zone, vendor="VendorC"),
        Entity(entity_id="AP-07", kind="access_point", zone=zone),
        Entity(entity_id="CAM-01", kind="camera", zone=zone),
    ]
    return ents


class _Builder:
    def __init__(self, seed: int) -> None:
        self.rng = random.Random(seed)
        self.seed = seed
        self.raw: list[dict] = []
        self.offset = float(self.rng.choice([0, 45, 90, 150])) if seed else 0.0
        self.n_agvs = self.rng.randint(5, 7) if seed else 5

    @property
    def agvs(self) -> list[str]:
        return [f"AGV-0{i}" for i in range(1, self.n_agvs + 1)]

    def add(self, sec: float, source: str, entity: str, zone: str, etype: str, **payload) -> None:
        self.raw.append(dict(ts=BASE + timedelta(seconds=sec), source=source, entity_id=entity, zone=zone,
                             event_type=etype, payload=payload))

    def fadd(self, sec: float, *args, **payload) -> None:
        """Fault-timeline event: shifted by the per-seed offset so incidents vary in timing."""
        self.add(sec + self.offset, *args, **payload)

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
        for agv in self.agvs:
            for sec in range(0, 900, 30):
                jitter = self.rng.uniform(-2, 2)
                rssi = -55 + self.rng.uniform(-4, 4)
                if rssi_drop_for and agv in rssi_drop_for and drop_window and drop_window[0] <= sec <= drop_window[1]:
                    continue  # no heartbeat while disconnected
                self.add(sec + jitter, "network", agv, zone, "heartbeat", rssi_dbm=round(rssi, 1), ap="AP-07")
        for i, sec in enumerate(range(20, 900, 120)):
            self.add(sec, "wms", "PAL-02", zone, "task_created", task_id=f"T-{100 + i}")
        depths = queue_depth or [self.rng.randint(1, 3) for _ in range(8)]
        for i, sec in enumerate(range(0, 900, 120)):
            self.add(sec + 5, "wms", "PICK-01", zone, "queue_depth", depth=depths[i % len(depths)])

        # prior-day baseline for compare_to_baseline: same clock window, normal behavior
        for d in range(1, baseline_days + 1):
            off = -d * DAY
            for agv in self.agvs:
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

        # benign noise on non-canonical seeds: transient weak signal, a cancelled task
        if self.seed:
            for _ in range(self.rng.randint(1, 3)):
                agv = self.rng.choice(self.agvs)
                self.add(self.rng.uniform(0, 880), "network", agv, zone, "rssi_low",
                         rssi_dbm=round(-68 - self.rng.uniform(0, 5), 1), ap="AP-07")
            if self.rng.random() < 0.5:
                self.add(self.rng.uniform(0, 880), "wms", "PAL-02", zone, "task_cancelled",
                         task_id=f"T-{self.rng.randint(300, 399)}")

    def build(self, name: str, zone: str, incident: Incident, cause: str,
              history: list[LabeledIncident] | None = None,
              droppable: tuple[str, ...] = ()) -> Scenario:
        if self.seed and droppable and self.rng.random() < 0.35:
            gone = self.rng.choice(droppable)
            self.raw = [r for r in self.raw if r["source"] != gone]
        self.raw.sort(key=lambda r: r["ts"])
        events = [Event(event_id=f"EVT-{n:04d}", raw_ref=f"{r['source']}.log:{n}", **r) for n, r in enumerate(self.raw, 1)]
        return Scenario(name, InMemoryStore(events, _entities(zone, self.n_agvs)), incident,
                        GroundTruth(incident_id=incident.incident_id, cause_id=cause), history or [])


def _incident(iid: str, symptom: str, entity: str, zone: str, hits: list[str]) -> Incident:
    return Incident(incident_id=iid, symptom=symptom, primary_entity=entity, zone=zone,
                    window_start=BASE, window_end=BASE + WINDOW, detector_hits=hits)


# ---------------------------------------------------------------------------
# AGV scenarios
# ---------------------------------------------------------------------------


def deadlock_scenario(seed: int = 0) -> Scenario:
    """Three AGVs wait on each other at node N7; palletizer starves. Network is healthy."""
    zone = "C"
    b = _Builder(seed)
    b.background(zone)
    b.fadd(90, "picker", "PICK-01", zone, "load_ready", task_id="T-101")
    b.fadd(95, "agv_fleet", "AGV-03", zone, "task_assigned", task_id="T-101", dest="PAL-02")
    for agv, other in [("AGV-03", "AGV-04"), ("AGV-04", "AGV-05"), ("AGV-05", "AGV-03")]:
        b.fadd(130, "agv_fleet", agv, zone, "agv_state", state="waiting", waiting_on=other, node="N7")
        b.fadd(160, "agv_fleet", agv, zone, "agv_state", state="waiting", waiting_on=other, node="N7")
    b.fadd(180, "palletizer", "PAL-02", zone, "idle_starved", awaiting_task="T-101")
    b.fadd(600, "agv_fleet", "AGV-04", zone, "deadlock_recovery", action="manual_clear")
    b.fadd(640, "palletizer", "PAL-02", zone, "resumed", task_id="T-101")
    inc = _incident(f"INC-DL-{seed}", "station_starved", "PAL-02", zone, ["palletizer_idle_with_open_task"])
    return b.build("deadlock", zone, inc, "fleet_deadlock", droppable=("network", "picker"))


def dead_zone_scenario(seed: int = 0) -> Scenario:
    """AGV-03 loses Wi-Fi in Zone B, stalls mid-delivery, palletizer starves."""
    zone = "B"
    b = _Builder(seed)
    drop = (120 + b.offset, 540 + b.offset)
    b.background(zone, rssi_drop_for={"AGV-03"}, drop_window=drop)
    b.fadd(90, "picker", "PICK-01", zone, "load_ready", task_id="T-101")
    b.fadd(95, "agv_fleet", "AGV-03", zone, "task_assigned", task_id="T-101", dest="PAL-02")
    b.fadd(115, "network", "AGV-03", zone, "rssi_low", rssi_dbm=-82, ap="AP-07")
    b.fadd(120, "network", "AGV-03", zone, "disconnected", ap="AP-07")
    b.fadd(130, "agv_fleet", "AGV-03", zone, "agv_state", state="stopped", reason="comm_timeout", node="N4")
    b.fadd(180, "palletizer", "PAL-02", zone, "idle_starved", awaiting_task="T-101")
    b.fadd(540, "network", "AGV-03", zone, "reconnected", ap="AP-07")
    b.fadd(560, "agv_fleet", "AGV-03", zone, "agv_state", state="moving", node="N4")
    b.fadd(660, "palletizer", "PAL-02", zone, "resumed", task_id="T-101")
    inc = _incident(f"INC-DZ-{seed}", "station_starved", "PAL-02", zone, ["palletizer_idle_with_open_task"])
    history = [
        LabeledIncident(incident_id="INC-H-21", symptom="agv_stopped", zone=zone, primary_entity="AGV-01",
                        confirmed_cause="network_dead_zone", action_taken="temporary_reroute", recurred=True),
        LabeledIncident(incident_id="INC-H-34", symptom="station_starved", zone=zone, primary_entity="AGV-05",
                        confirmed_cause="network_dead_zone", action_taken="rf_survey", recurred=True),
    ]
    return b.build("dead_zone", zone, inc, "network_dead_zone", history=history, droppable=("picker", "wms"))


def firmware_mismatch_scenario(seed: int = 0) -> Scenario:
    """AGV-02 got a firmware update hours earlier and now faults repeatedly; peers run clean."""
    zone = "C"
    b = _Builder(seed)
    b.background(zone)
    b.add(-6 * 3600, "maintenance", "AGV-02", zone, "firmware_update",
          from_version="2.3.1", to_version="2.4.0", by="night_shift")
    b.fadd(95, "agv_fleet", "AGV-02", zone, "task_assigned", task_id="T-101", dest="PAL-02")
    for sec in (130, 260, 390):
        b.fadd(sec, "agv_fleet", "AGV-02", zone, "agv_state", state="error", reason="nav_stack_crash", node="N2")
        b.fadd(sec + 15, "agv_fleet", "AGV-02", zone, "fault_code", code="E-471", subsystem="navigation")
    b.fadd(180, "palletizer", "PAL-02", zone, "idle_starved", awaiting_task="T-101")
    b.fadd(430, "agv_fleet", "AGV-02", zone, "task_reassigned", task_id="T-101", to="AGV-04")
    b.fadd(620, "palletizer", "PAL-02", zone, "resumed", task_id="T-101")
    inc = _incident(f"INC-FW-{seed}", "agv_stopped", "AGV-02", zone, ["agv_repeated_fault"])
    return b.build("firmware_mismatch", zone, inc, "firmware_mismatch", droppable=("picker",))


def congestion_scenario(seed: int = 0) -> Scenario:
    """A pallet blocks aisle N5: safety stop at the head, a wait chain behind it, no cycle."""
    zone = "E"
    b = _Builder(seed)
    b.background(zone)
    b.fadd(90, "picker", "PICK-01", zone, "load_ready", task_id="T-101")
    b.fadd(95, "agv_fleet", "AGV-01", zone, "task_assigned", task_id="T-101", dest="PAL-02")
    b.fadd(120, "agv_fleet", "AGV-01", zone, "safety_stop", reason="obstacle_in_path", node="N5")
    b.fadd(125, "agv_fleet", "AGV-01", zone, "agv_state", state="stopped", reason="safety_stop", node="N5")
    for sec in (140, 200):
        b.fadd(sec, "agv_fleet", "AGV-02", zone, "agv_state", state="waiting", waiting_on="AGV-01", node="N5")
        b.fadd(sec + 5, "agv_fleet", "AGV-03", zone, "agv_state", state="waiting", waiting_on="AGV-02", node="N5")
        b.fadd(sec + 10, "agv_fleet", "AGV-04", zone, "agv_state", state="waiting", waiting_on="AGV-03", node="N5")
    b.fadd(150, "camera", "CAM-01", zone, "obstruction_detected", node="N5", object="pallet")
    b.fadd(240, "palletizer", "PAL-02", zone, "idle_starved", awaiting_task="T-101")
    b.fadd(500, "agv_fleet", "AGV-01", zone, "safety_clear", node="N5")
    b.fadd(520, "agv_fleet", "AGV-01", zone, "agv_state", state="moving", node="N5")
    b.fadd(640, "palletizer", "PAL-02", zone, "resumed", task_id="T-101")
    inc = _incident(f"INC-CG-{seed}", "agv_stopped", "AGV-01", zone, ["agv_stopped_with_queue"])
    return b.build("congestion", zone, inc, "congestion_blocked_aisle", droppable=("network", "camera"))


# ---------------------------------------------------------------------------
# Picker scenarios
# ---------------------------------------------------------------------------


def grasp_retry_loop_scenario(seed: int = 0) -> Scenario:
    """PICK-01 retries the identical failing grasp on one bin; other SKUs pick fine."""
    zone = "A"
    b = _Builder(seed)
    b.background(zone)

    def ok_vac() -> float:
        return round(81 + b.rng.uniform(-2, 2), 1)  # healthy, matches the prior-day baseline

    for i, sec in enumerate((20, 50, 80)):
        b.fadd(sec, "picker", "PICK-01", zone, "pick_attempt", task_id=f"T-20{i}", sku="SKU-BOX-S",
               pose_hash=f"ph-a{i}", retry_index=0, vacuum_kpa=ok_vac(), seal_time_ms=120, outcome="success")
    for r in range(8):
        b.fadd(110 + 20 * r, "picker", "PICK-01", zone, "pick_attempt", task_id="T-210", sku="SKU-4471",
               pose_hash="ph-9f3a", retry_index=r, vacuum_kpa=ok_vac(), seal_time_ms=130, outcome="fail_no_lift")
    b.fadd(290, "picker", "PICK-01", zone, "routed_to_manual", task_id="T-210", sku="SKU-4471", after_retries=8)
    b.fadd(320, "palletizer", "PAL-02", zone, "idle_starved", awaiting_task="T-210")
    for i, sec in enumerate((360, 400)):
        b.fadd(sec, "picker", "PICK-01", zone, "pick_attempt", task_id=f"T-21{i + 1}", sku="SKU-JAR-M",
               pose_hash=f"ph-b{i}", retry_index=0, vacuum_kpa=ok_vac(), seal_time_ms=118, outcome="success")
    inc = _incident(f"INC-RL-{seed}", "pick_failures", "PICK-01", zone, ["repeated_failed_picks_same_task"])
    return b.build("grasp_retry_loop", zone, inc, "grasp_retry_loop", droppable=("network", "wms"))


def problem_sku_scenario(seed: int = 0) -> Scenario:
    """One glass jar SKU defeats perception across tasks and poses; everything else picks fine."""
    zone = "A"
    b = _Builder(seed)
    b.background(zone)

    def ok_vac() -> float:
        return round(81 + b.rng.uniform(-2, 2), 1)

    sec = 20.0
    n = 0
    for task in range(3):  # three different bins of the same bad SKU
        for attempt in range(3):
            b.fadd(sec, "picker", "PICK-01", zone, "pick_attempt", task_id=f"T-30{task}", sku="SKU-GLASS-JAR",
                   pose_hash=f"ph-g{task}{attempt}", retry_index=attempt, vacuum_kpa=ok_vac(),
                   seal_time_ms=135, outcome="fail_no_seal")
            sec += 25
            n += 1
        b.fadd(sec, "picker", "PICK-01", zone, "routed_to_manual", task_id=f"T-30{task}", sku="SKU-GLASS-JAR", after_retries=3)
        sec += 20
        # a healthy pick between the bad bins
        b.fadd(sec, "picker", "PICK-01", zone, "pick_attempt", task_id=f"T-31{task}", sku="SKU-BOX-S",
               pose_hash=f"ph-h{task}", retry_index=0, vacuum_kpa=ok_vac(), seal_time_ms=119, outcome="success")
        sec += 30
    b.fadd(sec, "picker", "PICK-01", zone, "pick_attempt", task_id="T-320", sku="SKU-JAR-M",
           pose_hash="ph-j0", retry_index=0, vacuum_kpa=ok_vac(), seal_time_ms=121, outcome="success")
    inc = _incident(f"INC-PS-{seed}", "pick_failures", "PICK-01", zone, ["pick_failure_rate_high"])
    history = [
        LabeledIncident(incident_id="INC-H-55", symptom="pick_failures", zone=zone, primary_entity="PICK-01",
                        confirmed_cause="problem_sku", action_taken="route_sku_to_manual", recurred=False),
    ]
    return b.build("problem_sku", zone, inc, "problem_sku", history=history, droppable=("network", "wms"))


def gripper_wear_scenario(seed: int = 0) -> Scenario:
    """Suction degrades across every SKU: vacuum sags below baseline, seal time climbs, failures mount."""
    zone = "A"
    b = _Builder(seed)
    b.background(zone, baseline_vacuum=81.0)
    skus = ["SKU-BOX-S", "SKU-JAR-M", "SKU-TOTE-L"]
    for i in range(14):
        vac = round(74 - 0.9 * i + b.rng.uniform(-0.8, 0.8), 1)
        b.fadd(30 + 45 * i, "picker", "PICK-01", zone, "pick_attempt", task_id=f"T-40{i:02d}", sku=skus[i % 3],
               pose_hash=f"ph-w{i}", retry_index=0, vacuum_kpa=vac,
               seal_time_ms=int(130 + 4 * i), outcome="success" if vac > 69 else "fail_no_seal")
    inc = _incident(f"INC-GW-{seed}", "pick_failures", "PICK-01", zone, ["pick_failure_rate_high"])
    return b.build("gripper_wear", zone, inc, "gripper_wear", droppable=("network", "wms"))


# ---------------------------------------------------------------------------
# Flow scenarios
# ---------------------------------------------------------------------------


def upstream_starvation_scenario(seed: int = 0) -> Scenario:
    """Palletizer idles because the picker backlog grew and no load was ready. AGVs and network are fine."""
    zone = "D"
    b = _Builder(seed)
    b.background(zone, queue_depth=[5, 6, 8, 9, 11, 12, 13, 14])
    for i, agv in enumerate(b.agvs[:2]):
        b.fadd(100 + 10 * i, "agv_fleet", agv, zone, "agv_state", state="idle", node=f"N{i + 1}")
    b.fadd(180, "palletizer", "PAL-02", zone, "idle_starved", awaiting_task="T-101")
    b.fadd(430, "palletizer", "PAL-02", zone, "idle_starved", awaiting_task="T-101")
    b.fadd(700, "picker", "PICK-01", zone, "load_ready", task_id="T-101")
    b.fadd(705, "agv_fleet", "AGV-01", zone, "task_assigned", task_id="T-101", dest="PAL-02")
    b.fadd(740, "palletizer", "PAL-02", zone, "resumed", task_id="T-101")
    inc = _incident(f"INC-US-{seed}", "station_starved", "PAL-02", zone, ["palletizer_idle_with_open_task"])
    return b.build("upstream_starvation", zone, inc, "upstream_starvation", droppable=("network",))


SCENARIOS = {
    "deadlock": deadlock_scenario,
    "dead_zone": dead_zone_scenario,
    "grasp_retry_loop": grasp_retry_loop_scenario,
    "problem_sku": problem_sku_scenario,
    "gripper_wear": gripper_wear_scenario,
    "upstream_starvation": upstream_starvation_scenario,
    "firmware_mismatch": firmware_mismatch_scenario,
    "congestion": congestion_scenario,
}
