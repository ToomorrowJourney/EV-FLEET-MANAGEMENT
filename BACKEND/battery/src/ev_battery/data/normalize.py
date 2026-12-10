from collections import Counter, defaultdict
import csv
from datetime import datetime
import hashlib
import math
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from openpyxl import load_workbook
import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel, ConfigDict, Field, model_validator
import yaml

from ..config import canonical, cfg, digest, file_sha, utc, write_json

VERSION = "1"
FEATURES = ("voltage_v", "temperature_c")
UNITS = {"voltage_v": {"V", "mV"}, "temperature_c": {"C", "K", "F"},
         "current_a": {"A", "mA"}, "soc_fraction": {"fraction", "percent"}}


class Reader(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: Literal["csv", "xlsx", "parquet"]
    encoding: Literal["utf-8", "utf-8-sig", "cp1252"] = "utf-8-sig"
    delimiter: str = Field(default=",", min_length=1, max_length=1)
    decimal: Literal[".", ","] = "."
    sheet: str | None = None


class TimeMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    column: str
    kind: Literal["relative_seconds", "iso8601"]
    timezone: str | None = None
    series_keys: list[str] = Field(min_length=1)


class Mapping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_code: str = Field(min_length=1, max_length=100)
    source_name: str = Field(min_length=1, max_length=200)
    source_type: Literal["SIMULATED", "PUBLIC_DATASET", "REAL_DEVICE"]
    profile_code: str = Field(min_length=1, max_length=100)
    measurement_level: Literal["CELL", "PACK"]
    mapping_version: str = Field(min_length=1, max_length=50)
    reader: Reader
    time: TimeMapping
    columns: dict[str, str]
    units: dict[str, str]
    current_convention: Literal["positive_discharge", "positive_charge"] = "positive_discharge"
    label_policy: Literal["none", "simulated_normal"] = "none"
    purposes: list[Literal["REPLAY", "TRAIN", "EVAL_EXTERNAL", "DQ_TEST"]]
    provenance: str
    license: str

    @model_validator(mode="after")
    def check_mapping(self):
        if not set(FEATURES).issubset(self.columns):
            raise ValueError("Map both voltage_v and temperature_c")
        if self.columns["voltage_v"] == self.columns["temperature_c"]:
            raise ValueError("Voltage and temperature must use separate columns")
        for name in self.columns.keys() & UNITS.keys():
            if self.units.get(name) not in UNITS[name]:
                raise ValueError(f"UNKNOWN_UNIT for {name}")
        if self.measurement_level == "CELL" and self.columns["voltage_v"].lower().startswith("pack_"):
            raise ValueError("PROFILE_MISMATCH: pack voltage cannot be mapped to the cell profile")
        if self.measurement_level == "PACK" and self.columns["voltage_v"].lower().startswith("cell_"):
            raise ValueError("PROFILE_MISMATCH: cell voltage cannot be mapped to the pack profile")
        if self.reader.format != "xlsx" and self.reader.sheet:
            raise ValueError("Sheet is only supported for XLSX")
        if self.time.timezone:
            try:
                ZoneInfo(self.time.timezone)
            except ZoneInfoNotFoundError as exc:
                raise ValueError("Use an IANA timezone name") from exc
        return self


def load_mapping(path: Path):
    return Mapping.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


class BadRow(ValueError):
    def __init__(self, code, field):
        self.code, self.field = code, field
        super().__init__(f"{code}: {field}")


def records(path: Path, reader: Reader):
    if reader.format == "parquet":
        for index, row in enumerate(batch_rows(path), 2):
            yield index, row
        return
    if reader.format == "xlsx":
        book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
        try:
            if not reader.sheet and len(book.sheetnames) != 1:
                raise ValueError("Select the worksheet to import")
            worksheet = book[reader.sheet or book.sheetnames[0]]
            data = worksheet.values
            header = [str(v).strip() for v in next(data, ())]
            if not header or len(set(header)) != len(header):
                raise ValueError("Missing or duplicate worksheet columns")
            for index, cells in enumerate(data, 2):
                if any(cell is not None for cell in cells):
                    yield index, dict(zip(header, cells))
        finally:
            book.close()
        return
    with path.open(encoding=reader.encoding, newline="") as stream:
        reader = csv.DictReader(stream, delimiter=reader.delimiter, strict=True)
        if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError("Missing or duplicate CSV columns")
        for row in reader:
            yield reader.line_num, row


def batch_rows(path: Path):
    for batch in pq.ParquetFile(path).iter_batches(batch_size=4096):
        yield from batch.to_pylist()


def numeric(row, column, name, decimal, *, required=True):
    raw = row.get(column)
    if raw is None or str(raw).strip() == "":
        if required:
            raise BadRow("MISSING_FEATURE", name)
        return None
    try:
        val = float(str(raw).replace(decimal, ".") if isinstance(raw, str) else raw)
    except (ValueError, TypeError, OverflowError) as exc:
        raise BadRow("INVALID_VALUE", name) from exc
    if not math.isfinite(val):
        raise BadRow("INVALID_VALUE", name)
    return val or 0.0


def observation_time(value, mapping):
    if mapping.time.kind == "relative_seconds":
        number = numeric({0: value}, 0, mapping.time.column, mapping.reader.decimal)
        if not 0 <= number <= 3155760000:
            raise ValueError("Relative timestamp is outside the supported range")
        return number, None
    moment = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    if moment.tzinfo is None:
        if not mapping.time.timezone:
            raise ValueError("Timezone required")
        zone = ZoneInfo(mapping.time.timezone)
        first, second = moment.replace(tzinfo=zone, fold=0), moment.replace(tzinfo=zone, fold=1)
        if first.utcoffset() != second.utcoffset():
            raise ValueError("Ambiguous or nonexistent local time; supply an explicit offset")
        moment = first
    return None, utc(moment)


def key_values(row, names):
    values = [str(row.get(name) if row.get(name) is not None else "").strip() for name in names]
    if not all(values):
        raise BadRow("MISSING_REFERENCE", "series_keys")
    return values


def standardize(row, mapping: Mapping, locator: str, rules: dict):
    if None in row:
        raise BadRow("INVALID_VALUE", "unexpected_columns")
    chain = key_values(row, mapping.time.series_keys)
    series_id = canonical(chain)
    try:
        relative, event_time = observation_time(row.get(mapping.time.column), mapping)
    except (ValueError, TypeError, OverflowError) as exc:
        raise BadRow("INVALID_TIMESTAMP", mapping.time.column) from exc
    values = {}
    warnings = []
    for name in UNITS:
        raw = numeric(row, mapping.columns.get(name), name, mapping.reader.decimal, required=name in FEATURES)
        unit = mapping.units.get(name)
        if raw is None:
            warnings.append("MISSING_OPTIONAL_" + name.upper())
        elif unit in {"mV", "mA"}:
            raw /= 1000
        elif unit == "K":
            raw -= 273.15
        elif unit == "F":
            raw = (raw - 32) * 5 / 9
        elif unit == "percent":
            raw /= 100
        if name == "current_a" and raw is not None and mapping.current_convention == "positive_charge":
            raw = -raw
        if raw is not None and name in {"voltage_v", "temperature_c", "soc_fraction"}:
            bounds = {"voltage_v": (0, math.inf), "temperature_c": (-273.15, math.inf), "soc_fraction": (0, 1)}
            low, high = bounds[name]
            if not low <= raw <= high:
                raise BadRow("INVALID_VALUE", name)
        operating = rules.get("operating_ranges", {}).get(name)
        if operating and raw is not None and not operating[0] <= raw <= operating[1]:
            warnings.append("OUTSIDE_OPERATING_RANGE_" + name.upper())
        values[name] = raw
    active = str(row.get("fault_active", "")).lower() == "true"
    label = None
    if (mapping.label_policy == "simulated_normal" and mapping.source_type == "SIMULATED"
            and str(row.get("fault_active", "")).lower() == "false"
            and row.get("dataset_class") == "normal"
            and str(row.get("within_configured_limits")).lower() == "true"):
        label = "NORMAL"
    raw_id = mapping.columns.get("sample_id")
    sample_key = key_values(row, [raw_id])[0] if raw_id else locator
    family = digest({k: str(row.get(k, "")) for k in
                     ("vehicle_id", "drive_scenario", "seed", "parameter_set", "model_type")})
    vehicle = row.get(mapping.columns.get("vehicle_id"))
    pack_voltage = numeric(row, "pack_voltage_v", "pack_voltage_v", mapping.reader.decimal, required=False)
    sample = {"series_id": series_id, "source_time_s": relative, "event_time": event_time,
              "source_vehicle": str(vehicle).strip() if vehicle else None, **values,
              "quality_flags": canonical({"warnings": warnings, "original_units": mapping.units}),
              "dq_status": "VALID", "label": label, "label_scope": "SAMPLE" if label else "UNLABELED",
              "label_basis": "SIMULATED_SCENARIO" if label else None,
              "scenario_id": row.get("drive_scenario") or row.get("scenario"),
              "trace_family_id": family if mapping.source_type == "SIMULATED" else None,
              "pack_voltage_v_derived": pack_voltage, "fault_active": active}
    return sample, sample_key, warnings


SAMPLE_SCHEMA = pa.schema([
    ("dataset_version_id", pa.string()), ("source_id", pa.string()), ("source_type", pa.string()),
    ("profile_id", pa.string()), ("measurement_level", pa.string()), ("schema_version", pa.string()),
    ("raw_file_sha256", pa.string()), ("normalization_version", pa.string()),
    ("source_sample_id", pa.string()), ("raw_locator", pa.string()), ("ordinal", pa.int64()),
    ("series_id", pa.string()), ("source_vehicle", pa.string()), ("source_time_s", pa.float64()),
    ("event_time", pa.timestamp("us", tz="UTC")), ("voltage_v", pa.float64()),
    ("temperature_c", pa.float64()), ("current_a", pa.float64()), ("soc_fraction", pa.float64()),
    ("pack_voltage_v_derived", pa.float64()), ("quality_flags", pa.string()), ("dq_status", pa.string()),
    ("label", pa.string()), ("label_scope", pa.string()), ("label_basis", pa.string()),
    ("scenario_id", pa.string()), ("trace_family_id", pa.string()), ("fault_active", pa.bool_()),
])
ISSUE_SCHEMA = pa.schema([("raw_locator", pa.string()), ("related_locator", pa.string()),
                          ("code", pa.string()), ("field", pa.string()), ("raw_values", pa.string())])


def normalize(path: Path, dest: Path, mapping: Mapping, *, dataset_id=None, source_id=None, profile_id=None,
              raw_sha=None, rules=None, parent=None):
    dest.mkdir(parents=True, exist_ok=True)
    raw_sha = raw_sha or file_sha(path)
    rules = rules or {}
    scope = {"dataset_version_id": str(dataset_id) if dataset_id else None,
             "source_id": str(source_id) if source_id else None,
             "source_type": mapping.source_type, "profile_id": str(profile_id) if profile_id else None,
             "measurement_level": mapping.measurement_level, "schema_version": "1",
             "normalization_version": VERSION, "raw_file_sha256": raw_sha}
    counts, codes, classes = Counter(), Counter(), Counter()
    series = defaultdict(lambda: {"count": 0, "start": None, "end": None, "last": None})
    ids: dict[tuple, tuple] = {}
    logical = hashlib.sha256()
    good, bad = [], []
    with pq.ParquetWriter(dest / "samples.parquet", SAMPLE_SCHEMA) as good_writer, \
            pq.ParquetWriter(dest / "issues.parquet", ISSUE_SCHEMA) as bad_writer:
        def issue(code, field, original=None, raw=None):
            codes[code] += 1
            bad.append({"raw_locator": locator, "related_locator": original, "code": code, "field": field,
                        "raw_values": canonical({str(k): str(v)[:250] for k, v in list((raw or {}).items())[:35]})})

        for index, row in records(path, mapping.reader):
            counts["total"] += 1
            if counts["total"] > cfg.max_rows:
                raise ValueError("ROW_LIMIT_EXCEEDED")
            locator = f"{mapping.reader.sheet or mapping.reader.format}:{index}"
            try:
                sample, sample_key, warnings = standardize(row, mapping, locator, rules)
                identity = (sample["series_id"], sample_key)
                checksum = digest(sample)
                previous = ids.get(identity)
                if previous and previous[0] != checksum:
                    issue("DUPLICATE_CONFLICT", "sample_id", previous[1], row)
                    counts["invalid"] += 1
                elif previous:
                    issue("DUPLICATE", "sample_id", previous[1])
                    counts["duplicates"] += 1
                    counts["valid"] += 1
                else:
                    ids[identity] = (checksum, locator)
                    counts["valid"] += 1
                    moment = sample["source_time_s"] if sample["event_time"] is None else sample["event_time"]
                    s = series[sample["series_id"]]
                    if s["count"] and moment < s["last"]:
                        warnings.append("OUT_OF_ORDER")
                    s["start"] = min(s["start"], moment) if s["count"] else moment
                    s["end"] = max(s["end"], moment) if s["count"] else moment
                    s["last"] = moment
                    s["count"] += 1
                    s["vehicle"] = sample["source_vehicle"]
                    classes[sample["label"] or "UNLABELED"] += 1
                    for warning in warnings:
                        codes[warning] += 1
                    counts["warnings"] += bool(warnings)
                    # Fingerprint across serializers for the same row order and mapping semantics.
                    semantic = {k: round(v, 10) if isinstance(v, float) else v for k, v in sample.items()}
                    logical.update((canonical(semantic) + "\n").encode())
                    sample["quality_flags"] = canonical({"warnings": warnings, "original_units": mapping.units})
                    good.append({**scope, **sample, "raw_locator": locator, "ordinal": counts["total"],
                                 "source_sample_id": digest([mapping.source_code, raw_sha, *identity])})
            except BadRow as exc:
                counts["invalid"] += 1
                issue(exc.code, exc.field, raw=row)
            if len(good) >= 4096:
                good_writer.write_table(pa.Table.from_pylist(good, schema=SAMPLE_SCHEMA))
                good.clear()
            if len(bad) >= 4096:
                bad_writer.write_table(pa.Table.from_pylist(bad, schema=ISSUE_SCHEMA))
                bad.clear()
        good_writer.write_table(pa.Table.from_pylist(good, schema=SAMPLE_SCHEMA))
        bad_writer.write_table(pa.Table.from_pylist(bad, schema=ISSUE_SCHEMA))
    for stats in series.values():
        stats.pop("last")
    report = {"total_rows": counts["total"], "valid_rows": counts["valid"], "invalid_rows": counts["invalid"],
              "warning_rows": counts["warnings"], "duplicate_rows": counts["duplicates"],
              "unique_valid_rows": counts["valid"] - counts["duplicates"],
              "passed": counts["total"] > 0 and counts["invalid"] == 0,
              "codes": dict(codes), "series": dict(series), "label_counts": dict(classes),
              "logical_sha256": logical.hexdigest()}
    write_json(dest / "quality.json", report)
    manifest = {**scope, "mapping": mapping.model_dump(mode="json"), "rules": rules, "parent": parent,
                "counts": report, "input_name": path.name,
                "files": {name: file_sha(dest / name) for name in ("samples.parquet", "issues.parquet", "quality.json")}}
    write_json(dest / "manifest.json", manifest)
    return report


def verify_manifest(directory: Path):
    import json

    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf8"))
    if set(manifest.get("files", {})) != {"samples.parquet", "issues.parquet", "quality.json"}:
        raise ValueError("Dataset manifest is incomplete")
    if any(file_sha(directory / name) != sha for name, sha in manifest["files"].items()):
        raise ValueError("Dataset checksum mismatch")
    return manifest

