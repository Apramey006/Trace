"""Training-free rules. R1: wait-for cycle (fleet). R2: failing grasps (picker)."""
import numpy as np
import pandas as pd

RULES = {"fleet": ["R1_cycle"], "agv": [], "picker": ["R2_grasp_failure"]}


def r1(table, cycle_seconds, min_cycle_size=3):
    return (table["cycle_seconds"] >= cycle_seconds) & (table["max_cycle_size"] >= min_cycle_size)


def r2(table, max_success_rate, min_attempts=2):
    return (table["n_attempts"] >= min_attempts) & (table["success_rate"] <= max_success_rate)


def rule_hits(kind, table, params) -> pd.DataFrame:
    """One boolean column per rule that applies to this entity type."""
    hits = pd.DataFrame(index=table.index)
    if kind == "fleet":
        hits["R1_cycle"] = r1(table, params["r1_cycle_seconds"], params["r1_min_cycle_size"])
    elif kind == "picker":
        hits["R2_grasp_failure"] = r2(table, params["r2_max_success_rate"],
                                      params["r2_min_attempts"])
    return hits


def rule_score(kind, table, params):
    """Continuous version of each rule, for PR/ROC-AUC. None if no rule applies."""
    if kind == "fleet":
        return np.where(table["max_cycle_size"] >= params["r1_min_cycle_size"],
                        table["cycle_seconds"], 0.0)
    if kind == "picker":
        enough = table["n_attempts"] >= params["r2_min_attempts"]
        return np.where(enough, 1.0 - table["success_rate"].fillna(1.0), 0.0)
    return None
