"""The v1 benchmark: 40 incidents, 5 seeds per failure mode, 10 held out.

The holdout is fixed, not random: seed 4 of every mode plus seed 3 of the two
modes with the most look-alike symptoms. Tune prompts, library weights and the
scorer on the train split only; report holdout numbers untouched.
"""

from __future__ import annotations

from .scenarios import SCENARIOS, Scenario

N_SEEDS = 5
HOLDOUT: set[tuple[str, int]] = {(name, 4) for name in SCENARIOS} | {("deadlock", 3), ("dead_zone", 3)}


def benchmark() -> tuple[list[Scenario], list[Scenario]]:
    """Returns (train, holdout): 30 and 10 scenarios."""
    train: list[Scenario] = []
    holdout: list[Scenario] = []
    for name, fn in SCENARIOS.items():
        for seed in range(N_SEEDS):
            (holdout if (name, seed) in HOLDOUT else train).append(fn(seed))
    return train, holdout
