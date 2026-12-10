from dataclasses import dataclass
from functools import lru_cache
from importlib.metadata import version
import json
from math import isfinite
from time import perf_counter_ns

import joblib
import numpy as np

from ev_battery.config import asset, cfg, file_sha

FEATURE_SCHEMA = [{"name": "voltage_v", "unit": "V"}, {"name": "temperature_c", "unit": "C"}]
LABEL_MAPPING = {"0": "NORMAL", "1": "ANOMALOUS"}
LIBRARIES = ("numpy", "scipy", "scikit-learn", "joblib")


@dataclass
class IFDAdapter:
    bundle: dict

    def predict_many(self, matrix):
        if self.bundle["kind"] == "fixture":
            labels = (matrix[:, 0] < self.bundle["min_voltage"]) | (matrix[:, 1] > self.bundle["max_temperature"])
            return {"fixture": labels.astype(np.int8)}, labels.astype(np.int8)
        votes = {name: model.predict(matrix).astype(np.int8) for name, model in self.bundle["models"].items()}
        return votes, (np.sum(list(votes.values()), axis=0) >= 2).astype(np.int8)

    def predict(self, voltage, temperature):
        if not all(isfinite(value) for value in (voltage, temperature)):
            raise ValueError("IFD features must be finite")
        vector = np.array([[voltage, temperature]], dtype=np.float64)
        t1 = perf_counter_ns()
        votes, combined = self.predict_many(vector)
        elapsed = (perf_counter_ns() - t1) / 1_000_000
        return LABEL_MAPPING[str(combined[0])], {name: LABEL_MAPPING[str(v[0])] for name, v in votes.items()}, elapsed


def libraries():
    return {name: version(name) for name in LIBRARIES}


@lru_cache(maxsize=8)
def checked_model(uri, sha, profile_code, fixture=False):
    path = asset(uri)
    if not uri.startswith("models/") or file_sha(path) != sha:
        raise ValueError("Model checksum or storage reference is invalid")
    if fixture:
        if not cfg.is_demo:
            raise ValueError("Fixture models are restricted to demo and test")
        bundle = json.loads(path.read_text(encoding="utf-8"))
    else:
        # Registry only accepts artifacts produced by the local training command.
        bundle = joblib.load(path)
    if (bundle["profile_code"] != profile_code or bundle["features"] != FEATURE_SCHEMA
            or bundle["label_mapping"] != LABEL_MAPPING or (bundle["kind"] == "fixture") != fixture):
        raise ValueError("Model profile, feature order or labels mismatch")
    if not fixture and (bundle["kind"] != "ifd" or bundle["library_versions"] != libraries()):
        raise ValueError("Model library versions do not match runtime")
    return IFDAdapter(bundle)


def load_model(record):
    manifest = record["training_manifest"]
    if record["feature_schema"] != FEATURE_SCHEMA or record["label_mapping"] != LABEL_MAPPING:
        raise ValueError("Registry schema mismatch")
    if file_sha(asset(record["artifact_uri"])) != record["artifact_sha256"]:
        raise ValueError("The registered artifact was modified")
    return checked_model(record["artifact_uri"], record["artifact_sha256"], manifest["profile_code"],
                         manifest.get("kind") == "fixture")

