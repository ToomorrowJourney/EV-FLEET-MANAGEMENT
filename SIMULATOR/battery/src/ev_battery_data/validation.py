from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def validate_normal(df: pd.DataFrame) -> dict[str, Any]:
    return {
        "rows": int(len(df)),
        "all_class_normal": bool((df["dataset_class"] == "normal").all()),
        "no_fault_active": bool((~df["fault_active"]).all()),
        "fraction_within_configured_limits": float(
            df["within_configured_limits"].mean()
        ),
        "missing_fraction": float(df.isna().mean().mean()),
    }


def validate_aging(df: pd.DataFrame) -> dict[str, Any]:
    grouped = []
    for soh, group in df.groupby("soh_target"):
        grouped.append(
            {
                "soh_target": float(soh),
                "rows": int(len(group)),
                "mean_voltage_v": float(group["cell_voltage_v"].mean()),
                "mean_temperature_c": float(group["cell_temperature_c"].mean()),
                "available_capacity_ah": float(group["available_capacity_ah"].iloc[0]),
                "extra_resistance_ohm": float(group["extra_resistance_ohm"].iloc[0]),
            }
        )
    return {
        "rows": int(len(df)),
        "scenario_summaries": grouped,
        "all_labels_consistent": bool(
            (
                ((df["soh_target"] >= 0.95) & (df["dataset_class"] == "normal"))
                | ((df["soh_target"] < 0.95) & (df["dataset_class"] == "aging"))
            ).all()
        ),
    }


def validate_faults(df: pd.DataFrame) -> dict[str, Any]:
    summaries = []
    for fault, group in df.groupby("fault_type"):
        active = group[group["fault_active"]]
        inactive = group[~group["fault_active"]]
        summaries.append(
            {
                "fault_type": fault,
                "rows": int(len(group)),
                "active_rows": int(len(active)),
                "mean_voltage_active_v": float(active["cell_voltage_v"].mean()),
                "mean_voltage_inactive_v": float(inactive["cell_voltage_v"].mean()),
                "mean_temperature_active_c": float(active["cell_temperature_c"].mean()),
                "mean_temperature_inactive_c": float(inactive["cell_temperature_c"].mean()),
                "missing_active_fraction": float(active.isna().mean().mean()),
            }
        )
    return {
        "rows": int(len(df)),
        "all_class_fault": bool((df["dataset_class"] == "fault").all()),
        "every_scenario_has_active_window": bool(
            df.groupby(["vehicle_id", "drive_scenario", "fault_type"])["fault_active"]
            .any()
            .all()
        ),
        "scenario_summaries": summaries,
    }
