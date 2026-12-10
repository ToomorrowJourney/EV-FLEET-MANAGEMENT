from __future__ import annotations

import numpy as np
import pandas as pd


def label_normal(
    df: pd.DataFrame,
    voltage_min: float,
    voltage_max: float,
    temp_min: float,
    temp_max: float,
) -> pd.DataFrame:
    out = df.copy()
    within_limits = (
        out["cell_voltage_v"].between(voltage_min, voltage_max)
        & out["cell_temperature_c"].between(temp_min, temp_max)
    )
    out["dataset_class"] = "normal"
    out["condition_type"] = "healthy"
    out["fault_type"] = "none"
    out["fault_active"] = False
    out["soh_target"] = 1.0
    out["ground_truth_basis"] = "no injected aging/fault; configured normal operation"
    out["within_configured_limits"] = within_limits
    return out


def apply_controlled_aging(
    baseline: pd.DataFrame,
    soh_target: float,
    extra_resistance_ohm: float,
) -> pd.DataFrame:
    """Apply a transparent aging phenotype to PyBaMM baseline output.

    This does NOT claim to simulate every electrochemical degradation mechanism.
    It encodes two common observable aging effects:
      1) reduced available capacity
      2) increased series resistance and associated heating
    """
    if not 0.0 < soh_target <= 1.0:
        raise ValueError("soh_target must be in (0, 1].")

    out = baseline.copy()
    dt = np.diff(out["time_s"], prepend=out["time_s"].iloc[0])
    discharge_current = np.clip(out["current_a"].to_numpy(), 0, None)
    used_ah = np.cumsum(discharge_current * dt / 3600.0)

    fresh_capacity = float(out["nominal_capacity_ah"].iloc[0])
    aged_capacity = fresh_capacity * soh_target

    # Added ohmic sag. Sign convention: positive current discharges the cell.
    out["cell_voltage_v"] = (
        out["cell_voltage_v"] - out["current_a"] * extra_resistance_ohm
    )
    out["pack_voltage_v"] = out["cell_voltage_v"] * out["series_cells"]

    # Simple additional lumped heating signature due to resistance growth.
    extra_heat_w = (out["current_a"].to_numpy() ** 2) * extra_resistance_ohm
    thermal_gain_c_per_w = 0.06
    out["cell_temperature_c"] += thermal_gain_c_per_w * extra_heat_w

    out["available_capacity_ah"] = aged_capacity
    out["soc_estimate"] = np.clip(1.0 - used_ah / aged_capacity, 0.0, 1.0)
    out["soh_target"] = soh_target
    out["extra_resistance_ohm"] = extra_resistance_ohm
    out["dataset_class"] = "normal" if soh_target >= 0.95 else "aging"
    out["condition_type"] = "healthy" if soh_target >= 0.95 else "naturally_aged_proxy"
    out["fault_type"] = "none"
    out["fault_active"] = False
    out["ground_truth_basis"] = (
        "controlled capacity-loss and resistance-growth scenario"
    )
    return out


def _fault_window(df: pd.DataFrame, start_fraction: float, end_fraction: float) -> np.ndarray:
    t0 = float(df["time_s"].min())
    t1 = float(df["time_s"].max())
    start = t0 + start_fraction * (t1 - t0)
    end = t0 + end_fraction * (t1 - t0)
    return df["time_s"].between(start, end).to_numpy()


def inject_fault(
    baseline: pd.DataFrame,
    fault_type: str,
    start_fraction: float,
    end_fraction: float,
    soft_short_resistance_ohm: float,
    cooling_failure_delta_c: float,
    voltage_sensor_drift_v: float,
    temperature_sensor_drift_c: float,
    current_surge_multiplier: float,
) -> pd.DataFrame:
    out = baseline.copy()
    mask = _fault_window(out, start_fraction, end_fraction)
    out["fault_active"] = mask
    out["fault_type"] = fault_type
    out["dataset_class"] = "fault"
    out["condition_type"] = "hardware_or_sensor_fault_proxy"
    out["soh_target"] = 1.0
    out["ground_truth_basis"] = f"deterministic injected fault: {fault_type}"

    if fault_type == "soft_short_proxy":
        # Approximate a parasitic branch using V/R. This is a telemetry proxy,
        # not a validated internal-short electrochemical submodel.
        parasitic_a = np.zeros(len(out))
        parasitic_a[mask] = (
            out.loc[mask, "cell_voltage_v"].to_numpy() / soft_short_resistance_ohm
        )
        out["parasitic_current_a"] = parasitic_a
        out.loc[mask, "current_a"] += parasitic_a[mask]
        out.loc[mask, "cell_voltage_v"] -= (
            parasitic_a[mask] * 0.012
        )
        out.loc[mask, "cell_temperature_c"] += (
            parasitic_a[mask] ** 2 * soft_short_resistance_ohm * 0.004
        )

    elif fault_type == "cooling_failure_proxy":
        ramp = np.linspace(0.0, cooling_failure_delta_c, int(mask.sum()))
        out.loc[mask, "cell_temperature_c"] += ramp

    elif fault_type == "voltage_sensor_drift":
        out.loc[mask, "cell_voltage_v"] += voltage_sensor_drift_v

    elif fault_type == "temperature_sensor_drift":
        out.loc[mask, "cell_temperature_c"] += temperature_sensor_drift_c

    elif fault_type == "sensor_dropout":
        indices = np.where(mask)[0][::5]
        out.loc[indices, ["cell_voltage_v", "cell_temperature_c"]] = np.nan

    elif fault_type == "current_surge":
        out.loc[mask, "current_a"] *= current_surge_multiplier
        out.loc[mask, "cell_voltage_v"] -= (
            np.abs(out.loc[mask, "current_a"]) * 0.006
        )
        out.loc[mask, "cell_temperature_c"] += (
            out.loc[mask, "current_a"].to_numpy() ** 2 * 0.0015
        )

    else:
        raise ValueError(f"Unsupported fault type: {fault_type}")

    out["pack_voltage_v"] = out["cell_voltage_v"] * out["series_cells"]
    return out
