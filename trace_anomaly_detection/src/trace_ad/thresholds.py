"""Threshold selection. Callers pass validation data only.

A window is flagged when score > threshold (strictly).
"""
import numpy as np
from sklearn.metrics import precision_recall_curve

from .incidents import incident_starts


def false_alarm_threshold(table, scores, hours, max_per_hour, stride_s=15):
    """Lower the threshold from the top and stop before the first budget breach.

    Merging makes alert counts non-monotonic: low enough, neighbouring incidents
    fuse and the count falls again. Taking the lowest passing threshold could
    pick that degenerate region, so the search never goes past a breach.
    `table` and `scores` cover normal episodes only. Returns (threshold, alerts/h).
    """
    t = table.assign(_score=np.asarray(scores)).sort_values(
        ["episode_id", "entity_id", "window_start"], kind="stable")
    s = t["_score"].to_numpy()
    keys = [t[c].to_numpy() for c in ("episode_id", "entity_id", "window_start")]
    best, best_rate = float(s.max()), 0.0
    for candidate in np.unique(s)[::-1]:
        rate = incident_starts(s > candidate, *keys, stride_s).sum() / hours
        if rate > max_per_hour:
            break
        best, best_rate = float(candidate), float(rate)
    return best, best_rate


def best_f1_threshold(y, scores) -> float:
    precision, recall, cut = precision_recall_curve(y, scores)
    f1 = 2 * precision * recall / np.maximum(precision + recall, 1e-12)
    # sklearn flags score >= cut; step down one float to match our strict >.
    return float(np.nextafter(cut[int(np.argmax(f1[:-1]))], -np.inf))


def choose_r1(sweep, max_per_hour):
    """Most detections within budget, then lowest median latency, then the
    stricter (larger) threshold, then the larger minimum loop size.
    Returns (cycle_seconds, min_cycle_size)."""
    ok = sweep[sweep["false alarms/h"] <= max_per_hour]
    if ok.empty:
        raise ValueError("no R1 candidate is within the false-alarm budget")
    if "min size" not in ok:
        ok = ok.assign(**{"min size": 3})
    ranked = ok.sort_values(["detected", "latency median", "threshold", "min size"],
                            ascending=[False, True, False, False], kind="stable")
    return int(ranked.iloc[0]["threshold"]), int(ranked.iloc[0]["min size"])


# --- All-IF thresholds: a false-alarm budget on post-processed flags ---------
# Unlike false_alarm_threshold (normal episodes only), these count false alarms
# over every validation hour outside the entity's own fault (+ 1 window), so
# alerts in fault episodes away from the fault count too.

FAULT_OF = {"fleet": "deadlock", "agv": "deadlock", "picker": "vacuum_leak"}


def off_fault_hours(events, kind, window_s=60) -> float:
    faults = events[events["kind"] == FAULT_OF[kind]]
    return (events["duration_s"].sum() - (faults["end_s"] - faults["t0"] + window_s).sum()) / 3600


def fault_bounds(g, events, kind):
    """Per sorted row: (t0, end) of the fault this row's entity can detect, else NaN."""
    ev = events.set_index("episode_id")
    t0, t1 = np.full(len(g.ep), np.nan), np.full(len(g.ep), np.nan)
    for i, (e, ent) in enumerate(zip(g.ep, g.entity)):
        if e in ev.index and ev.at[e, "kind"] == FAULT_OF[kind] and (
                kind != "agv" or ent in ev.at[e, "entities"]):
            t0[i], t1[i] = ev.at[e, "t0"], ev.at[e, "end_s"]
    return t0, t1


def classify_runs(g, flags, t0, t1, window_s=60):
    """Per incident (run of flags): (first row, detects?, already active?)."""
    first, last = g.runs(flags)
    fe, end = g.start[first] + window_s, g.start[last] + window_s
    a, b = t0[first], t1[first]
    detects = (a < fe) & (fe < b + window_s)
    active = (fe <= a) & (a < end)
    return first, detects, active


def budget_thresholds(g, scores_sorted, t0, t1, hours, post, budgets, window_s=60):
    """Per budget: scan candidate thresholds from the top, stopping before the
    first budget breach (as false_alarm_threshold does). Inputs in g's order."""
    from .postprocess import fire, smooth
    post = {"smooth": 1, "k": 1, "n": 1, "hold": 0, **post}
    sm = smooth(g, scores_sorted, post["smooth"])
    cands = np.unique(np.quantile(sm, np.linspace(0.85, 1.0, 301)))[::-1]
    best, alive = {b: float(cands[0]) for b in budgets}, set(budgets)
    for c in cands:
        f = fire(g, sm > c, post["k"], post["n"], post["hold"])
        _, det, act = classify_runs(g, f, t0, t1, window_s)
        rate = (~det & ~act).sum() / hours
        for b in list(alive):
            if rate > b:
                alive.discard(b)
            else:
                best[b] = float(c)
        if not alive:
            break
    return best


def episode_folds(events, n_folds=5) -> dict:
    """episode -> fold, stratified by kind, deterministic."""
    out = {}
    for _, grp in events.sort_values("episode_id").groupby("kind"):
        for i, e in enumerate(grp["episode_id"]):
            out[e] = i % n_folds
    return out


def cross_validated_flags(table, scores, events, kind, post, budgets, n_folds=5,
                          window_s=60):
    """Flags (sorted order) per budget, each fold thresholded on the others,
    plus the Grouped view and fault bounds used to score them."""
    from .postprocess import Grouped, flags_sorted
    g = Grouped(table)
    s = g.sorted(scores)
    t0, t1 = fault_bounds(g, events, kind)
    fold_of = episode_folds(events, n_folds)
    fold = np.array([fold_of[e] for e in g.ep])
    out = {b: np.zeros(len(s), bool) for b in budgets}
    for f in range(n_folds):
        tr, te = fold != f, fold == f
        gtr, gte = _subset(g, tr), _subset(g, te)
        ev_tr = events[events["episode_id"].map(fold_of) != f]
        thr = budget_thresholds(gtr, s[tr], t0[tr], t1[tr], off_fault_hours(ev_tr, kind,
                                window_s), post, budgets, window_s)
        for b in budgets:
            out[b][te] = flags_sorted(gte, s[te], thr[b], post)
    return out, g, (t0, t1)


def _subset(g, mask):
    """Grouped view of a subset of whole groups (rows stay in order)."""
    from .postprocess import Grouped
    sub = object.__new__(Grouped)
    sub.order = None
    sub.ep, sub.entity, sub.start = g.ep[mask], g.entity[mask], g.start[mask]
    first = np.r_[True, (sub.ep[1:] != sub.ep[:-1]) | (sub.entity[1:] != sub.entity[:-1])]
    idx = np.arange(len(sub.ep))
    sub.base = np.maximum.accumulate(np.where(first, idx, 0))
    sub.pos = idx - sub.base
    return sub
