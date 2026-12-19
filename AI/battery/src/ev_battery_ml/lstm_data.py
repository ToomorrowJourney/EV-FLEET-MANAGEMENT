"""Align frozen v1 targets with complete PyBaMM traces for offline LSTM."""

from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from ev_battery.config import digest, file_sha
from .runtime import FEATURE_SCHEMA, LABEL_MAPPING, libraries
from .train import COLUMNS, KEYS, finite_features

SOURCES = {"normal": "task_1_2_normal.parquet", "fault_proxy": "task_1_4_faults.parquet"}
TRACE_KEYS = KEYS + ["fault_type"]
ROW_KEYS = ["source_dataset", "source_row"]
TARGET_COLUMNS = ["source_sample_id", *ROW_KEYS, *TRACE_KEYS, "trace_family_id", "time_s", *COLUMNS, "y"]


@dataclass(frozen=True)
class FrozenInputs:
    bundle_dir: Path
    source_dir: Path
    manifest: dict
    generator: dict
    hashes: dict

    @property
    def vehicle_groups(self):
        return {name: self.manifest["counts"][name]["groups"] for name in ("train", "validation", "test")}

    @property
    def max_gap_seconds(self):
        return float(self.generator["config"]["model"]["sample_period_s"])


def verify_inputs(bundle_dir, source_dir, baseline):
    training_manifest = bundle_dir / "training_manifest.json"
    generator_manifest = source_dir / "dataset_manifest.json"
    manifest = json.loads(training_manifest.read_text(encoding="utf-8"))
    generator = json.loads(generator_manifest.read_text(encoding="utf-8"))
    if (manifest["kind"], manifest["measurement_level"], manifest["features"], manifest["label_mapping"]) != (
        "ifd", "CELL", FEATURE_SCHEMA, LABEL_MAPPING,
    ) or manifest["library_versions"] != libraries():
        raise ValueError("Use the frozen CELL IFD bundle with its matching runtime libraries")
    if generator["measurement_level"] != "CELL" or generator["model"] != "SPMe":
        raise ValueError("Use the original CELL generator run")
    for name, key in {
        "bundle.joblib": "bundle_sha256",
        "split_manifest.parquet": "split_sha256",
        "metrics.json": "metrics_sha256",
    }.items():
        if file_sha(bundle_dir / name) != baseline[key] or manifest["files"][name] != baseline[key]:
            raise ValueError(f"Frozen v1 artifact mismatch: {name}")
    if file_sha(generator_manifest) != baseline["generator_manifest_sha256"] or (
        manifest["generator_manifest_sha256"] != baseline["generator_manifest_sha256"]
    ):
        raise ValueError("Generator manifest does not match the frozen experiment")
    for name in SOURCES.values():
        if file_sha(source_dir / name) != manifest["source_files"][name] or (
            generator["files"][name] != manifest["source_files"][name]
        ):
            raise ValueError(f"Full trace source does not match v1: {name}")
    result = FrozenInputs(bundle_dir, source_dir, manifest, generator, {
        **baseline,
        "training_manifest_sha256": file_sha(training_manifest),
        "source_file_sha256": manifest["source_files"],
    })
    groups = result.vehicle_groups
    vehicles = [vehicle for subset in groups.values() for vehicle in subset]
    if len(vehicles) != len(set(vehicles)) or not all(groups.values()) or result.max_gap_seconds <= 0:
        raise ValueError("Invalid frozen vehicle assignment or nominal sample period")
    return result


def read_raw(path, vehicles, fault_types=None):
    """Retain 1-based full-file row numbers before filtering any input."""
    vehicle_set = pa.array(vehicles)
    columns = TRACE_KEYS + ["time_s", "fault_active", *COLUMNS]
    kept = []
    offset = 1
    for batch in pq.ParquetFile(path).iter_batches(batch_size=65536, columns=columns):
        table = pa.Table.from_batches([batch])
        rows = np.arange(offset, offset + batch.num_rows, dtype=np.int64)
        table = table.append_column("source_row", pa.array(rows))
        offset += batch.num_rows
        mask = pc.is_in(table["vehicle_id"], value_set=vehicle_set)
        if fault_types is not None:
            mask = pc.and_(mask, pc.is_in(table["fault_type"], value_set=pa.array(fault_types)))
        selected = table.filter(mask)
        if selected.num_rows:
            kept.append(selected)
    if not kept:
        raise ValueError(f"No source rows for split in {path.name}")
    return pa.concat_tables(kept).to_pandas()


@dataclass(frozen=True)
class History:
    lengths: np.ndarray
    starts: np.ndarray
    reasons: np.ndarray


def trace_history(seconds, features, trace_ids, source_rows, max_gap_seconds):
    valid = np.isfinite(seconds) & (seconds >= 0) & finite_features(features)
    indices = np.arange(len(seconds))
    new_trace = np.r_[True, trace_ids[1:] != trace_ids[:-1]]
    previous_valid = np.r_[False, valid[:-1]]
    dt = np.r_[np.inf, np.diff(seconds)]
    consecutive_row = np.r_[False, np.diff(source_rows) == 1]
    follows = (~new_trace & valid & previous_valid & consecutive_row
               & (dt > 0) & (dt <= max_gap_seconds + 1e-6))
    starts = np.maximum.accumulate(np.where(follows, 0, indices))
    lengths = np.where(valid, indices - starts + 1, 0)
    start_reason = np.where(new_trace, "trace_start",
                            np.where(previous_valid, "time_or_row_gap", "after_invalid_measurement"))
    return History(lengths, starts, start_reason[starts])


