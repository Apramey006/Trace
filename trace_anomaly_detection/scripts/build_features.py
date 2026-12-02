"""All episodes -> features/{fleet,agv,picker}.parquet (parallel by episode)."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial

import pandas as pd

from trace_ad import io
from trace_ad.features import BUILDERS, build_episode
from trace_ad.settings import load_settings
from trace_ad.windows import n_windows


def build_one(job, cfg):
    split, episode = job
    root = cfg["DATA_ROOT"]
    meta = io.load_meta(root, episode)
    tables = build_episode(io.load_observations(root, episode), episode, split,
                           meta.duration_s, cfg["window_s"], cfg["stride_s"])
    n = n_windows(meta.duration_s, cfg["window_s"], cfg["stride_s"])
    if sum(map(len, tables.values())) != n * 7:
        raise RuntimeError(f"{episode}: unexpected row count")
    return tables


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=None)
    args = parser.parse_args()
    cfg = load_settings()
    splits = io.load_splits(cfg["DATA_ROOT"])
    jobs = sorted(((s, e) for s, eps in splits.items() for e in eps), key=lambda j: j[1])
    with ProcessPoolExecutor(args.workers) as pool:  # map() preserves job order
        results = list(pool.map(partial(build_one, cfg=cfg), jobs))
    out = cfg["dirs"]["features"]
    out.mkdir(parents=True, exist_ok=True)
    total = 0
    for kind in BUILDERS:
        table = pd.concat([r[kind] for r in results], ignore_index=True)
        table.to_parquet(out / f"{kind}.parquet", index=False)
        print(f"{kind}: {len(table)} rows")
        total += len(table)
    print(f"total: {total} rows, {len(jobs)} episodes")


if __name__ == "__main__":
    main()
