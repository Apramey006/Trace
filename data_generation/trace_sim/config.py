from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

class FaultSpec(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    kind: Literal['deadlock', 'vacuum_leak']
    start_s: float = Field(ge=0)
    duration_s: float = Field(gt=0)
    severity: float = Field(default=1, gt=0, le=1)
    targets: list[str]

class Config(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    seed: int = Field(default=42, ge=0)
    duration_s: float = Field(default=180, gt=0, le=86400)
    base_time: datetime = datetime(2026, 1, 1, tzinfo=timezone.utc)
    agv_count: int = Field(default=5, ge=3, le=5)
    picker_count: int = Field(default=1, ge=1, le=4)
    task_mean_interval_s: float = Field(default=12, gt=0)
    task_timeout_s: float = Field(default=120, gt=0)
    stall_threshold_s: float = Field(default=10, gt=0)
    # Legacy fixtures can explicitly disable the realistic operating profile.
    realistic_operation: bool = True
    batch4_confounders: bool = False
    faults: list[FaultSpec] = Field(default_factory=list)

    @model_validator(mode='after')
    def check_faults(self):
        if self.batch4_confounders and (not self.realistic_operation or self.duration_s < 600 or self.task_timeout_s < 180):
            raise ValueError('batch4_confounders requires realistic operation, >=600 s duration and >=180 s task timeout')
        if self.base_time.utcoffset() is None:
            raise ValueError('base_time must include a timezone')
        # MVP supports one fault of each type; concurrent distinct types are allowed.
        seen = set()
        for f in self.faults:
            if f.kind in seen:
                raise ValueError('At most one fault of each type per episode')
            seen.add(f.kind)
            if f.start_s + f.duration_s >= self.duration_s:
                raise ValueError('Fault must end before the episode horizon')
            if len(set(f.targets)) != len(f.targets):
                raise ValueError('Targets must be unique')
            valid = ({f'agv_{i}' for i in range(self.agv_count)} if f.kind == 'deadlock'
                     else {f'picker_{i}' for i in range(self.picker_count)})
            if not f.targets or not set(f.targets) <= valid:
                raise ValueError('Unknown or empty fault targets')
            if f.kind == 'deadlock' and len(f.targets) != 3:
                raise ValueError('Deadlock requires exactly three AGVs')
        return self

def load_config(path):
    return Config.model_validate(yaml.safe_load(Path(path).read_text()))
