"""Project configuration (trace_ad/config.yaml, not the dataset's config files)."""
import os
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def load_settings(path=None) -> dict:
    path = Path(path) if path else PROJECT_ROOT / "config.yaml"
    cfg = yaml.safe_load(path.read_text())
    root = Path(os.environ.get("TRACE_DATA_ROOT") or path.parent / cfg["DATA_ROOT"])
    cfg["DATA_ROOT"] = root.expanduser().resolve()
    cfg["dirs"] = {k: path.parent / v for k, v in cfg["dirs"].items()}
    return cfg
