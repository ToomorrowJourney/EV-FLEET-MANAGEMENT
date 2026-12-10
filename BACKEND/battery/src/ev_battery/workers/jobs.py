from datetime import datetime, timedelta
import json
import logging
import os
from pathlib import Path
import time
from uuid import uuid4

import duckdb
import psycopg

from ..config import asset, cfg, digest, file_sha, utc, utcnow
from ..data.normalize import Mapping, VERSION, normalize, verify_manifest
from ..db import audit, connect, heartbeat, j, one, rows
from .broker import Sender, ack_batch, ensure_topic

log = logging.getLogger(__name__)


def claim(conn, job_type):
    with conn.transaction():
        candidates = rows(conn, """SELECT * FROM background_job WHERE job_type=%s
                       AND (status='PENDING' OR (status='RUNNING' AND lease_until<clock_timestamp()))
                       AND COALESCE(parameters->>'mode','')<>'BENCHMARK'
                       ORDER BY created_at LIMIT 8 FOR UPDATE SKIP LOCKED""", (job_type,))
        for job in candidates:
            locked = one(conn, "SELECT pg_try_advisory_lock(hashtextextended(%s, 147)) AS locked",
                         (str(job["job_id"]),))["locked"]
            if locked:
                return one(conn, """UPDATE background_job SET status='RUNNING',
                       started_at=COALESCE(started_at,clock_timestamp()),attempt_count=attempt_count+1,
                       lease_until=clock_timestamp()+interval '20 seconds' WHERE job_id=%s RETURNING *""",
                           (job["job_id"],))
    return None


def finish(conn, job, state, *, uri=None, code=None, error=None):
    conn.execute("""UPDATE background_job SET status=%s,progress_percent=100,finished_at=clock_timestamp(),
                   lease_until=NULL,result_uri=%s,error_code=%s,error_message=%s WHERE job_id=%s""",
                 (state, uri, code, error, job["job_id"]))


def reject_import(conn, dataset, job, exc):
    reason = str(exc)[:350]
    with conn.transaction():
        conn.execute("UPDATE dataset_version SET status='REJECTED' WHERE dataset_version_id=%s",
                     (dataset["dataset_version_id"],))
        conn.execute("""INSERT INTO quality_report(dataset_version_id,validator_version,rules_snapshot,total_rows,
                         valid_rows,invalid_rows,warning_rows,passed,details)
                         VALUES (%s,%s,%s,0,0,0,0,false,%s)""",
                     (dataset["dataset_version_id"], VERSION, j(dataset["source_config_snapshot"]),
                      j({"codes": {"IMPORT_READ_ERROR": 1}, "reason": reason})))
        finish(conn, job, "FAILED", code="IMPORT_READ_ERROR", error=reason)
        audit(conn, "VALIDATION_REJECTED", "dataset_version", dataset["dataset_version_id"],
              after={"code": "IMPORT_READ_ERROR"})


