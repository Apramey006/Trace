"""Feature tables. This package does no file access: it only receives streams
already loaded by trace_ad.io, plus the episode duration."""
from . import agv, fleet, picker
from .common import agv_samples

BUILDERS = {"fleet": fleet, "agv": agv, "picker": picker}
FEATURES = {name: mod.FEATURES for name, mod in BUILDERS.items()}
BASE = {name: mod.BASE for name, mod in BUILDERS.items()}  # v2 (batch_002) feature lists
NULLABLE = {name: mod.NULLABLE for name, mod in BUILDERS.items()}


def build_episode(obs, episode_id, split, duration_s, window_s=60, stride_s=15) -> dict:
    args = (obs, episode_id, split, duration_s, window_s, stride_s)
    samples = agv_samples(obs)
    return {"fleet": fleet.build(*args, samples=samples),
            "agv": agv.build(*args, samples=samples),
            "picker": picker.build(*args)}
