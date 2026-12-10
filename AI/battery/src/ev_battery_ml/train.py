import csv
import json
import math
from pathlib import Path
import platform
import sys

import joblib
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import accuracy_score, confusion_matrix, precision_recall_fscore_support
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC
from sklearn.tree import DecisionTreeClassifier
from sklearn.ensemble import RandomForestClassifier
from threadpoolctl import threadpool_limits
import yaml

from ev_battery.config import ROOT, digest, file_sha, write_json
from .runtime import FEATURE_SCHEMA, IFDAdapter, LABEL_MAPPING, libraries

KEYS = ["vehicle_id", "drive_scenario", "seed"]
COLUMNS = ["cell_voltage_v", "cell_temperature_c"]
MODELS = ("svm", "decision_tree", "random_forest", "hard_voting")


class TrainingBlocked(ValueError):
    pass


def group_split(frame, seed, val_fraction, test_fraction):
    classes = set(frame["y"])
    groups = sorted(frame["vehicle_id"].unique())
    if classes != {0, 1} or len(groups) < 3:
        raise TrainingBlocked("Train, validation and test require both labels and at least three independent vehicle groups")
    per_group = frame.groupby("vehicle_id")["y"].nunique()
    if (per_group != 2).any():
        raise TrainingBlocked("Each eligible vehicle must contain verified examples of both labels")
    order = np.random.default_rng(seed).permutation(groups)
    n_val, n_test = max(1, round(len(order)*val_fraction)), max(1, round(len(order)*test_fraction))
    if n_val + n_test >= len(order):
        raise TrainingBlocked("Too few groups for the requested validation/holdout fractions")
    group_to_split = {group: split for split, subset in
                      (("test", order[:n_test]), ("validation", order[n_test:n_test+n_val]),
                       ("train", order[n_test+n_val:])) for group in subset}
    assigned = frame["vehicle_id"].map(group_to_split)
    if "trace_family_id" in frame and (assigned.groupby(frame["trace_family_id"]).nunique() > 1).any():
        raise TrainingBlocked("Shared baseline family would cross the split")
    return assigned


