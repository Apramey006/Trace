"""Half-open sliding windows: [start, start + window_s)."""
import math

import numpy as np
import pandas as pd

KEYS = ["episode_id", "split", "window_id", "window_start", "window_end",
        "entity_type", "entity_id"]
AGVS = [f"agv_{i}" for i in range(5)]
ENTITIES = {"fleet": ["fleet"], "agv": AGVS, "picker": ["picker_0"]}


def n_windows(duration_s, window_s=60, stride_s=15) -> int:
    if duration_s < window_s:
        return 0
    return math.floor((duration_s - window_s) / stride_s) + 1


def window_starts(duration_s, window_s=60, stride_s=15) -> np.ndarray:
    return np.arange(n_windows(duration_s, window_s, stride_s), dtype=float) * stride_s


def key_frame(episode_id, split, entity_type, duration_s, window_s=60, stride_s=15):
    """Key columns, ordered by window then entity."""
    rows = [(episode_id, split, f"{episode_id}_w{i:04d}", start, start + window_s,
             entity_type, entity)
            for i, start in enumerate(window_starts(duration_s, window_s, stride_s))
            for entity in ENTITIES[entity_type]]
    return pd.DataFrame(rows, columns=KEYS)


def slices(times, starts, window_s=60):
    """Positional [lo, hi) bounds of each window in a sorted time array."""
    times = np.asarray(times, dtype=float)
    return list(zip(np.searchsorted(times, starts, "left"),
                    np.searchsorted(times, np.asarray(starts) + window_s, "left")))
