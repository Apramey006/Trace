"""All episodes -> labels/{fleet,agv,picker}.parquet, plus the episode-level fault
and confounder tables that evaluation needs."""
from concurrent.futures import ProcessPoolExecutor
from functools import partial

import pandas as pd

from trace_ad import io
from trace_ad.labels import label_episode
from trace_ad.settings import load_settings
from trace_ad.windows import ENTITIES, KEYS


def label_one(job, cfg):
    split, episode = job
    meta = io.load_meta(cfg["DATA_ROOT"], episode)
    return label_episode(cfg["DATA_ROOT"], episode, split, meta.duration_s,
                         cfg["window_s"], cfg["stride_s"])


def main():
    cfg = load_settings()
    splits = io.load_splits(cfg["DATA_ROOT"])
    jobs = sorted(((s, e) for s, eps in splits.items() for e in eps), key=lambda j: j[1])
    with ProcessPoolExecutor() as pool:
        results = list(pool.map(partial(label_one, cfg=cfg), jobs, chunksize=4))
    out = cfg["dirs"]["labels"]
    out.mkdir(parents=True, exist_ok=True)
    tables = {k: pd.concat([r[k] for r in results], ignore_index=True) for k in results[0]}

    # Acceptance checks: pass/fail only, so nothing about test leaks to the console.
    for kind in ENTITIES:
        features = pd.read_parquet(cfg["dirs"]["features"] / f"{kind}.parquet", columns=KEYS)
        pd.testing.assert_frame_equal(features, tables[kind][KEYS])
    positives = (pd.concat([tables[k][["episode_id", "is_anomaly"]] for k in ENTITIES])
                 .groupby("episode_id")["is_anomaly"].sum())
    is_fault = tables["events"].set_index("episode_id")["kind"] != "normal"
    ok = bool(((positives > 0) == is_fault).all())
    print("keys match features: PASS")
    print("every fault episode has positives, every normal episode has none:",
          "PASS" if ok else "FAIL")
    if not ok:
        raise SystemExit(1)
    for name, table in tables.items():
        table.to_parquet(out / f"{name}.parquet", index=False)


if __name__ == "__main__":
    main()