def load_candidates(folder: Path, config):
    contents = folder / "dataset_manifest.json"
    if not contents.is_file():
        raise TrainingBlocked("A verified generator manifest with baseline and active fault proxies is required")
    manifest = json.loads(contents.read_text(encoding="utf8"))
    if manifest.get("measurement_level") != "CELL" or not manifest.get("traces"):
        raise TrainingBlocked("Generation manifest lacks per-trace provenance and CELL measurement level")
    report_file = folder / "validation_report.json"
    normal = folder / "task_1_2_normal.parquet"
    faults = folder / "task_1_4_faults.parquet"
    for path in (report_file, normal, faults):
        if not path.is_file() or file_sha(path) != manifest.get("files", {}).get(path.name):
            raise TrainingBlocked(f"Missing or altered generation artifact: {path.name}")
    report = json.loads(report_file.read_text(encoding="utf8"))
    if not report["normal"]["all_class_normal"] or not report["normal"]["no_fault_active"]:
        raise TrainingBlocked("Baseline failed generator provenance checks")
    start, end = (manifest["config"]["faults"][k] for k in ("start_fraction", "end_fraction"))
    margin = (end - start) * config["active_edge_fraction"]
    if not 0 <= start < start+margin < end-margin < end <= 1:
        raise TrainingBlocked("Active fault window or edge exclusion is invalid")
    normal_df = pd.read_parquet(normal, columns=KEYS+COLUMNS+["time_s","dataset_class", "fault_active", "within_configured_limits"])
    faults_df = pd.read_parquet(faults, columns=KEYS+COLUMNS+["time_s","dataset_class", "fault_active","fault_type"])
    fingerprints = {}
    traces = {}
    selected_types = set(config["allowed_faults"])
    checked_types = {"soft_short_proxy", "cooling_failure_proxy", "voltage_sensor_drift", "temperature_sensor_drift"}
    if not selected_types or not selected_types <= checked_types:
        raise TrainingBlocked("Select reviewed voltage/temperature proxy classes")
    outcomes, rejected = [], {"fault_outside_or_edge": 0, "fault_type_excluded": 0,
                              "normal_invalid_or_unapproved": 0, "fault_invalid": 0}
    excluded = ~faults_df.fault_type.isin(selected_types)
    rejected["fault_type_excluded"] = int(excluded.sum())
    fault_groups = faults_df.loc[~excluded].groupby(KEYS + ["fault_type"], sort=True)
    manifest_traces = {(r["vehicle_id"], r["scenario"], r["seed"]): r for r in manifest["traces"]}
    for keys, baseline in normal_df.groupby(KEYS, sort=True):
        trace = manifest_traces.get(keys)
        if not trace or trace["samples"] != len(baseline):
            raise TrainingBlocked("Baseline count does not match per-trace manifest")
        time = baseline.time_s.to_numpy()
        base = baseline[COLUMNS].to_numpy()
        if not np.isfinite(time).all() or time[0] < 0 or time[-1] <= time[0] or (np.diff(time) < 0).any():
            raise TrainingBlocked("Baseline source time is invalid")
        signature = __import__("hashlib").sha256(np.column_stack((time, base)).round(9).tobytes()).hexdigest()
        previous = fingerprints.get(signature)
        if previous is not None and previous != keys[0]:
            raise TrainingBlocked("Duplicate baseline waveform found across two vehicle groups")
        fingerprints[signature] = keys[0]
        # The family fingerprint uses the baseline waveform and is carried by every derived variant.
        family = signature
        traces[family] = {"vehicle_id": str(keys[0]), "scenario": str(keys[1]), "seed": int(keys[2]),
                          "generator_trace": trace["trace_family_id"]}

        def add_candidates(frame, selected, label, fault_type, checksum):
            chosen = frame.loc[selected, KEYS + COLUMNS + ["time_s"]].copy()
            chosen["y"] = label
            chosen["fault_type"] = fault_type
            chosen["source_dataset"] = "normal" if label == 0 else "fault_proxy"
            chosen["label_basis"] = "SIMULATED_SCENARIO"
            chosen["trace_family_id"] = family
            chosen["source_row"] = chosen.index + 1
            chosen["source_sample_id"] = [digest([checksum, int(i)]) for i in chosen["source_row"]]
            outcomes.append(chosen)

        good = (finite_features(base) & baseline.within_configured_limits & (baseline.dataset_class == "normal")
                & ~baseline.fault_active)
        rejected["normal_invalid_or_unapproved"] += len(baseline) - int(good.sum())
        add_candidates(baseline, good, 0, "none", manifest["files"][normal.name])
        position = (time - time[0]) / (time[-1] - time[0])
        lower = time[0] + start * (time[-1] - time[0])
        upper = time[0] + end * (time[-1] - time[0])
        active = (time >= lower) & (time <= upper)
        for fault in sorted(selected_types):
            try:
                variant = fault_groups.get_group((*keys, fault))
            except KeyError as exc:
                raise TrainingBlocked(f"Missing verified proxy {fault} for {keys}") from exc
            if (not np.array_equal(time, variant.time_s.to_numpy()) or
                    not np.array_equal(active, variant.fault_active.to_numpy()) or (variant.dataset_class != "fault").any()):
                raise TrainingBlocked("Fault rows do not match baseline timing or declared injection windows")
            interior = active & (position >= start+margin) & (position <= end-margin)
            good = finite_features(variant[COLUMNS].to_numpy())
            if not (interior & good).any() or np.allclose(base[interior & good], variant[COLUMNS].to_numpy()[interior & good]):
                raise TrainingBlocked(f"Proxy has no measurable V/T effect in its reviewed active window: {fault}")
            rejected["fault_outside_or_edge"] += len(variant) - int(interior.sum())
            rejected["fault_invalid"] += int((interior & ~good).sum())
            add_candidates(variant, interior & good, 1, fault, manifest["files"][faults.name])
    if not outcomes:
        raise TrainingBlocked("No eligible labeled samples found")
    return pd.concat(outcomes, ignore_index=True), traces, rejected


def finite_features(array):
    return np.isfinite(array).all(axis=1) & (array[:, 0] >= 0) & (array[:, 1] >= -273.15)


def score(y, predicted):
    precision, recall, f1, support = precision_recall_fscore_support(y, predicted, labels=[0, 1], zero_division=np.nan)
    counts = confusion_matrix(y, predicted, labels=[0, 1]).tolist()
    value = lambda v: None if not math.isfinite(v) else float(v)
    macro = float(np.mean(f1)) if np.isfinite(f1).all() else None
    return {"samples": len(y), "coverage": 1.0, "confusion_matrix": counts, "accuracy": float(accuracy_score(y, predicted)),
            "anomaly_precision": value(precision[1]), "anomaly_recall": value(recall[1]), "anomaly_f1": value(f1[1]),
            "anomaly_support": int(support[1]), "macro_f1": macro,
            "undefined_reason": "A group has no positive ground truth or predicted positives" if
            not np.isfinite([precision[1], recall[1], f1[1]]).all() else None}


