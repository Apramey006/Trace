from dataclasses import dataclass, field

@dataclass
class Task:
    id: str
    kind: str
    robot_id: str
    created: float
    route: list[str] = field(default_factory=list)
    status: str = 'QUEUED'
    started: float | None = None
    finished: float | None = None
    timeout_s: float | None = None

@dataclass
class Robot:
    id: str
    kind: str
    node: str
    status: str = 'IDLE'
    task: Task | None = None
    route: list[str] = field(default_factory=list)
    held: dict = field(default_factory=dict)
    pending: tuple | None = None
    waiting_since: float | None = None
    segment: str | None = None
    origin: str | None = None
    destination: str | None = None
    move_start: float = 0
    move_end: float = 0
    load: float = 0
    process: object = None
    pressure: float = 101.3
    leak: float = .02
    pump: bool = False
    attempt_id: str | None = None
    slip: float = 0
    force: float = 0
    torque: float = 0
