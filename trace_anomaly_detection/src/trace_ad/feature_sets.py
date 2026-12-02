"""Named IF input sets. Each is a list of feature lists: one IF per list, and an
entity's score is the max of their normalised scores. config.yaml refers to
these names; features constant in train are dropped when a model is fit."""
from .features import agv, fleet, picker

CYCLE = ["cycle_seconds", "max_cycle_size"]
_FLEET_V2 = [f for f in fleet.BASE if f not in CYCLE]
_PICKER_GRASP = ["success_rate_last10", "fails_last_5min", "fail_streak", "success_rate",
                 "n_seal_failed", "n_retry_samples", "max_attempt_number"]
_PICKER_PRESSURE = ["min_p_last5_mean", "seal_time_last5_mean", "mean_pressure_kpa",
                    "min_pressure_kpa", "frac_seal_true", "mean_torque_in_grasp",
                    "mean_force_n"]
_PICKER_NO_NETWORK = [f for f in picker.FEATURES if f not in picker.NETWORK]


def _unique(*lists):
    return list(dict.fromkeys(f for lst in lists for f in lst))


SETS = {
    "fleet": {
        # v2 fleet IF inputs (comparison only in v2).
        "v2": [_FLEET_V2],
        # Earlier all-IF recipe (comparison baseline).
        "b002_f1": [_unique(_FLEET_V2, fleet.BLOCKING, fleet.FLOW)],
        # + loop features, usable now that train has harmless loops.
        "f1_loop": [_unique(_FLEET_V2, fleet.BLOCKING, fleet.FLOW, CYCLE, fleet.LOOP)],
        "loop_blocking": [_unique(CYCLE, fleet.LOOP, fleet.BLOCKING)],
        "loop_blocking|flow": [_unique(CYCLE, fleet.LOOP, fleet.BLOCKING), fleet.FLOW],
        "all": [fleet.FEATURES],
    },
    "agv": {
        "v2": [[f for f in agv.BASE if f != "in_cycle_seconds"]],
        "all": [agv.FEATURES],
    },
    "picker": {
        "v2": [picker.BASE],
        # Earlier all-IF recipe; the current picker detector uses it.
        "b002_p2": [_unique(_PICKER_GRASP, _PICKER_PRESSURE)],
        "p2_history": [_unique(_PICKER_GRASP, _PICKER_PRESSURE, picker.HISTORY)],
        "grasp|pressure": [_PICKER_GRASP, _PICKER_PRESSURE],
        "no_network": [_PICKER_NO_NETWORK],
        "all": [picker.FEATURES],
    },
}


def resolve(kind, name):
    if name not in SETS[kind]:
        raise ValueError(f"unknown feature set {kind}/{name}")
    return [list(s) for s in SETS[kind][name]]
