"""Fit on v1 train/validation, then compare once on frozen v1 test targets."""

import argparse
from datetime import UTC, datetime
import json
from pathlib import Path
import platform
import subprocess

import joblib
import numpy as np
import pandas as pd
import pyarrow
from sklearn.metrics import precision_recall_curve
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits
import torch
from torch import nn
import yaml

from ev_battery.config import ROOT, digest, file_sha, write_json
from .lstm_data import choose_fit_targets, load_split, make_windows, train_context_rows, verify_inputs
from .lstm_evaluation import cohort_counts, episode_scores, point_scores
from .runtime import FEATURE_SCHEMA, IFDAdapter, LABEL_MAPPING, libraries
from .train import score

CHECKPOINT = "lstm_state.pt"


class LSTMClassifier(nn.Module):
    def __init__(self, hidden_size):
        super().__init__()
        self.recurrent = nn.LSTM(input_size=len(FEATURE_SCHEMA), hidden_size=hidden_size, batch_first=True)
        self.classifier = nn.Linear(hidden_size, 1)

    def forward(self, samples):
        _, (hidden, _) = self.recurrent(samples)
        return self.classifier(hidden[-1]).squeeze(-1)


def infer(model, features, ends, window, batch_size):
    outputs = []
    model.eval()
    with torch.inference_mode():
        for first in range(0, len(ends), batch_size):
            samples = make_windows(features, ends[first:first + batch_size], window)
            outputs.append(model(torch.from_numpy(samples)).sigmoid().numpy())
    return np.concatenate(outputs)


def train_model(features, ends, labels, window, hidden, config):
    torch.manual_seed(config["seed"])
    rng = np.random.default_rng(config["seed"])
    model = LSTMClassifier(hidden)
    optimizer = torch.optim.Adam(model.parameters(), lr=config["learning_rate"])
    loss_function = nn.BCEWithLogitsLoss()
    batch_size = config["train_batch_size"]
    losses = []
    for _ in range(config["epochs"]):
        permutation = rng.permutation(len(ends))
        loss_sum = 0.0
        for first in range(0, len(ends), batch_size):
            batch = permutation[first:first + batch_size]
            windows = torch.from_numpy(make_windows(features, ends[batch], window))
            observed = torch.from_numpy(labels[batch])
            optimizer.zero_grad()
            loss = loss_function(model(windows), observed)
            loss.backward()
            optimizer.step()
            loss_sum += loss.item() * len(batch)
        losses.append(loss_sum / len(ends))
    return model, losses


def validation_threshold(labels, probabilities):
    precision, recall, thresholds = precision_recall_curve(labels, probabilities)
    total = precision[:-1] + recall[:-1]
    f1 = np.divide(2 * precision[:-1] * recall[:-1], total, out=np.zeros_like(total), where=total > 0)
    # Prefer higher F1, then recall. For indistinguishable endpoints, keep the lower threshold.
    index = int(np.lexsort((-thresholds, recall[:-1], f1))[-1])
    return float(thresholds[index])


def standardized(features, mean, scale):
    return ((features - mean) / scale).astype(np.float32)


def runtime_versions():
    return {**libraries(), "python": platform.python_version(), "torch": torch.__version__, "pandas": pd.__version__,
            "pyarrow": pyarrow.__version__}


def code_hashes():
    module = Path(__file__)
    return {name: file_sha(module.with_name(name)) for name in (module.name, "lstm_data.py", "lstm_evaluation.py",
                                                                "runtime.py", "train.py")}