def import_job(conn, job):
    dataset = one(conn, """SELECT d.*,p.validation_rules FROM dataset_version d JOIN battery_profile p USING(profile_id)
                           WHERE dataset_version_id=%s""", (job["dataset_version_id"],))
    conn.execute("UPDATE dataset_version SET status='VALIDATING' WHERE dataset_version_id=%s AND status='DRAFT'",
                 (dataset["dataset_version_id"],))
    target = asset(dataset["storage_uri"])
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        if not target.exists():
            source = asset(dataset["manifest"]["raw_ref"])
            if file_sha(source) != dataset["checksum_sha256"]:
                raise ValueError("Input checksum mismatch")
            stage = target.parent / f".staging-{target.name}-{uuid4()}"
            normalize(source, stage, Mapping.model_validate(dataset["source_config_snapshot"]),
                      dataset_id=dataset["dataset_version_id"], source_id=dataset["source_id"],
                      profile_id=dataset["profile_id"], raw_sha=dataset["checksum_sha256"],
                      rules=dataset["validation_rules"])
            os.replace(stage, target)
        manifest = verify_manifest(target)
        if manifest["dataset_version_id"] != str(dataset["dataset_version_id"]) or manifest["raw_file_sha256"] != dataset["checksum_sha256"]:
            raise ValueError("Imported dataset no longer matches its version")
    except (ValueError, OSError, KeyError, TypeError, __import__("csv").Error, __import__("zipfile").BadZipFile) as exc:
        reject_import(conn, dataset, job, exc)
        return
    report = manifest["counts"]
    with conn.transaction():
        conn.execute("""INSERT INTO quality_report(dataset_version_id,validator_version,rules_snapshot,total_rows,
                         valid_rows,invalid_rows,warning_rows,passed,details)
                         VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                     (dataset["dataset_version_id"], VERSION, j(dataset["validation_rules"]),
                      report["total_rows"], report["valid_rows"], report["invalid_rows"], report["warning_rows"],
                      report["passed"], j({**report, "normalization_manifest_sha256": file_sha(target/"manifest.json")})))
        status = "READY" if report["passed"] else "REJECTED"
        conn.execute("UPDATE dataset_version SET status=%s WHERE dataset_version_id=%s",
                     (status, dataset["dataset_version_id"]))
        finish(conn, job, "SUCCEEDED", uri=dataset["manifest"]["manifest_uri"])
        audit(conn, "VALIDATE_DATASET", "dataset_version", dataset["dataset_version_id"],
              after={"status": status, "valid": report["valid_rows"], "invalid": report["invalid_rows"]})


def replay_rows(path: Path, mappings, cap):
    with duckdb.connect(config={"threads": 2}) as duck:
        duck.execute("""CREATE TEMP TABLE replay_mapping(series_id VARCHAR, vehicle_id VARCHAR,battery_id VARCHAR)""")
        duck.executemany("INSERT INTO replay_mapping VALUES (?,?,?)",
                         [(m["series_id"], m["vehicle_id"], m["battery_id"]) for m in mappings])
        cur = duck.execute("""
            WITH selected AS (
                SELECT s.*,m.vehicle_id,m.battery_id,
                       COALESCE(s.source_time_s,epoch(s.event_time)) AS relative_tick
                FROM read_parquet(?) s JOIN replay_mapping m USING (series_id)
                QUALIFY row_number() OVER(PARTITION BY m.vehicle_id,m.battery_id ORDER BY
                    COALESCE(s.source_time_s,epoch(s.event_time)),s.ordinal)<=?
            )
            SELECT *,relative_tick-min(relative_tick) OVER(PARTITION BY vehicle_id,battery_id) AS delay
            FROM selected ORDER BY delay,vehicle_id,battery_id,ordinal
            """, [str(path), cap or cfg.max_rows])
        columns = [item[0] for item in cur.description]
        while batch := cur.fetchmany(1024):
            for record in batch:
                yield dict(zip(columns, record))


def message_for(run, row, *, repeat=0, simulated_time=None):
    snapshot = run["config_snapshot"]
    event_time = simulated_time or row["event_time"] or (utc(snapshot["anchor"]) + timedelta(seconds=row["source_time_s"]))
    return {"schema_version": "1", "run_id": str(run["run_id"]), "source_id": str(run["source_id"]),
            "dataset_version_id": str(run["dataset_version_id"]), "profile_id": str(run["profile_id"]),
            "source_type": snapshot["source_type"], "is_replay": True, "measurement_level": snapshot["measurement_level"],
            "event_id": digest([run["dataset_version_id"], row["source_sample_id"], row["vehicle_id"], row["battery_id"], repeat]),
            "source_sample_id": row["source_sample_id"], "event_time": event_time,
            "source_time_s": row["source_time_s"], "vehicle_id": row["vehicle_id"], "battery_id": row["battery_id"],
            "voltage_v": row["voltage_v"], "temperature_c": row["temperature_c"], "current_a": row["current_a"],
            "soc_fraction": row["soc_fraction"], "quality_flags": json.loads(row["quality_flags"]),
            "normalization_version": row["normalization_version"], "raw_locator": row["raw_locator"]}


def update_replay_progress(conn, job, run, sender):
    with conn.transaction():
        ack_batch(conn, run["run_id"], sender.drained())
        expected = run["config_snapshot"]["expected"]
        conn.execute("""UPDATE background_job SET lease_until=clock_timestamp()+interval '20 seconds',
                       progress_percent=LEAST(100, 100.0*(SELECT count(*) FROM broker_ack WHERE run_id=%s)/%s)
                       WHERE job_id=%s""", (run["run_id"], expected, job["job_id"]))
        heartbeat(conn, "replay", run_id=run["run_id"])
    if sender.errors:
        raise TimeoutError("Kafka did not acknowledge every batch record")


def replay_job(conn, job):
    run = one(conn, """SELECT r.*,d.storage_uri FROM replay_run r JOIN dataset_version d USING(dataset_version_id)
                      WHERE r.job_id=%s""", (job["job_id"],))
    snapshot = run["config_snapshot"]
    conn.execute("""UPDATE replay_run SET status=CASE WHEN status='CREATED' THEN 'RUNNING' ELSE status END,
                    started_at=COALESCE(started_at,clock_timestamp()) WHERE run_id=%s""", (run["run_id"],))
    confirmed = {r["ordinal"] for r in rows(conn, "SELECT ordinal FROM broker_ack WHERE run_id=%s", (run["run_id"],))}
    sender = Sender()
    status = run["status"]
    start = time.monotonic()
    first_delay = None
    last_update = start
    pending = 0
    stop_check = 0.0
    for ordinal, row in enumerate(replay_rows(asset(run["storage_uri"]) / "samples.parquet", snapshot["mappings"],
                                             snapshot.get("max_rows_per_series"))):
        if ordinal in confirmed:
            continue
        if first_delay is None:
            first_delay = row["delay"]
        goal = start + (row["delay"] - first_delay) / float(run["replay_speed"])
        while True:
            now = time.monotonic()
            if now >= stop_check:
                status = one(conn, "SELECT status FROM replay_run WHERE run_id=%s", (run["run_id"],))["status"]
                stop_check = now + 0.1
            if status == "STOP_REQUESTED":
                break
            if pending >= 128 or now - last_update >= 1.0:
                update_replay_progress(conn, job, run, sender)
                pending, last_update = 0, time.monotonic()
            remaining = goal - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(0.05, remaining))
        if status == "STOP_REQUESTED":
            break
        sender.send(ordinal, message_for(run, row))
        pending += 1
    update_replay_progress(conn, job, run, sender)
    with conn.transaction():
        state = one(conn, "SELECT status FROM replay_run WHERE run_id=%s FOR UPDATE", (run["run_id"],))["status"]
        stopped = state == "STOP_REQUESTED"
        final = "STOPPED" if stopped else "COMPLETED"
        conn.execute("UPDATE replay_run SET status=%s,ended_at=clock_timestamp() WHERE run_id=%s", (final, run["run_id"]))
        finish(conn, job, "CANCELLED" if stopped else "SUCCEEDED")
        audit(conn, "FINISH_REPLAY", "replay_run", run["run_id"], after={"status": final})


def run_once(kind):
    func = {"IMPORT": import_job, "REPLAY": replay_job}[kind]
    with connect(autocommit=True) as conn:
        heartbeat(conn, kind.lower())
        job = claim(conn, kind)
        if not job:
            return False
        try:
            func(conn, job)
        except (psycopg.OperationalError, TimeoutError):
            # Reclaim after lease expiry, and resume from confirmed event IDs or the manifest.
            log.exception("Infrastructure failure running %s", kind)
        except Exception as exc:
            log.exception("Job failed for %s", kind)
            with conn.transaction():
                if kind == "REPLAY":
                    conn.execute("""UPDATE replay_run SET status='FAILED',ended_at=clock_timestamp()
                                    WHERE job_id=%s AND started_at IS NOT NULL""", (job["job_id"],))
                    finish(conn, job, "FAILED", code="JOB_FAILED", error=type(exc).__name__)
                else:
                    dataset = {"dataset_version_id": job["dataset_version_id"], "source_config_snapshot": {}}
                    reject_import(conn, dataset, job, exc)
        return True


def work_jobs(kind=None):
    ensure_topic()
    while True:
        try:
            for job_type in (kind,) if kind else ("IMPORT", "REPLAY"):
                run_once(job_type)
        except psycopg.OperationalError:
            log.exception("Cannot claim job")
        time.sleep(0.25)

