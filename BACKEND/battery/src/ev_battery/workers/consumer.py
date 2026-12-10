from collections import OrderedDict
import json
import logging
from math import isfinite
import time
from typing import Any, Literal
from uuid import UUID

from confluent_kafka import Consumer, KafkaException, TopicPartition
import numpy as np
import psycopg
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from ..config import canonical, cfg, digest, utc, utcnow
from ..db import audit, connect, heartbeat, j, one
from ev_battery_ml.runtime import LABEL_MAPPING, checked_model
from .broker import kafka_config
from .episodes import episode
from .normal_batch import persist_normal_batch

log = logging.getLogger(__name__)


class Envelope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["1"]
    run_id: UUID
    event_id: str = Field(min_length=1, max_length=128, pattern=r"^\S+$")
    source_id: UUID
    dataset_version_id: UUID
    profile_id: UUID
    source_sample_id: str = Field(min_length=1, max_length=128)
    vehicle_id: str = Field(min_length=1, max_length=64)
    battery_id: str = Field(min_length=1, max_length=64)
    measurement_level: Literal["CELL", "PACK"]
    source_type: Literal["SIMULATED", "PUBLIC_DATASET", "REAL_DEVICE"]
    is_replay: Literal[True]
    event_time: AwareDatetime
    sent_at: AwareDatetime | None = None
    source_time_s: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    voltage_v: Any = None
    temperature_c: Any = None
    current_a: Any = None
    soc_fraction: Any = None
    quality_flags: dict = Field(default_factory=dict)
    normalization_version: str = Field(default="1", min_length=1, max_length=50)
    raw_locator: str | None = Field(default=None, max_length=512)


class Contexts:
    def __init__(self):
        self.cache = OrderedDict()

    def get(self, conn, run_id):
        cached = self.cache.get(run_id)
        if cached is not None:
            self.cache.move_to_end(run_id)
            return cached
        row = one(conn, """SELECT r.*,m.artifact_uri,m.artifact_sha256,m.training_manifest,m.feature_schema,
                   m.label_mapping,p.config AS policy_config,b.validation_rules FROM replay_run r
                   JOIN model_version m USING(model_version_id,profile_id)
                   JOIN policy_version p USING(policy_version_id,profile_id)
                   JOIN battery_profile b USING(profile_id) WHERE r.run_id=%s""", (run_id,))
        if row:
            snap_type = row["config_snapshot"]["source_type"]
            row["targets"] = {(v["vehicle_id"], v["battery_id"]) for v in row["config_snapshot"]["mappings"]}
            row["input_source_type"] = snap_type
            self.cache[run_id] = row
            while len(self.cache) > 128:
                self.cache.popitem(last=False)
        return row


def safe_envelope(raw):
    try:
        data = json.loads(raw, parse_constant=lambda token: token)
        if isinstance(data, dict):
            return data
    except (ValueError, RecursionError):
        pass
    return None


def scope(conn, data):
    if not data:
        return None, None, {}
    try:
        run_id = UUID(str(data.get("run_id")))
    except (ValueError, TypeError):
        return None, None, {}
    run = one(conn, "SELECT config_snapshot FROM replay_run WHERE run_id=%s", (run_id,))
    if not run:
        return None, None, {}
    value = data.get("event_id")
    event_id = value if isinstance(value, str) and 0 < len(value) <= 128 else None
    snapshot = run["config_snapshot"]
    pair = next((m for m in snapshot["mappings"]
                 if m["vehicle_id"] == data.get("vehicle_id") and m["battery_id"] == data.get("battery_id")), None)
    details = {"run_id": run_id}
    if pair:
        details.update(vehicle_id=pair["vehicle_id"], battery_id=pair["battery_id"])
        try:
            details["event_time"] = utc(data.get("event_time"))
        except (TypeError, ValueError, AttributeError):
            pass
    return run_id, event_id, details


