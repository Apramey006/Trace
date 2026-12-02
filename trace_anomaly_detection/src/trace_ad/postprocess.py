"""Causal post-processing of window scores into alert flags. Uses no labels.

Per (episode, entity), in window order:
1. smooth: mean score of the last `smooth` windows,
2. fire:   flag when at least `k` of the last `n` smoothed scores are > threshold,
3. hold:   keep the flag on for `hold` more windows after the last firing one.

Every step looks only at the current and earlier windows, so a flag at window i
never depends on later data.
"""
import numpy as np

NONE = {"smooth": 1, "k": 1, "n": 1, "hold": 0}
SORT = ["episode_id", "entity_id", "window_start"]


class Grouped:
    """A table's rows in (episode, entity, window) order, with run helpers."""

    def __init__(self, table):
        self.order = (table[SORT].reset_index(drop=True)
                      .sort_values(SORT, kind="stable").index.to_numpy())
        self.ep = table["episode_id"].to_numpy()[self.order]
        self.entity = table["entity_id"].to_numpy()[self.order]
        self.start = table["window_start"].to_numpy(dtype=float)[self.order]
        first = np.r_[True, (self.ep[1:] != self.ep[:-1]) | (self.entity[1:] != self.entity[:-1])]
        idx = np.arange(len(self.ep))
        self.base = np.maximum.accumulate(np.where(first, idx, 0))
        self.pos = idx - self.base

    def sorted(self, values):
        return np.asarray(values)[self.order]

    def unsort(self, values):
        out = np.empty_like(values)
        out[self.order] = values
        return out

    def rolling_sum(self, x, n):
        """Sum of the last n values within each group (fewer at the group start)."""
        cs = np.cumsum(x, dtype=float)
        before = np.where(self.base > 0, cs[np.maximum(self.base - 1, 0)], 0.0)
        lag = np.where(self.pos >= n, cs[np.maximum(np.arange(len(x)) - n, 0)], before)
        return cs - lag

    def runs(self, flags):
        """(first row, last row) of each run of flagged windows, sorted order."""
        prev = np.r_[False, flags[:-1]] & (self.pos > 0)
        nxt = np.r_[flags[1:], False] & np.r_[self.pos[1:] > 0, False]
        return np.flatnonzero(flags & ~prev), np.flatnonzero(flags & ~nxt)


def smooth(g, scores, k):
    if k <= 1:
        return np.asarray(scores, dtype=float)
    return g.rolling_sum(scores, k) / np.minimum(g.pos + 1, k)


def fire(g, above, k=1, n=1, hold=0):
    f = g.rolling_sum(above, n) >= k if n > 1 else np.asarray(above, dtype=bool)
    if hold:
        f = g.rolling_sum(f, hold + 1) > 0
    return f


def flags_sorted(g, scores_sorted, threshold, post):
    """Flags in g's sorted order."""
    post = {**NONE, **(post or {})}
    sm = smooth(g, scores_sorted, post["smooth"])
    return fire(g, sm > threshold, post["k"], post["n"], post["hold"])


def apply(table, scores, threshold, post=None):
    """Alert flags in the table's own row order."""
    g = Grouped(table)
    return g.unsort(flags_sorted(g, g.sorted(scores), threshold, post))
