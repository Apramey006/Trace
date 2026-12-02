"""Merge consecutive flagged windows of one entity into incidents."""
import numpy as np
import pandas as pd

INCIDENT_COLUMNS = ["episode_id", "entity_type", "entity_id", "start_s", "first_end_s",
                    "end_s", "window_ids", "rows"]


def incident_starts(flags, episode, entity, window_start, stride_s=15):
    """True where a flagged row opens an incident. Rows sorted by episode, entity, time."""
    flags = np.asarray(flags, dtype=bool)
    if not len(flags):
        return flags
    episode, entity, t = map(np.asarray, (episode, entity, window_start))
    joined = np.zeros(len(flags), dtype=bool)
    joined[1:] = (flags[:-1] & (episode[1:] == episode[:-1]) & (entity[1:] == entity[:-1])
                  & (t[1:] - t[:-1] <= stride_s))
    return flags & ~joined


def find_incidents(table, flags, stride_s=15) -> pd.DataFrame:
    """`first_end_s` (end of the first flagged window) is when the alert can first
    be raised; `rows` are index labels into `table`."""
    t = table.assign(_flag=np.asarray(flags, dtype=bool)).sort_values(
        ["episode_id", "entity_id", "window_start"], kind="stable")
    opens = incident_starts(t["_flag"], t["episode_id"], t["entity_id"],
                            t["window_start"], stride_s)
    number = pd.Series(np.cumsum(opens), index=t.index)[t["_flag"]]
    rows = []
    for _, g in t[t["_flag"]].groupby(number, sort=True):
        first, last = g.iloc[0], g.iloc[-1]
        rows.append((first["episode_id"], first["entity_type"], first["entity_id"],
                     first["window_start"], first["window_end"], last["window_end"],
                     g["window_id"].tolist(), g.index.tolist()))
    return pd.DataFrame(rows, columns=INCIDENT_COLUMNS)