def fit(args, config, inputs, policy_path):
    args.run_dir.mkdir(parents=True, exist_ok=False)
    train = load_split(inputs, "train")
    validation = load_split(inputs, "validation")
    largest = max(config["windows"])
    fit_targets = choose_fit_targets(train, largest, config["train_endpoints_per_fault_trace"], config["seed"])
    train_ends = train.ends[fit_targets]
    train_y = train.targets.iloc[fit_targets]["y"].to_numpy(dtype=np.float32)
    validation_mask = validation.eligible(largest)
    validation_ends = validation.ends[validation_mask]
    validation_y = validation.targets.loc[validation_mask, "y"].to_numpy()
    if set(train_y) != {0, 1} or set(validation_y) != {0, 1}:
        raise ValueError("Train and validation require both classes on their eligible windows")

    fit_context = train_context_rows(train_ends, largest, len(train.features))
    scaler = StandardScaler().fit(train.features[fit_context])
    train_features = standardized(train.features, scaler.mean_, scaler.scale_)
    validation_features = standardized(validation.features, scaler.mean_, scaler.scale_)
    candidate_scores = []
    best_key = None
    selected = None
    for window in config["windows"]:
        for hidden in config["hidden_sizes"]:
            model, losses = train_model(train_features, train_ends, train_y, window, hidden, config)
            probability = infer(model, validation_features, validation_ends, window, config["inference_batch_size"])
            threshold = validation_threshold(validation_y, probability)
            metrics = score(validation_y, probability >= threshold)
            candidate = {"window_rows": window, "hidden_size": hidden, "threshold": threshold,
                         "validation": metrics, "train_loss_by_epoch": losses}
            candidate_scores.append(candidate)
            key = (metrics["anomaly_f1"], metrics["anomaly_recall"], -window, -hidden)
            if best_key is None or key > best_key:
                best_key, selected = key, candidate
                torch.save(model.state_dict(), args.run_dir / CHECKPOINT)
            print(f"validation window={window} hidden={hidden} F1={metrics['anomaly_f1']:.6f} threshold={threshold:.6f}",
                  flush=True)

    selection = {
        "status": "FROZEN_ON_VALIDATION", "created_at_utc": datetime.now(UTC),
        "checkout_head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "config_sha256": file_sha(args.config), "configuration": config,
        "baseline": inputs.hashes, "vehicle_groups": inputs.vehicle_groups,
        "features": FEATURE_SCHEMA, "label_mapping": LABEL_MAPPING,
        "window_rules": {"uses_samples_through_endpoint": True, "max_time_step_seconds": inputs.max_gap_seconds,
                         "breaks_on_trace_or_variant_change_nonconsecutive_row_nonpositive_time_or_invalid_feature": True},
        "runtime_versions": runtime_versions(), "code_sha256": code_hashes(), "policy_sha256": file_sha(policy_path),
        "scaler": {"fit_role": "train", "distinct_context_rows": int(fit_context.sum()),
                   "mean": scaler.mean_.tolist(), "scale": scaler.scale_.tolist()},
        "train": {"fit_targets": len(train_ends), "planned_cap_per_fault_trace": config["train_endpoints_per_fault_trace"],
                  "longest_window_cohort": cohort_counts(train.cohort(largest)),
                  "fit_labels": {str(int(label)): int(n) for label, n in zip(*np.unique(train_y, return_counts=True))},
                  "fit_ids_sha256": digest(train.targets.iloc[fit_targets]["source_sample_id"].tolist())},
        "validation": {"same_endpoints_for_all_candidates": True, "cohort": cohort_counts(validation.cohort(largest)),
                       "eligible_ids_sha256": digest(validation.targets.loc[validation_mask, "source_sample_id"].tolist())},
        "candidates": candidate_scores, "selected": selected,
        "checkpoint_sha256": file_sha(args.run_dir / CHECKPOINT),
    }
    write_json(args.run_dir / "selection.json", selection)
    print(f"Frozen validation selection: {args.run_dir / 'selection.json'}", flush=True)


def frozen_models(args, inputs, policy_path):
    selection_path = args.run_dir / "selection.json"
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    checkpoint = args.run_dir / CHECKPOINT
    if (selection["status"] != "FROZEN_ON_VALIDATION"
            or selection["baseline"] != inputs.hashes
            or selection["vehicle_groups"] != inputs.vehicle_groups
            or selection["config_sha256"] != file_sha(args.config)
            or selection["policy_sha256"] != file_sha(policy_path)
            or selection["runtime_versions"] != runtime_versions()
            or selection["code_sha256"] != code_hashes()
            or selection["checkpoint_sha256"] != file_sha(checkpoint)):
        raise ValueError("Inputs or runtime changed since the validation selection was frozen")
    chosen = selection["selected"]
    model = LSTMClassifier(chosen["hidden_size"])
    model.load_state_dict(torch.load(checkpoint, map_location="cpu", weights_only=True))
    bundle = joblib.load(inputs.bundle_dir / "bundle.joblib")
    if (bundle["kind"], bundle["features"], bundle["label_mapping"], bundle["library_versions"]) != (
        "ifd", FEATURE_SCHEMA, LABEL_MAPPING, libraries(),
    ):
        raise ValueError("Invalid frozen hard voting bundle")
    return selection, model, IFDAdapter(bundle)


