from __future__ import annotations

import numpy as np
import pandas as pd


def _smooth(x: np.ndarray, window: int = 7) -> np.ndarray:
    if window <= 1:
        return x
    kernel = np.ones(window) / window
    return np.convolve(x, kernel, mode="same")


def build_drive_profile(
    scenario: str,
    duration_s: int,
    sample_period_s: int,
    nominal_capacity_ah: float,
    seed: int,
) -> pd.DataFrame:
    """Create deterministic current profiles.

    PyBaMM convention is used:
      positive current = discharge
      negative current = charge / regenerative braking
    """
    rng = np.random.default_rng(seed)
    time_s = np.arange(0, duration_s + sample_period_s, sample_period_s, dtype=float)
    n = len(time_s)

    if scenario == "city_drive":
        base = 0.30 * nominal_capacity_ah
        current = base + rng.normal(0, 0.10 * nominal_capacity_ah, n)
        # stop-and-go pulses
        for start in range(30, duration_s, 90):
            idx = (time_s >= start) & (time_s < start + 12)
            current[idx] += 0.65 * nominal_capacity_ah
        # short regenerative braking pulses
        for start in range(65, duration_s, 110):
            idx = (time_s >= start) & (time_s < start + 6)
            current[idx] = -0.35 * nominal_capacity_ah

    elif scenario == "rapid_acceleration":
        current = np.full(n, 0.18 * nominal_capacity_ah)
        for start in range(20, duration_s, 75):
            idx = (time_s >= start) & (time_s < start + 8)
            current[idx] = 2.0 * nominal_capacity_ah
        current += rng.normal(0, 0.04 * nominal_capacity_ah, n)

    elif scenario == "regenerative_braking":
        current = np.full(n, 0.40 * nominal_capacity_ah)
        for start in range(40, duration_s, 80):
            idx = (time_s >= start) & (time_s < start + 10)
            current[idx] = -0.8 * nominal_capacity_ah
        current += rng.normal(0, 0.03 * nominal_capacity_ah, n)

    else:
        raise ValueError(f"Unsupported drive scenario: {scenario}")

    current = _smooth(current, window=5)
    return pd.DataFrame({"time_s": time_s, "current_command_a": current})