def train(config_path: Path, *, output=None, input_dir=None):
    config = yaml.safe_load(config_path.read_text(encoding="utf8"))
    folder = Path(input_dir) if input_dir else ROOT / config["input_dir"]
    dest = Path(output) if output else ROOT / config["output_dir"]
    if (dest / "training_manifest.json").exists():
        raise ValueError("Choose a new output path for an independent training run")
    dest.mkdir(parents=True, exist_ok=True)
    frame, families, rejected = load_candidates(folder, config)
    seed = config["seed"]
    frame["split"] = group_split(frame, seed, config["validation_vehicle_fraction"], config["holdout_vehicle_fraction"])
    frame["used_for_fit"] = False
    cap = config["samples_per_family_class_for_fit"]
    rng = np.random.default_rng(seed)
    fit = frame[frame.split == "train"]
    for _, group in fit.groupby(["trace_family_id", "y", "fault_type"], sort=True):
        frame.loc[rng.choice(group.index, size=min(len(group), cap), replace=False), "used_for_fit"] = True
    fit = frame[frame.used_for_fit]
    x, y = fit[COLUMNS].to_numpy(), fit.y.to_numpy()
    models = {
        "svm": make_pipeline(StandardScaler(), SVC(**config["svm"], random_state=seed)),
        "decision_tree": DecisionTreeClassifier(**config["decision_tree"], random_state=seed),
        "random_forest": RandomForestClassifier(**config["random_forest"], random_state=seed, n_jobs=1),
    }
    kmeans = make_pipeline(StandardScaler(), KMeans(n_clusters=3, n_init=10, random_state=seed))
    with threadpool_limits(limits=1):
        for model in models.values():
            model.fit(x, y)
        kmeans.fit(x)
        frame["cluster_id"] = kmeans.predict(frame[COLUMNS].to_numpy())
        bundle = {"kind": "ifd", "features": FEATURE_SCHEMA, "profile_code": config["profile_code"],
                  "label_mapping": LABEL_MAPPING, "models": models, "kmeans": kmeans, "library_versions": libraries()}
        adapter = IFDAdapter(bundle)
        metrics = {}
        metrics_by_vehicle = {}
        for split in ("validation", "test"):
            holdout = frame[frame.split == split].copy()
            votes, majority = adapter.predict_many(holdout[COLUMNS].to_numpy())
            prediction = {**votes, "hard_voting": majority}
            metrics[split] = {name: score(holdout.y.to_numpy(), labels) for name, labels in prediction.items()}
            by_vehicle = holdout["vehicle_id"].to_numpy()
            metrics_by_vehicle[split] = {str(vehicle): {
                name: score(holdout.y.to_numpy()[by_vehicle == vehicle], labels[by_vehicle == vehicle])
                for name, labels in prediction.items()} for vehicle in sorted(set(by_vehicle))}
        example = frame.loc[frame.split == "test", COLUMNS].iloc[0].to_numpy()
        label, votes, _ = adapter.predict(*example)
        bulk, combined = adapter.predict_many(example[None, :])
        if label != LABEL_MAPPING[str(combined[0])] or votes != {key: LABEL_MAPPING[str(v[0])] for key, v in bulk.items()}:
            raise ValueError("Offline and online inference disagree")
    joblib.dump(bundle, dest / "bundle.joblib", compress=3)
    frame.to_parquet(dest / "split_manifest.parquet", index=False)
    write_json(dest / "metrics.json", {"metrics": metrics, "by_vehicle": metrics_by_vehicle})
    with (dest / "metrics.csv").open("w", encoding="utf-8", newline="") as stream:
        names = ["split", "model", *metrics["test"]["hard_voting"]]
        writer = csv.DictWriter(stream, names)
        writer.writeheader()
        for split, results in metrics.items():
            for model, result in results.items():
                writer.writerow({"split": split, "model": model, **result})
    counts = {split: {"samples": len(group), "groups": sorted(group.vehicle_id.unique().tolist()),
                      "labels": {str(k): int(v) for k, v in group.y.value_counts().items()},
                      "fit_samples": int(group.used_for_fit.sum()), "trace_families": int(group.trace_family_id.nunique())}
              for split, group in frame.groupby("split")}
    manifest = {"kind": "ifd", "profile_code": config["profile_code"], "measurement_level": "CELL",
                "training_config": config, "config_sha256": file_sha(config_path),
                "generator_manifest_sha256": file_sha(folder / "dataset_manifest.json"),
                "files": {name: file_sha(dest / name) for name in ("bundle.joblib","metrics.json","metrics.csv","split_manifest.parquet")},
                "source_folder": str(folder), "source_files": {
                    name: file_sha(folder / name) for name in ("task_1_2_normal.parquet", "task_1_4_faults.parquet")},
                "library_versions": libraries(), "python": platform.python_version(),
                "code_sha256": {p.name: file_sha(p) for p in (Path(__file__), Path(__file__).with_name("runtime.py"))},
                "counts": counts, "discarded": rejected, "families": families, "label_mapping": LABEL_MAPPING,
                "features": FEATURE_SCHEMA, "selection": "Fixed reference parameters; validation recorded before interpreting holdout",
                "provenance_limit": "Simulated CELL proxies. Fault window and injected measurements co-vary with waveform source.",
                "offline_online": {"features": example.tolist(), "label": label, "votes": votes}}
    write_json(dest / "training_manifest.json", manifest)
    return manifest