@dataclass(frozen=True)
class TraceSplit:
    rows: pd.DataFrame
    targets: pd.DataFrame
    ends: np.ndarray
    features: np.ndarray
    history: History

    def eligible(self, window):
        return self.history.lengths[self.ends] >= window

    def cohort(self, window):
        frame = self.targets.rename(columns=dict(zip(COLUMNS, ("voltage_v", "temperature_c")))).copy()
        frame["history_rows"] = self.history.lengths[self.ends]
        frame["eligible"] = self.eligible(window)
        frame["excluded_reason"] = np.where(
            frame["eligible"], None,
            np.where(frame["history_rows"].eq(0), "invalid_measurement", self.history.reasons[self.ends]),
        )
        frame["window_start_row"] = pd.Series(pd.NA, index=frame.index, dtype="Int64")
        frame["window_start_s"] = np.nan
        starts = self.rows.iloc[self.ends[frame["eligible"]] - window + 1]
        frame.loc[frame["eligible"], "window_start_row"] = starts["source_row"].to_numpy()
        frame.loc[frame["eligible"], "window_start_s"] = starts["time_s"].to_numpy()
        return frame


def load_split(inputs, split):
    vehicles = inputs.vehicle_groups[split]
    fault_types = sorted(inputs.manifest["training_config"]["allowed_faults"])
    normal = read_raw(inputs.source_dir / SOURCES["normal"], vehicles).assign(source_dataset="normal")
    faults = read_raw(inputs.source_dir / SOURCES["fault_proxy"], vehicles, fault_types).assign(source_dataset="fault_proxy")
    raw = pd.concat([normal, faults], ignore_index=True).sort_values(
        TRACE_KEYS + ["source_row"], ignore_index=True,
    )
    trace_groups = raw.groupby(TRACE_KEYS, sort=False)
    trace_ids = trace_groups.ngroup().to_numpy()
    family_lookup = {
        (entry["vehicle_id"], entry["scenario"], entry["seed"]): family
        for family, entry in inputs.manifest["families"].items()
    }
    source_manifest = {
        (entry["vehicle_id"], entry["scenario"], entry["seed"]): entry["samples"]
        for entry in inputs.generator["traces"] if entry["vehicle_id"] in vehicles
    }
    expected = {(*key, fault): n for key, n in source_manifest.items() for fault in ["none", *fault_types]}
    sizes = trace_groups.size()
    if sizes.to_dict() != expected:
        raise ValueError(f"Incomplete full traces for {split}")
    family_per_trace = [family_lookup[key[:len(KEYS)]] for key in sizes.index]
    raw["trace_family_id"] = np.asarray(family_per_trace)[trace_ids]
    raw["trace_id"] = trace_ids

    targets = pd.read_parquet(inputs.bundle_dir / "split_manifest.parquet", columns=TARGET_COLUMNS,
                              filters=[("split", "==", split)]).reset_index(drop=True)
    expected_counts = inputs.manifest["counts"][split]
    if (sorted(targets["vehicle_id"].unique()) != sorted(vehicles) or len(targets) != expected_counts["samples"]
            or {str(k): v for k, v in targets["y"].value_counts().items()} != expected_counts["labels"]
            or targets["source_sample_id"].duplicated().any()):
        raise ValueError(f"Targets in {split} must match the frozen vehicle groups and labels")
    keys = pd.MultiIndex.from_frame(raw[ROW_KEYS])
    ends = keys.get_indexer(pd.MultiIndex.from_frame(targets[ROW_KEYS]))
    if (ends < 0).any():
        raise ValueError("A frozen v1 target is missing from the original data")
    comparison = TRACE_KEYS + ["trace_family_id", "time_s", *COLUMNS]
    if not np.array_equal(raw.iloc[ends][comparison].to_numpy(), targets[comparison].to_numpy()):
        raise ValueError("A v1 target disagrees with its original trace values, time or identity")
    checksums = inputs.manifest["source_files"]
    ids = [digest([checksums[SOURCES[dataset]], int(row)]) for dataset, row in targets[ROW_KEYS].itertuples(index=False)]
    if ids != targets["source_sample_id"].tolist():
        raise ValueError("A v1 sample ID does not match the original SHA-256 and row")
    features = raw[COLUMNS].to_numpy(dtype=np.float64)
    history = trace_history(raw["time_s"].to_numpy(), features, trace_ids, raw["source_row"].to_numpy(), inputs.max_gap_seconds)
    return TraceSplit(raw, targets, ends, features, history)


def choose_fit_targets(train, window, per_fault, seed):
    rng = np.random.default_rng(seed)
    candidates = train.targets.loc[train.eligible(window)].reset_index()
    fault_count = candidates.loc[candidates["y"].eq(1), "fault_type"].nunique()
    selected = []
    for (_, fault), group in candidates.groupby(["trace_family_id", "fault_type"], sort=True):
        cap = per_fault * (fault_count if fault == "none" else 1)
        selected.extend(rng.choice(group["index"].to_numpy(), min(cap, len(group)), replace=False))
    if not selected:
        raise ValueError("No eligible train windows")
    return np.sort(selected)


def make_windows(features, ends, window):
    """Call only with ends already certified by trace_history."""
    offsets = np.arange(1 - window, 1)
    return features[ends[:, None] + offsets]


def train_context_rows(ends, window, count):
    # Count each original training feature row once, even when several windows use it.
    increments = np.zeros(count + 1, dtype=np.int64)
    np.add.at(increments, ends - window + 1, 1)
    np.add.at(increments, ends + 1, -1)
    return np.cumsum(increments[:-1]) > 0
