"""Draft operational contracts; replace with agreed project schemas when supplied."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

class Record(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    schema_version: Literal['draft-1'] = 'draft-1'
    sequence: int = Field(ge=0)
    timestamp: str
    time_s: float = Field(ge=0)
    robot_id: str
    task_id: str | None = None

class FleetRoutePlan(Record):
    event: Literal['planned','requested','granted','released','blocking']
    route_id: str
    segments: list[str] = Field(default_factory=list)
    resource_id: str | None = None
    blocked_by: str | None = None

class WarehouseTaskEvent(Record):
    event: Literal['created','assigned','started','completed','failed','delayed','cancelled']
    task_type: Literal['transport','pick']
    age_s: float = Field(ge=0)
    reason: str | None = None

class RobotState(Record):
    robot_type: Literal['agv','picker']
    status: Literal['IDLE','WAITING','MOVING','DETECT','APPROACH','SEAL','LIFT','VERIFY','PLACE','RETRY']
    node: str
    position_m: tuple[float,float]
    velocity_mps: tuple[float,float]
    route: list[str]
    segment_id: str | None = None
    blocked_by: str | None = None
    wait_s: float = Field(ge=0)
    load_kg: float = Field(ge=0)

class GraspAttempt(Record):
    attempt_id: str
    object_id: str
    attempt_number: int = Field(ge=1,le=3)
    outcome: Literal['success','seal_failed','slip','cancelled']
    duration_s: float = Field(ge=0)
    vision_confidence: float = Field(ge=0,le=1)

class GripperSensorSample(Record):
    attempt_id: str | None = None
    pressure_kpa_abs: float = Field(ge=0,le=110)
    seal: bool
    force_n: float = Field(ge=0)
    torque_nm: float
    slip: float = Field(ge=0,le=1)

class VisionObservation(Record):
    attempt_id: str
    object_id: str
    confidence: float = Field(ge=0,le=1)
    position_m: tuple[float,float,float]

class SafetyControllerEvent(Record):
    event: Literal['stall','stall_cleared','overload','proximity']
    zone: str
    action: Literal['warning','clear']

class NetworkHealthSample(Record):
    latency_ms: float = Field(ge=0)
    rssi_dbm: float
    packet_loss_fraction: float = Field(ge=0,le=1)
    connected: bool

MODELS = {c.__name__: c for c in (FleetRoutePlan, WarehouseTaskEvent, RobotState,
          GraspAttempt, GripperSensorSample, VisionObservation, SafetyControllerEvent, NetworkHealthSample)}
