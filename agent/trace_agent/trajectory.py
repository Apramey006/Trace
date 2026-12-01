"""JSONL trajectory logging. Every run is logged: these become eval data and environment episodes."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class Trajectory:
    def __init__(
        self,
        incident_id: str,
        meta: dict[str, Any] | None = None,
        *,
        run_id: str | None = None,
        records: list[dict[str, Any]] | None = None,
    ) -> None:
        self.run_id = run_id or uuid.uuid4().hex[:12]
        self.incident_id = incident_id
        self.records: list[dict[str, Any]] = list(records or [])
        if not self.records:
            self.log("run_start", **(meta or {}))

    def log(self, kind: str, **data: Any) -> None:
        self.records.append({
            "run_id": self.run_id,
            "incident_id": self.incident_id,
            "t": datetime.now(timezone.utc).isoformat(),
            "kind": kind,
            **data,
        })

    def save(self, directory: str | Path = "runs") -> Path:
        path = Path(directory)
        path.mkdir(parents=True, exist_ok=True)
        out = path / f"{self.incident_id}_{self.run_id}.jsonl"
        with out.open("w") as f:
            for r in self.records:
                f.write(json.dumps(r, default=str) + "\n")
        return out