def evaluate(args, config, inputs, policy_path):
    selection, model, ifd = frozen_models(args, inputs, policy_path)
    chosen = selection["selected"]
    window = chosen["window_rows"]
    test = load_split(inputs, "test")
    cohort = test.cohort(window)
    keep = cohort["eligible"].to_numpy()
    ends = test.ends[keep]
    if set(cohort.loc[keep, "y"]) != {0, 1}:
        raise ValueError("The test cohort must contain both labels")
    output = args.results_dir or args.run_dir / "holdout"
    output.mkdir(parents=True, exist_ok=False)
    cohort_path = output / "test_cohort.parquet"
    cohort.to_parquet(cohort_path, index=False, compression="zstd")
    eligible_sha = digest(cohort.loc[keep, "source_sample_id"].tolist())
    print(f"Fixed v1 test cohort: {int(keep.sum())}/{len(cohort)} with window={window}", flush=True)
    write_json(output / "cohort_manifest.json", {
        "selection_sha256": file_sha(args.run_dir / "selection.json"),
        "test_vehicle_ids": inputs.vehicle_groups["test"], "window_rows": window,
        "eligible_ids_sha256": eligible_sha, "cohort_sha256": file_sha(cohort_path), **cohort_counts(cohort),
    })

    # The separate episode check needs full traces, including pre-fault, transition and recovery.
    # Evaluate both models at exactly the same endpoints, then project onto the saved v1 cohort.
    evaluated = np.flatnonzero(test.history.lengths >= window)
    normalized = standardized(test.features, np.asarray(selection["scaler"]["mean"]), np.asarray(selection["scaler"]["scale"]))
    probabilities = infer(model, normalized, evaluated, window, config["inference_batch_size"])
    ifd_votes, ifd_label = ifd.predict_many(test.features[evaluated])
    lstm_label = (probabilities >= chosen["threshold"]).astype(np.int8)
    index = np.searchsorted(evaluated, ends)
    if not np.array_equal(evaluated[index], ends):
        raise ValueError("The scored model outputs must align with every eligible v1 endpoint")
    paired = cohort.loc[keep].drop(columns=["eligible", "excluded_reason"]).copy()
    paired["ifd_hard_voting"] = ifd_label[index]
    paired["lstm_label"] = lstm_label[index]
    paired["lstm_probability"] = probabilities[index]
    for voter, labels in ifd_votes.items():
        paired[f"ifd_vote_{voter}"] = labels[index]
    predictions_path = output / "test_predictions.parquet"
    paired.to_parquet(predictions_path, index=False, compression="zstd")
    columns = {"ifd_hard_voting": "ifd_hard_voting", "lstm": "lstm_label"}
    spans = paired["time_s"] - paired["window_start_s"]
    policy = yaml.safe_load(policy_path.read_text(encoding="utf-8"))
    episodes, traces = episode_scores(
        test, evaluated, {"ifd_hard_voting": ifd_label, "lstm": lstm_label}, policy, inputs.generator,
    )
    episodes_path = output / "episodes_by_trace.csv"
    traces.to_csv(episodes_path, index=False, lineterminator="\n")
    result = {
        "status": "OFFLINE_COMPARISON_COMPLETE", "created_at_utc": datetime.now(UTC),
        "selection_sha256": file_sha(args.run_dir / "selection.json"), "baseline": inputs.hashes,
        "vehicle_groups": inputs.vehicle_groups, "selected": chosen,
        "test_cohort": cohort_counts(cohort),
        "eligible_ids_sha256": eligible_sha,
        "test_cohort_by_vehicle": {name: cohort_counts(subset) for name, subset in cohort.groupby("vehicle_id")},
        "eligible_window_span_seconds": {stat: float(spans.agg(stat)) for stat in ("min", "median", "max")},
        "point_metrics": point_scores(paired, columns),
        "point_metrics_by_vehicle": {name: point_scores(subset, columns) for name, subset in paired.groupby("vehicle_id")},
        "episode_scope": {"policy_name": policy["policy_name"], "version_tag": policy["version_tag"],
                          "policy_sha256": file_sha(policy_path), "config": policy["config"],
                          "evaluated_raw_endpoints": len(evaluated), "onset": "first fault_active sample",
                          "false_alarm_rule": "alert opens outside fault_active",
                          "simulated_time_delay": True, "reset_at_continuity_breaks": True},
        "episode_metrics": episodes,
        "files": {p.name: file_sha(p) for p in (cohort_path, output / "cohort_manifest.json", predictions_path, episodes_path)},
    }
    write_json(output / "test_report.json", result)
    for name, metrics in result["point_metrics"].items():
        print(f"test {name}: F1={metrics['anomaly_f1']:.6f} matrix={metrics['confusion_matrix']}", flush=True)
    print(output / "test_report.json", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["fit", "evaluate"])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--results-dir", type=Path)
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    inputs = verify_inputs(args.bundle, args.source, config["baseline"])
    policy_path = ROOT / config["alert_policy"]
    torch.set_num_threads(config["cpu_threads"])
    torch.set_num_interop_threads(1)
    torch.use_deterministic_algorithms(True)
    if args.phase == "fit":
        fit(args, config, inputs, policy_path)
    else:
        with threadpool_limits(limits=1):
            evaluate(args, config, inputs, policy_path)


if __name__ == "__main__":
    main()