def quarantine(conn, coordinates, raw, code, field, *, run_id=None, event_id=None, stage="VALIDATION", details=None):
    conn.execute("""INSERT INTO quarantine_record(run_id,event_id,raw_envelope,kafka_topic,kafka_partition,kafka_offset,
                    error_code,reason,stage,details) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                 (run_id, event_id, raw.replace("\x00", "\\u0000"), *coordinates, code, field, stage, j(details or {})))


def observed(conn, coordinates, run_id, event_id, status):
    conn.execute("""INSERT INTO broker_observation(topic,partition_id,broker_offset,run_id,event_id,outcome)
                    VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""", (*coordinates, run_id, event_id, status))


def feature_error(event):
    for key, lo, hi, required in (("voltage_v", 0, float("inf"), True), ("temperature_c", -273.15, float("inf"), True),
                                  ("current_a", -float("inf"), float("inf"), False), ("soc_fraction", 0, 1, False)):
        val = event[key]
        if val is None:
            if required:
                return "MISSING_FEATURE", key
        else:
            try:
                numeric = type(val) in (float, int) and isfinite(val) and lo <= val <= hi
            except OverflowError:
                numeric = False
            if not numeric:
                return "INVALID_VALUE", key
            event[key] = float(val) or 0.0
    return None


def register_event(conn, e, checksum, status):
    conn.execute("""INSERT INTO event_registry(run_id,event_id,source_id,profile_id,vehicle_id,battery_id,
                    event_time,source_time_s,ingested_at,payload_sha256,raw_payload,processing_status,processed_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,transaction_timestamp(),%s,%s,%s,
                            GREATEST(transaction_timestamp(),clock_timestamp()))""",
                 (e["run_id"],e["event_id"],e["source_id"],e["profile_id"],e["vehicle_id"],e["battery_id"],
                  e["event_time"],e["source_time_s"],checksum,j(e),status))


def assess(run, event, force_failure):
    try:
        if force_failure and cfg.mode == "test":
            raise ValueError("Fixture failure")
        manifest = run["training_manifest"]
        model = checked_model(run["artifact_uri"], run["artifact_sha256"], manifest["profile_code"],
                              manifest.get("kind") == "fixture")
        label, votes, ms = model.predict(event["voltage_v"], event["temperature_c"])
        return "SUCCESS", label, votes, ms, None
    except Exception as exc:
        log.warning("Inference failed for model %s: %s", run["model_version_id"], type(exc).__name__)
        return "FAILED", None, {}, None, "IFD_INFERENCE_ERROR"


def parse_message(msg):
    raw = (msg.value() or b"").decode("utf8", errors="replace")
    data = safe_envelope(raw)
    try:
        envelope = Envelope.model_validate(data)
    except ValidationError as exc:
        code = "INVALID_TIMESTAMP" if any(
            entry["loc"] == ("event_time",) for entry in exc.errors(include_input=False)
        ) else "ENVELOPE_SCHEMA"
        return raw, data, None, code
    return raw, data, envelope, None


def matches_snapshot(envelope, run):
    return (run is not None and envelope.source_id == run["source_id"]
            and envelope.profile_id == run["profile_id"] and envelope.dataset_version_id == run["dataset_version_id"]
            and (envelope.vehicle_id,envelope.battery_id) in run["targets"]
            and envelope.source_type == run["input_source_type"]
            and envelope.measurement_level == run["config_snapshot"]["measurement_level"])


def prepare_assessments(conn, parsed, contexts, force_failure):
    if force_failure:
        return {}
    groups = {}
    for index, (_, _, envelope, _) in enumerate(parsed):
        if envelope is None:
            continue
        run = contexts.get(conn, envelope.run_id)
        if not matches_snapshot(envelope, run):
            continue
        features = {key: getattr(envelope, key) for key in ("voltage_v","temperature_c","current_a","soc_fraction")}
        if feature_error(features):
            continue
        groups.setdefault(run["model_version_id"], (run, []))[1].append((index, features))
    results = {}
    for run, items in groups.values():
        if len(items) <= 1:
            continue
        try:
            manifest = run["training_manifest"]
            model = checked_model(run["artifact_uri"], run["artifact_sha256"], manifest["profile_code"],
                                  manifest.get("kind") == "fixture")
            vector = np.array([(features["voltage_v"], features["temperature_c"]) for _, features in items],
                              dtype=np.float64)
            start = time.perf_counter_ns()
            votes, labels = model.predict_many(vector)
            elapsed = (time.perf_counter_ns() - start) / 1_000_000
            for position, (index, _) in enumerate(items):
                per_model = {name: LABEL_MAPPING[str(classes[position])] for name, classes in votes.items()}
                results[index] = ("SUCCESS", LABEL_MAPPING[str(labels[position])], per_model, elapsed, None)
        except Exception as exc:
            # Isolate row-level inference errors using the same single-sample path.
            log.warning("IFD group %s will be evaluated sample by sample: %s", run["model_version_id"], type(exc).__name__)
    return results


def save_assessment(conn, e, run, checksum, outcome, infer):
    status, label, votes, ms, reason = infer
    features = (e["voltage_v"], e["temperature_c"])
    member = (e["run_id"], e["event_id"], e["profile_id"], e["vehicle_id"], e["battery_id"])
    flags = flags_for(e,run)
    return one(conn, """
        WITH registered AS (
          INSERT INTO event_registry(run_id,event_id,source_id,profile_id,vehicle_id,battery_id,event_time,
              source_time_s,ingested_at,payload_sha256,raw_payload,processing_status,processed_at)
          VALUES (%s,%s,%s,%s,%s,%s,%s,%s,transaction_timestamp(),%s,%s,%s,
                  GREATEST(transaction_timestamp(),clock_timestamp()))
          RETURNING run_id,event_id
        ), stored AS (
          INSERT INTO telemetry(event_time,run_id,event_id,profile_id,vehicle_id,battery_id,voltage_v,temperature_c,
              current_a,soc_fraction,quality_flags,normalization_version)
          SELECT %s,run_id,event_id,%s,%s,%s,%s,%s,%s,%s,%s,%s FROM registered
          RETURNING run_id,event_id
        )
        INSERT INTO prediction(run_id,event_id,profile_id,vehicle_id,battery_id,model_version_id,
            input_snapshot,processing_status,predicted_label,model_votes,reason_code,inference_ms,evaluated_at)
        SELECT run_id,event_id,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,clock_timestamp() FROM stored
        RETURNING prediction_id,evaluated_at
        """,
        (e["run_id"],e["event_id"],e["source_id"],e["profile_id"],e["vehicle_id"],e["battery_id"],e["event_time"],
         e["source_time_s"],checksum,j(e),outcome,e["event_time"],*member[2:],*features,
         e["current_a"],e["soc_fraction"],j(flags),e["normalization_version"],*member[2:],run["model_version_id"],
         j(dict(zip(("voltage_v","temperature_c"),features))),status,label,j(votes),reason,ms))


def flags_for(e, run):
    flags = e["quality_flags"].copy()
    outside = [key for key, bounds in run["validation_rules"].get("operating_ranges", {}).items()
               if e.get(key) is not None and not bounds[0] <= e[key] <= bounds[1]]
    if outside:
        flags["outside_operating_range"] = outside
    return flags


def payload_for(envelope):
    event = envelope.model_dump(exclude={"sent_at"})
    event["event_time"] = utc(event["event_time"])
    invalid = feature_error(event)
    # PostgreSQL jsonb rejects U+0000. Valid JSON floating-point values must also be finite.
    if "\\u0000" in json.dumps(event, default=str):
        raise ValueError("NUL character")
    return event,invalid,digest(event)


def process(conn, coordinates, parsed, contexts, *, force_failure=False, infer=None):
    if one(conn, "SELECT 1 FROM broker_observation WHERE (topic,partition_id,broker_offset)=(%s,%s,%s)", coordinates):
        return None
    raw, data, envelope, code = parsed
    if envelope is None:
        run_id, event_id, details = scope(conn, data)
        quarantine(conn, coordinates, raw, code, "Invalid telemetry envelope", stage="SCHEMA", details=details)
        observed(conn, coordinates, run_id, event_id, "QUARANTINED")
        return None
    run_id, event_id = envelope.run_id, envelope.event_id
    run = contexts.get(conn, run_id)
    if not matches_snapshot(envelope, run):
        matched_run, matched_event, details = scope(conn, data)
        quarantine(conn, coordinates, raw, "PROFILE_MISMATCH", "Message differs from replay snapshot", stage="MAPPING",
                   details=details)
        observed(conn, coordinates, matched_run, matched_event, "QUARANTINED")
        return None
    try:
        e,invalid,checksum = payload_for(envelope)
    except (ValueError, RecursionError):
        quarantine(conn, coordinates, raw, "INVALID_VALUE", "Payload serialization failed", stage="SCHEMA",
                   details={"run_id":run_id,"vehicle_id":envelope.vehicle_id,"battery_id":envelope.battery_id,
                            "event_time":envelope.event_time})
        observed(conn, coordinates, run_id, event_id, "QUARANTINED")
        return None
    previous = one(conn,"SELECT payload_sha256 FROM event_registry WHERE run_id=%s AND event_id=%s", (run_id, event_id))
    if previous:
        duplicate = previous["payload_sha256"] == checksum
        if not duplicate:
            quarantine(conn, coordinates, raw, "DUPLICATE_CONFLICT", "Same event ID with changed payload",
                       run_id=run_id, event_id=event_id, details={"original": previous["payload_sha256"], "conflict": checksum})
            audit(conn, "EVENT_CONFLICT", "event_registry", f"{run_id}/{event_id}", after={"partition": coordinates[1],
                                                                                         "offset": coordinates[2]})
        observed(conn, coordinates, run_id, event_id, "DUPLICATE" if duplicate else "CONFLICT")
        return None
    if invalid:
        register_event(conn, e, checksum, "QUARANTINED")
        quarantine(conn, coordinates, raw, *invalid, run_id=run_id, event_id=event_id)
        observed(conn, coordinates, run_id, event_id, "QUARANTINED")
        episode(conn, e, run, None, None, run["policy_config"])
        return run_id, event_id, envelope.sent_at
    infer = infer or assess(run, e, force_failure)
    status, label = infer[:2]
    outcome = "PROCESSED" if status == "SUCCESS" else "FAILED"
    prediction = save_assessment(conn, e, run, checksum, outcome, infer)
    episode(conn, e, run, prediction, label, run["policy_config"])
    observed(conn, coordinates, run_id, event_id, outcome)
    return run_id, event_id, envelope.sent_at


def persist_messages(conn,messages,parsed,contexts,force_failure):
    predictions = prepare_assessments(conn, parsed, contexts, force_failure)
    timings, pending, identities = [], [], set()

    def ordinary(index):
        msg=messages[index]
        return process(conn,(msg.topic(),msg.partition(),msg.offset()),parsed[index],contexts,
                       force_failure=force_failure,infer=predictions.get(index))

    def flush():
        saved=persist_normal_batch(conn,pending)
        for item in pending:
            index=item["batch_index"]
            if index in saved:
                result=(item["run_id"],item["event_id"],parsed[index][2].sent_at)
            else:
                result=ordinary(index)
            if result:
                timings.append(result)
        pending.clear()
        identities.clear()

    for index, msg in enumerate(messages):
        envelope=parsed[index][2]
        prediction=predictions.get(index)
        if envelope is not None and prediction and prediction[1]=="NORMAL":
            key=(envelope.run_id,envelope.event_id)
            try:
                event,_,checksum=payload_for(envelope)
            except (ValueError,RecursionError):
                flush()
                result=ordinary(index)
                if result:
                    timings.append(result)
                continue
            if key in identities:
                flush()
            run=contexts.get(conn,envelope.run_id)
            identities.add(key)
            pending.append({**event,"batch_index":index,"payload_sha256":checksum,
                            "raw_payload":event,"quality_flags":flags_for(event,run),"model_version_id":run["model_version_id"],
                            "input_snapshot":{k:event[k] for k in ("voltage_v","temperature_c")},
                            "model_votes":prediction[2],"inference_ms":prediction[3],"topic":msg.topic(),
                            "partition_id":msg.partition(),"broker_offset":msg.offset()})
        else:
            flush()
            result=ordinary(index)
            if result:
                timings.append(result)
    flush()
    return timings


def persist_batch(conn, messages, contexts, *, after_db=None, force_failure=False):
    timings = []
    parsed = [parse_message(msg) for msg in messages]
    lock_keys = {
        key
        for _, _, envelope, _ in parsed
        if envelope is not None
        for key in (canonical(["event",envelope.run_id,envelope.event_id]),
                    canonical(["episode",envelope.run_id,envelope.vehicle_id,envelope.battery_id]))
    }
    with conn.transaction():
        if lock_keys:
            conn.execute("""SELECT pg_advisory_xact_lock(lock_id) FROM (
                SELECT DISTINCT hashtextextended(key,1475) AS lock_id
                FROM unnest(%s::text[]) AS ids(key) ORDER BY lock_id
                ) AS ranked""", (list(lock_keys),))
        timings = persist_messages(conn,messages,parsed,contexts,force_failure)
    commit_seen = utcnow()
    with conn.transaction(), conn.cursor() as cursor:
        cursor.executemany("""INSERT INTO event_timing(run_id,event_id,sent_at,commit_seen_at)
                              VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                           [(*item, commit_seen) for item in timings])
    if after_db:
        after_db()


