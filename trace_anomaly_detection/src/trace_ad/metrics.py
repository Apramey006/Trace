"""Window-level, event-level and false-alarm metrics."""
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

from .labels import overlap


def eval_rows(labels, fault_type=None):
    """Unmasked rows. With a fault type, the other fault's positives are dropped."""
    keep = ~labels["mask"]
    if fault_type:
        keep &= (labels["is_anomaly"] == 0) | (labels["fault_type"] == fault_type)
    return keep.to_numpy()


def window_metrics(y, flags, score=None) -> dict:
    y, flags = np.asarray(y, dtype=int), np.asarray(flags, dtype=bool)
    tp = int((flags & (y == 1)).sum())
    precision = tp / flags.sum() if flags.any() else np.nan
    recall = tp / y.sum() if y.any() else np.nan
    f1 = 2 * tp / (flags.sum() + y.sum()) if flags.any() or y.any() else np.nan
    has_auc = score is not None and 0 < y.sum() < len(y)
    return {"pos": int(y.sum()), "n": len(y),
            "PR-AUC": average_precision_score(y, score) if has_auc else np.nan,
            "ROC-AUC": roc_auc_score(y, score) if has_auc else np.nan,
            "precision": precision, "recall": recall, "F1": f1}


def classify_incident(first_end, end, t0, t1, window_s=60) -> str:
    """Relation of one incident to a fault [t0, t1).

    detects:        t0 < first_end < t1 + window_s, i.e. the first flagged window
                    overlaps the fault
    already_active: raised at or before t0 and still flagged afterwards
    """
    if t0 < first_end < t1 + window_s:
        return "detects"
    if first_end <= t0 < end:
        return "already_active"
    return "unrelated"


def event_results(incidents, events, entity_type=None, window_s=60) -> pd.DataFrame:
    """One row per fault that has a matching entity of `entity_type` (None = any)."""
    rows = []
    by_episode = dict(tuple(incidents.groupby("episode_id"))) if len(incidents) else {}
    for ev in events[events["kind"] != "normal"].itertuples():
        targets = {e for e in ev.entities
                   if entity_type is None or e.split("_")[0] == entity_type}
        if not targets:
            continue
        found, pre = [], False
        mine = by_episode.get(ev.episode_id)
        if mine is not None:
            for inc in mine[mine["entity_id"].isin(targets)].itertuples():
                kind = classify_incident(inc.first_end_s, inc.end_s, ev.t0, ev.end_s, window_s)
                pre |= kind == "already_active"
                if kind == "detects":
                    found.append(inc)
        first = min(found, key=lambda i: (i.first_end_s, i.entity_id), default=None)
        frac = (overlap(first.start_s, first.first_end_s, ev.t0, ev.end_s) / window_s
                if first else np.nan)
        rows.append({"episode_id": ev.episode_id, "fault_type": ev.kind,
                     "severity": ev.severity, "duration_s": ev.end_s - ev.t0,
                     "detected": first is not None, "already_active": pre,
                     "first_end_s": first.first_end_s if first else np.nan,
                     "latency_s": first.first_end_s - ev.t0 if first else np.nan,
                     "first_overlap": frac})
    return pd.DataFrame(rows, columns=[
        "episode_id", "fault_type", "severity", "duration_s", "detected", "already_active",
        "first_end_s", "latency_s", "first_overlap"])


def event_summary(results, first_failure=None) -> dict:
    """`first_failure`: episode -> time of the first failed grasp in the fault."""
    n, hit = len(results), results[results["detected"]]
    out = {"faults": n, "detected": len(hit), "rate": len(hit) / n if n else np.nan,
           "already active": int(results["already_active"].sum()),
           "<50% first overlap": int((hit["first_overlap"] < 0.5).sum()),
           "latency median": hit["latency_s"].median(),
           "latency p90": hit["latency_s"].quantile(0.9)}
    if first_failure is not None:
        since = hit["first_end_s"] - hit["episode_id"].map(first_failure).astype(float)
        out["from 1st failed grasp median"] = since.median()
        out["from 1st failed grasp p90"] = since.quantile(0.9)
    return out


def normal_hours(events) -> float:
    return events.loc[events["kind"] == "normal", "duration_s"].sum() / 3600


def false_alarms(incidents, events):
    normal = set(events.loc[events["kind"] == "normal", "episode_id"])
    return incidents[incidents["episode_id"].isin(normal)]


def confounder_breakdown(incidents, labels, events) -> pd.DataFrame:
    """False alarms by confounder type vs how often windows overlap it anyway.

    Uses the window that triggered the alert: it is as long as the background
    windows, whereas a merged incident is longer and overlaps more by chance.
    """
    normal = set(events.loc[events["kind"] == "normal", "episode_id"])
    background = labels[labels["episode_id"].isin(normal)]["confounders"].map(set)
    alarms = false_alarms(incidents, events)
    triggers = [set(labels.loc[rows[0], "confounders"]) for rows in alarms["rows"]]
    hours = normal_hours(events)
    rows = []
    for name in sorted(set().union(*background)) + ["none"]:
        def hit(s):
            return not s if name == "none" else name in s
        k = sum(map(hit, triggers))
        rows.append({"confounder": name, "alerts": k, "alerts/h": k / hours,
                     "% of alerts": 100 * k / len(triggers) if triggers else np.nan,
                     "% of all windows": 100 * background.map(hit).mean()})
    return pd.DataFrame(rows)
