"""Build a six-sample functional replay from the verified IFD holdout."""

import argparse
import csv
import json
from pathlib import Path

import pandas as pd

from ev_battery.config import file_sha
from ev_battery_ml.runtime import FEATURE_SCHEMA, LABEL_MAPPING


def select_rows(split_path):
    points = pd.read_parquet(split_path, filters=[("split", "==", "test")]).sort_values(
        ["vehicle_id", "drive_scenario", "seed", "time_s", "source_row"]
    )
    for _, trace in points.groupby("trace_family_id", sort=False):
        fault = trace.loc[trace.fault_type.eq("cooling_failure_proxy") & trace.y.eq(1)]
        baseline = trace.loc[trace.y.eq(0)]
        if len(fault) < 4:
            continue
        before = baseline.loc[baseline.time_s.lt(fault.time_s.iloc[0])].tail(2)
        after = baseline.loc[baseline.time_s.gt(fault.time_s.iloc[-1])].head(2)
        if len(before) == len(after) == 2:
            middle = len(fault) // 2
            return pd.concat([before, fault.iloc[middle:middle + 2], after])
    raise ValueError("No single holdout trace has the required normal/fault/normal sequence")


def prepare(bundle, output):
    manifest_path = bundle / "training_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if (manifest["kind"], manifest["measurement_level"], manifest["features"], manifest["label_mapping"]) != (
        "ifd", "CELL", FEATURE_SCHEMA, LABEL_MAPPING,
    ):
        raise ValueError("The acceptance replay requires the trained CELL IFD and its V/°C features")
    files = manifest["files"]
    for name in ("bundle.joblib", "metrics.json", "metrics.csv", "split_manifest.parquet"):
        if files[name] != file_sha(bundle / name):
            raise ValueError(f"Bundle checksum mismatch for {name}")

    trace = select_rows(bundle / "split_manifest.parquet")
    if trace.used_for_fit.any() or trace.time_s.duplicated().any():
        raise ValueError("Expected distinct source times from the held-out trace")
    origin_rows = []
    output.mkdir(parents=True, exist_ok=True)
    csv_path = output / "ifd-acceptance.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["time_s", "vehicle_id", "scenario", "voltage_v", "temperature_c"])
        for index, row in enumerate(trace.itertuples()):
            # Schedule at one sample per second and preserve the source time in the sidecar.
            writer.writerow([index, row.vehicle_id, row.drive_scenario, row.cell_voltage_v, row.cell_temperature_c])
            origin_rows.append({
                "raw_locator": f"csv:{index + 2}",
                "expected_label": LABEL_MAPPING[str(row.y)],
                "voltage_v": row.cell_voltage_v,
                "temperature_c": row.cell_temperature_c,
                "source_file": "task_1_2_normal.parquet" if row.y == 0 else "task_1_4_faults.parquet",
                "source_row": row.source_row,
                "source_sample_id": row.source_sample_id,
                "source_time_s": row.time_s,
            })

    split_sha = files["split_manifest.parquet"]
    mapping = {
        "source_code": f"pybamm_ifd_smoke_{split_sha[:12]}",
        "source_name": f"PyBaMM CELL IFD smoke ({split_sha[:12]})",
        "source_type": "SIMULATED",
        "measurement_level": "CELL",
        "profile_code": manifest["profile_code"],
        "mapping_version": "1",
        "reader": {"format": "csv"},
        "time": {"column": "time_s", "kind": "relative_seconds", "series_keys": ["vehicle_id", "scenario"]},
        "columns": {"vehicle_id": "vehicle_id", "voltage_v": "voltage_v", "temperature_c": "temperature_c"},
        "units": {"voltage_v": "V", "temperature_c": "C"},
        "label_policy": "none",
        "purposes": ["REPLAY"],
        "provenance": f"Functional selection from PyBaMM holdout split SHA-256 {split_sha}.",
        "license": "Internal simulated test data",
    }
    first = trace.iloc[0]
    result = {
        "purpose": "Functional replay selected by holdout labels, not a new model evaluation",
        "model": {"kind": manifest["kind"], "features": FEATURE_SCHEMA, "profile_code": manifest["profile_code"],
                  "bundle_sha256": files["bundle.joblib"], "manifest_sha256": file_sha(manifest_path)},
        "source_mapping": mapping,
        "dataset": {"csv_sha256": file_sha(csv_path), "split_manifest_sha256": split_sha,
                    "generator_manifest_sha256": manifest["generator_manifest_sha256"],
                    "source_file_sha256": manifest["source_files"], "split": "test", "fault_type": "cooling_failure_proxy",
                    "vehicle_id": first.vehicle_id, "scenario": first.drive_scenario, "seed": int(first.seed),
                    "trace_family_id": first.trace_family_id, "rows": origin_rows},
    }
    (output / "ifd-acceptance-source.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    prepare(args.bundle, args.output)
