from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class SimulationConfig:
    model_type: str
    parameter_set: str
    thermal: str
    thermal_parameter_fallback: str | None
    sample_period_s: int
    duration_s: int
    initial_soc: float
    series_cells: int
    parallel_cells: int


def _require_pybamm() -> Any:
    try:
        import pybamm
    except ImportError as exc:
        raise RuntimeError(
            "PyBaMM is not installed. Run: pip install -r requirements.txt"
        ) from exc
    return pybamm


def _merge_missing_parameters(
    pybamm: Any,
    primary_name: str,
    fallback_name: str | None,
) -> tuple[Any, list[str]]:
    """Load the primary parameter set and fill only absent keys from a donor.

    This is needed because Prada2013 is an LFP electrochemical set but may omit
    geometry/thermal properties required by recent lumped-thermal models.

    Existing Prada2013 values are NEVER overwritten.
    """
    primary = pybamm.ParameterValues(primary_name)
    added: list[str] = []

    if not fallback_name:
        return primary, added

    fallback = pybamm.ParameterValues(fallback_name)
    for key, value in fallback.items():
        try:
            primary[key]
        except KeyError:
            primary.update(
                {key: value},
                check_already_exists=False,
            )
            added.append(key)

    return primary, sorted(added)


def _extract_first(solution: Any, names: list[str]) -> np.ndarray:
    last_error: Exception | None = None
    for name in names:
        try:
            return np.asarray(solution[name].entries, dtype=float).reshape(-1)
        except Exception as exc:
            last_error = exc
    raise KeyError(f"None of these PyBaMM variables were found: {names}") from last_error


def run_pybamm_baseline(
    profile: pd.DataFrame,
    cfg: SimulationConfig,
    vehicle_id: str,
    scenario: str,
    seed: int,
) -> pd.DataFrame:
    pybamm = _require_pybamm()

    options = {"thermal": cfg.thermal}
    model_type = cfg.model_type.upper()
    if model_type == "SPME":
        model = pybamm.lithium_ion.SPMe(options=options)
    elif model_type == "DFN":
        model = pybamm.lithium_ion.DFN(options=options)
    elif model_type == "SPM":
        model = pybamm.lithium_ion.SPM(options=options)
    else:
        raise ValueError(f"Unsupported model type: {cfg.model_type}")

    parameter_values, fallback_keys = _merge_missing_parameters(
        pybamm=pybamm,
        primary_name=cfg.parameter_set,
        fallback_name=cfg.thermal_parameter_fallback,
    )
    nominal_capacity_ah = float(parameter_values["Nominal cell capacity [A.h]"])

    time_s = profile["time_s"].to_numpy(dtype=float)
    current_a = profile["current_command_a"].to_numpy(dtype=float)

    current_function = pybamm.Interpolant(time_s, current_a, pybamm.t)
    parameter_values.update({"Current function [A]": current_function})

    simulation = pybamm.Simulation(
        model=model,
        parameter_values=parameter_values,
    )
    solution = simulation.solve(t_eval=time_s, initial_soc=cfg.initial_soc)

    time_out = _extract_first(solution, ["Time [s]"])
    voltage_v = _extract_first(solution, ["Terminal voltage [V]", "Voltage [V]"])
    current_out_a = _extract_first(solution, ["Current [A]"])
    temp_k = _extract_first(
        solution,
        [
            "Volume-averaged cell temperature [K]",
            "X-averaged cell temperature [K]",
            "Cell temperature [K]",
        ],
    )
    discharge_capacity_ah = _extract_first(solution, ["Discharge capacity [A.h]"])

    command_interp = np.interp(time_out, time_s, current_a)

    df = pd.DataFrame(
        {
            "time_s": time_out,
            "vehicle_id": vehicle_id,
            "drive_scenario": scenario,
            "model_type": cfg.model_type,
            "parameter_set": cfg.parameter_set,
            "thermal_parameter_fallback": (
                cfg.thermal_parameter_fallback or "none"
            ),
            "fallback_parameter_count": len(fallback_keys),
            "seed": seed,
            "current_command_a": command_interp,
            "current_a": current_out_a,
            "cell_voltage_v": voltage_v,
            "pack_voltage_v": voltage_v * cfg.series_cells,
            "cell_temperature_c": temp_k - 273.15,
            "discharge_capacity_ah": discharge_capacity_ah,
            "nominal_capacity_ah": nominal_capacity_ah,
            "series_cells": cfg.series_cells,
            "parallel_cells": cfg.parallel_cells,
        }
    )

    net_discharged_ah = np.maximum(df["discharge_capacity_ah"].to_numpy(), 0)
    df["soc_estimate"] = np.clip(
        cfg.initial_soc - net_discharged_ah / nominal_capacity_ah, 0.0, 1.0
    )
    df.attrs["fallback_parameters"] = fallback_keys
    df.attrs["solver"] = type(simulation.solver).__name__
    df.attrs["termination"] = str(solution.termination)
    return df