def kafka_consumer(group=None):
    consumer = Consumer({**kafka_config(), "group.id": group or cfg.group,
                         "enable.auto.commit": False, "enable.auto.offset.store": False,
                         "auto.offset.reset": "earliest", "fetch.wait.max.ms": 25,
                         "max.poll.interval.ms": 300000})
    consumer.subscribe([cfg.topic])
    return consumer


def commit_batch(consumer, messages):
    latest = {}
    for msg in messages:
        key = (msg.topic(), msg.partition())
        latest[key] = max(msg.offset() + 1, latest.get(key, 0))
    if latest:
        response = consumer.commit(offsets=[TopicPartition(*key, offset) for key, offset in latest.items()], asynchronous=False)
        if any(p.error is not None for p in response or []):
            raise KafkaException(next(p.error for p in response if p.error is not None))


def work_consumer(worker_name="consumer"):
    while True:
        consumer = kafka_consumer()
        try:
            with connect(autocommit=True) as conn:
                contexts = Contexts()
                ping_at = 0.0
                while True:
                    received = consumer.consume(num_messages=24, timeout=0.1)
                    for msg in received:
                        if msg.error():
                            raise KafkaException(msg.error())
                    if received:
                        for attempt in range(3):
                            try:
                                persist_batch(conn, received, contexts)
                                break
                            except (psycopg.errors.SerializationFailure, psycopg.errors.DeadlockDetected):
                                if attempt == 2:
                                    raise
                                time.sleep(0.1 * (attempt + 1))
                        commit_batch(consumer, received)
                    if time.monotonic() > ping_at:
                        heartbeat(conn, worker_name, partitions=len(consumer.assignment()), group=cfg.group)
                        ping_at = time.monotonic() + 3
        except (KafkaException, psycopg.Error):
            log.exception("Consumer will rejoin from the last committed Kafka offset")
            time.sleep(1)
        finally:
            consumer.close()

