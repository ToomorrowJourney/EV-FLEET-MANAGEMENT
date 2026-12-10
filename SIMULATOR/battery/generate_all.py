from __future__ import annotations

import argparse
import hashlib
from importlib.metadata import version
import json
import os
import sys
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from ev_battery_data.profiles import build_drive_profile
from ev_battery_data.simulation import SimulationConfig, run_pybamm_baseline
from ev_battery_data.transforms import (
    apply_controlled_aging,
    inject_fault,
    label_normal,
)
from ev_battery_data.validation import (
    validate_aging,
    validate_faults,
    validate_normal,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="configs/default.yaml")
    parser.add_argument("--vehicles", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs")
    return parser.parse_args()


def save_both(df: pd.DataFrame, stem: Path) -> None:
    df.to_parquet(stem.with_suffix(".parquet"), index=False)
    df.to_csv(stem.with_suffix(".csv"), index=False)


def main() -> None:
    args = parse_args()
    with open(ROOT / args.config, "r", encoding="utf-8") as f:
        cfg_raw = yaml.safe_load(f)

    model_cfg = cfg_raw["model"]
    pack_cfg = cfg_raw["pack"]
    limits = cfg_raw["limits"]
    cfg = SimulationConfig(
        model_type=model_cfg["type"],
        parameter_set=model_cfg["parameter_set"],
        thermal=model_cfg["thermal"],
        thermal_parameter_fallback=model_cfg.get("thermal_parameter_fallback"),
        sample_period_s=int(model_cfg["sample_period_s"]),
        duration_s=int(model_cfg["duration_s"]),
        initial_soc=float(model_cfg["initial_soc"]),
        series_cells=int(pack_cfg["series_cells"]),
        parallel_cells=int(pack_cfg["parallel_cells"]),
    )

    out_dir = args.output_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    scenarios = ["city_drive", "rapid_acceleration", "regenerative_braking"]
    normal_frames = []
    aging_frames = []
    fault_frames = []
    traces = []

    fault_types = [
        "soft_short_proxy",
        "cooling_failure_proxy",
        "voltage_sensor_drift",
        "temperature_sensor_drift",
        "sensor_dropout",
        "current_surge",
    ]

    for vehicle_index in range(args.vehicles):
        vehicle_id = f"EV-{vehicle_index + 1:03d}"
        for scenario_index, scenario in enumerate(scenarios):
            seed = args.seed + vehicle_index * 100 + scenario_index
            # Prada2013 nominal capacity is read inside the simulation. A provisional
            # value is used only to scale the profile before the parameter set is loaded.
            provisional_capacity_ah = 2.3
            profile = build_drive_profile(
                scenario=scenario,
                duration_s=cfg.duration_s,
                sample_period_s=cfg.sample_period_s,
                nominal_capacity_ah=provisional_capacity_ah,
                seed=seed,
            )
            baseline = run_pybamm_baseline(
                profile=profile,
                cfg=cfg,
                vehicle_id=vehicle_id,
                scenario=scenario,
                seed=seed,
            )
            traces.append({
                "trace_family_id": f"{vehicle_id}/{scenario}/{seed}",
                "vehicle_id": vehicle_id,
                "scenario": scenario,
                "seed": seed,
                "samples": len(baseline),
                "elapsed_s": float(baseline["time_s"].iloc[-1]),
                "fallback_parameters": baseline.attrs.get("fallback_parameters", []),
                "solver": baseline.attrs.get("solver"),
                "termination": baseline.attrs.get("termination"),
            })

            normal_frames.append(
                label_normal(
                    baseline,
                    voltage_min=limits["cell_voltage_min_v"],
                    voltage_max=limits["cell_voltage_max_v"],
                    temp_min=limits["cell_temperature_min_c"],
                    temp_max=limits["cell_temperature_max_c"],
                )
            )

            for aging_scenario in cfg_raw["aging"]["scenarios"]:
                aging_frames.append(
                    apply_controlled_aging(
                        baseline,
                        soh_target=float(aging_scenario["soh_target"]),
                        extra_resistance_ohm=float(
                            aging_scenario["extra_resistance_ohm"]
                        ),
                    )
                )

            fcfg = cfg_raw["faults"]
            for fault_type in fault_types:
                fault_frames.append(
                    inject_fault(
                        baseline,
                        fault_type=fault_type,
                        start_fraction=float(fcfg["start_fraction"]),
                        end_fraction=float(fcfg["end_fraction"]),
                        soft_short_resistance_ohm=float(
                            fcfg["soft_short_resistance_ohm"]
                        ),
                        cooling_failure_delta_c=float(
                            fcfg["cooling_failure_delta_c"]
                        ),
                        voltage_sensor_drift_v=float(
                            fcfg["voltage_sensor_drift_v"]
                        ),
                        temperature_sensor_drift_c=float(
                            fcfg["temperature_sensor_drift_c"]
                        ),
                        current_surge_multiplier=float(
                            fcfg["current_surge_multiplier"]
                        ),
                    )
                )

    normal = pd.concat(normal_frames, ignore_index=True)
    aging = pd.concat(aging_frames, ignore_index=True)
    faults = pd.concat(fault_frames, ignore_index=True)

    save_both(normal, out_dir / "task_1_2_normal")
    save_both(aging, out_dir / "task_1_3_aging")
    save_both(faults, out_dir / "task_1_4_faults")

    manifest = {
        "generator": "ev_battery_epic1_dataset_generator",
        "model": cfg.model_type,
        "parameter_set": cfg.parameter_set,
        "thermal_model": cfg.thermal,
        "thermal_parameter_fallback": cfg.thermal_parameter_fallback,
        "parameter_note": (
            "Primary electrochemical set is Prada2013. Only parameters absent "
            "from Prada2013 are filled from the configured donor set so the "
            "lumped thermal model can be built. This hybrid provenance must be "
            "reported and validated."
        ),
        "vehicles": args.vehicles,
        "seed": args.seed,
        "config": cfg_raw,
        "measurement_level": "CELL",
        "pack_voltage": "derived CELL voltage times series cell count",
        "traces": traces,
        "versions": {name: version(name) for name in ("pybamm", "pybammsolvers", "casadi", "pandas", "pyarrow")},
        "drive_scenarios": scenarios,
        "aging_scenarios": cfg_raw["aging"]["scenarios"],
        "fault_scenarios": fault_types,
        "label_interpretation": {
            "normal": "no aging/fault injection; output checked against configured limits",
            "aging": "controlled aging phenotype using capacity loss and resistance growth",
            "fault": "deterministic injected fault proxy with known active window",
        },
    }
    report = {
        "normal": validate_normal(normal),
        "aging": validate_aging(aging),
        "faults": validate_faults(faults),
    }
    (out_dir / "validation_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    if not (report["normal"]["all_class_normal"] and report["normal"]["no_fault_active"]
            and report["normal"]["missing_fraction"] == 0
            and report["faults"]["every_scenario_has_active_window"]):
        raise ValueError("Generation validation failed; no manifest was published")
    files = [*out_dir.glob("task_1_*.*"), out_dir / "validation_report.json"]
    manifest["files"] = {}
    for path in sorted(files):
        with path.open("rb") as stream:
            manifest["files"][path.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    temporary = out_dir / ".manifest.tmp"
    temporary.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    os.replace(temporary, out_dir / "dataset_manifest.json")

    print("Generation complete:")
    for path in sorted(out_dir.iterdir()):
        print(f"  {path}")


if __name__ == "__main__":
    main()
