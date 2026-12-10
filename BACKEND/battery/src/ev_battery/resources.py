from datetime import datetime
from pathlib import Path
from uuid import uuid4
import hashlib
import os
import tempfile

from .auth import error
from .config import asset, cfg, digest, file_sha, utcnow
from .data.normalize import Mapping, verify_manifest
from .db import audit, j, one, rows


def exists(conn, table, key, value):
    # Table and key are literal names passed by endpoints.
    item = one(conn, f"SELECT * FROM {table} WHERE {key}=%s", (value,))
    if not item:
        raise error(404, "NOT_FOUND", "Resource was not found")
    return item


def source_profile(conn, mapping: Mapping):
    profile = one(conn, "SELECT * FROM battery_profile WHERE is_active AND profile_code=%s", (mapping.profile_code,))
    if not profile or profile["measurement_level"] != mapping.measurement_level:
        raise error(422, "PROFILE_MISMATCH", "Source mapping must match an active battery profile")
    return profile


def create_source(conn, mapping, actor, request_id=None):
    profile = source_profile(conn, mapping)
    result = one(conn, """INSERT INTO data_source(source_code,source_name,source_type,profile_id,mapping_config,created_by)
                           VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""",
                 (mapping.source_code, mapping.source_name, mapping.source_type, profile["profile_id"],
                  j(mapping.model_dump(mode="json")), actor))
    audit(conn, "CREATE_SOURCE", "data_source", result["source_id"], actor=actor, request=request_id,
          after={"revision": 1, "source_code": mapping.source_code})
    return result


def upload(stream, extension: str):
    base = asset("incoming")
    base.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=base, suffix=".part")
    total, sha = 0, hashlib.sha256()
    try:
        with os.fdopen(fd, "wb") as output:
            while chunk := stream.read(1024 * 1024):
                total += len(chunk)
                if total > cfg.max_bytes:
                    raise error(413, "UPLOAD_LIMIT", "The file exceeds the upload limit")
                sha.update(chunk)
                output.write(chunk)
        if not total:
            raise error(422, "EMPTY_UPLOAD", "Upload a file with a header and data")
        temp = Path(temp)
        ref = sha.hexdigest()
        dest = asset(f"bronze/{ref}/raw{extension}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            os.replace(temp, dest)
        elif file_sha(dest) != ref:
            raise error(409, "BRONZE_CHECKSUM", "Stored input failed checksum verification")
        return ref, dest.relative_to(cfg.storage).as_posix()
    finally:
        Path(temp).unlink(missing_ok=True)


def idempotent(conn, actor, endpoint, key, request_body):
    if not key:
        return None
    if not 1 <= len(key) <= 180 or key.strip() != key:
        raise error(422, "INVALID_IDEMPOTENCY_KEY", "Use 1 to 180 characters without leading or trailing spaces")
    checksum = digest(request_body)
    created = one(conn,
                  """INSERT INTO idempotency_request(actor_id,endpoint,request_key,body_sha256)
                     VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING request_key""",
                  (actor, endpoint, key, checksum))
    if created:
        return None
    previous = one(conn, """SELECT body_sha256,response FROM idempotency_request
                            WHERE actor_id=%s AND endpoint=%s AND request_key=%s""", (actor, endpoint, key))
    if previous["body_sha256"] != checksum:
        raise error(409, "IDEMPOTENCY_CONFLICT", "The idempotency key was used with different content")
    return previous["response"]


def remember(conn, actor, endpoint, key, response):
    if key:
        conn.execute("""UPDATE idempotency_request SET response=%s
                        WHERE actor_id=%s AND endpoint=%s AND request_key=%s""", (j(response), actor, endpoint, key))


def enqueue_import(conn, *, source_id, dataset_name, version_tag, filename, sha, raw_ref, sheet, actor, key=None,
                   request_id=None):
    request_body = {"source_id": source_id, "dataset_name": dataset_name, "version_tag": version_tag,
                    "sha256": sha, "sheet": sheet, "format": Path(filename).suffix.lower()}
    previous = idempotent(conn, actor, "import", key, request_body)
    if previous:
        return previous
    source = exists(conn, "data_source", "source_id", source_id)
    if source["status"] != "ACTIVE":
        raise error(409, "SOURCE_INACTIVE", "Only active sources can import")
    mapping = Mapping.model_validate(source["mapping_config"])
    if mapping.reader.format != Path(filename).suffix.lower().lstrip("."):
        raise error(415, "FORMAT_MISMATCH", "The file does not match the source reader")
    if sheet:
        if mapping.reader.format != "xlsx":
            raise error(422, "SHEET_UNSUPPORTED", "Sheet applies to workbooks")
        mapping.reader.sheet = sheet
    profile = source_profile(conn, mapping)
    dataset_id = uuid4()
    storage = f"silver/{dataset_id}"
    manifest_plan = {"manifest_uri": f"{storage}/manifest.json", "raw_ref": raw_ref, "original_file": Path(filename).name,
                     "raw_sha256": sha, "source_revision": source["config_revision"]}
    conn.execute("""INSERT INTO dataset_version(dataset_version_id,source_id,profile_id,dataset_name,version_tag,
                    storage_uri,checksum_sha256,schema_version,source_config_snapshot,manifest,created_by)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                 (dataset_id, source_id, profile["profile_id"], dataset_name, version_tag, storage, sha,
                  profile["schema_version"], j(mapping.model_dump(mode="json")), j(manifest_plan), actor))
    job = one(conn, """INSERT INTO background_job(job_type,requested_by,dataset_version_id,parameters)
                       VALUES ('IMPORT',%s,%s,%s) RETURNING job_id""",
              (actor, dataset_id, j({"schema_version": "1", "mapping_revision": source["config_revision"]})))
    result = {"dataset_version_id": str(dataset_id), "job_id": str(job["job_id"]), "status": "PENDING",
              "status_url": f"/api/v1/jobs/{job['job_id']}"}
    remember(conn, actor, "import", key, result)
    audit(conn, "QUEUE_IMPORT", "dataset_version", dataset_id, actor=actor, request=request_id, after=manifest_plan)
    return result


def quality(conn, dataset_id):
    return one(conn, """SELECT * FROM quality_report WHERE dataset_version_id=%s
                        ORDER BY checked_at DESC,report_id DESC LIMIT 1""", (dataset_id,))


def publish(conn, dataset_id, actor, request_id=None):
    dataset = one(conn, "SELECT * FROM dataset_version WHERE dataset_version_id=%s FOR UPDATE", (dataset_id,))
    if not dataset:
        raise error(404, "NOT_FOUND", "Dataset version was not found")
    if dataset["status"] == "PUBLISHED":
        return dataset
    report = quality(conn, dataset_id)
    if dataset["status"] != "READY" or not report or not report["passed"]:
        raise error(409, "DATASET_NOT_READY", "Publishing requires a READY dataset and passing quality report")
    try:
        manifest = verify_manifest(asset(dataset["storage_uri"]))
        if manifest["raw_file_sha256"] != dataset["checksum_sha256"] or manifest["dataset_version_id"] != str(dataset_id):
            raise ValueError("Manifest version mismatch")
    except (ValueError, OSError, KeyError) as exc:
        raise error(409, "DATASET_ARTIFACT_INVALID", "Normalized assets failed verification") from exc
    audit(conn, "PUBLISH_DATASET", "dataset_version", dataset_id, actor=actor, request=request_id,
          before={"status": "READY"}, after={"status": "PUBLISHED", "report_id": report["report_id"]})
    return one(conn, """UPDATE dataset_version SET status='PUBLISHED',published_at=clock_timestamp()
                        WHERE dataset_version_id=%s RETURNING *""", (dataset_id,))


def enqueue_replay(conn, payload, actor, key=None, request_id=None, *, benchmark=None):
    from ev_battery_ml.runtime import load_model

    previous = idempotent(conn, actor, "replay", key, payload)
    if previous:
        return previous
    dataset = exists(conn, "dataset_version", "dataset_version_id", payload["dataset_version_id"])
    if dataset["status"] != "PUBLISHED":
        raise error(409, "DATASET_NOT_PUBLISHED", "Replay requires a published dataset")
    if "REPLAY" not in dataset["source_config_snapshot"]["purposes"]:
        raise error(409, "PURPOSE_DENIED", "This source is not approved for replay")
    profile_id = dataset["profile_id"]
    model_id, policy_id = payload.get("model_version_id"), payload.get("policy_version_id")
    if payload.get("use_default"):
        binding = one(conn, "SELECT * FROM runtime_binding WHERE profile_id=%s FOR SHARE", (profile_id,))
        if not binding:
            raise error(409, "BINDING_MISSING", "Configure default versions or select explicit versions")
        model_id, policy_id = binding["model_version_id"], binding["policy_version_id"]
    if not (model_id and policy_id):
        raise error(422, "VERSIONS_REQUIRED", "Choose model and policy versions or defaults")
    model = one(conn, "SELECT * FROM model_version WHERE model_version_id=%s AND profile_id=%s AND status='VALIDATED' FOR SHARE",
                (model_id, profile_id))
    policy = one(conn, "SELECT * FROM policy_version WHERE policy_version_id=%s AND profile_id=%s AND status='PUBLISHED' FOR SHARE",
                 (policy_id, profile_id))
    if not model or not policy:
        raise error(409, "INCOMPATIBLE_VERSION", "Choose validated model and published policy for this profile")
    try:
        load_model(model)
        manifest = verify_manifest(asset(dataset["storage_uri"]))
    except (OSError, KeyError, ValueError, RuntimeError) as exc:
        raise error(409, "ARTIFACT_INVALID", "Model or dataset artifact failed verification") from exc
    mappings = payload["mappings"]
    series = manifest["counts"]["series"]
    unique = set()
    expected = 0
    planned_limit = payload.get("max_rows")
    pairs = set()
    for pair in mappings:
        key_tuple = (pair["series_id"], pair["vehicle_id"], pair["battery_id"])
        vehicle_pair = key_tuple[1:]
        if key_tuple in unique or vehicle_pair in pairs or pair["series_id"] not in series:
            raise error(422, "INVALID_SERIES", "Choose one valid source series per distinct vehicle and battery pair")
        unique.add(key_tuple)
        pairs.add(vehicle_pair)
        member = one(conn, """
            SELECT 1 FROM vehicle v CROSS JOIN battery b WHERE v.vehicle_id=%s AND b.battery_id=%s
              AND b.profile_id=%s AND v.status='ACTIVE' AND b.status='ACTIVE'""",
                     (pair["vehicle_id"], pair["battery_id"], profile_id))
        if not member:
            raise error(422, "INVALID_VEHICLE_BATTERY", "The target vehicle or battery profile is invalid")
        count = series[pair["series_id"]]["count"]
        expected += min(count, planned_limit) if planned_limit else count
    if benchmark:
        expected = benchmark["planned"]
    snapshot = {"schema_version": "1", "anchor": payload.get("anchor") or utcnow(), "mappings": mappings,
                "expected": expected, "max_rows_per_series": planned_limit, "dataset_version_id": dataset["dataset_version_id"],
                "model_version_id": model_id, "policy_version_id": policy_id, "profile_id": profile_id,
                "source_type": dataset["source_config_snapshot"]["source_type"],
                "measurement_level": dataset["source_config_snapshot"]["measurement_level"],
                "speed": payload["speed"], "benchmark": benchmark}
    job = one(conn, """INSERT INTO background_job(job_type,requested_by,dataset_version_id,parameters)
                       VALUES ('REPLAY',%s,%s,%s) RETURNING job_id""",
              (actor, dataset["dataset_version_id"], j({"expected": expected, "mode": "BENCHMARK" if benchmark else "REPLAY"})))
    run = one(conn, """INSERT INTO replay_run(job_id,dataset_version_id,source_id,profile_id,model_version_id,
                        policy_version_id,replay_speed,config_snapshot,requested_by,rerun_of)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING run_id""",
              (job["job_id"], dataset["dataset_version_id"], dataset["source_id"], profile_id, model_id, policy_id,
               payload["speed"], j(snapshot), actor, payload.get("rerun_of")))
    result = {"run_id": str(run["run_id"]), "job_id": str(job["job_id"]), "status": "CREATED",
              "status_url": f"/api/v1/replay-runs/{run['run_id']}"}
    remember(conn, actor, "replay", key, result)
    audit(conn, "CREATE_REPLAY", "replay_run", run["run_id"], actor=actor, request=request_id,
          after={"model_version_id": model_id, "policy_version_id": policy_id, "expected": expected, "anchor": snapshot["anchor"]})
    return result


def counters(conn, run_id):
    result = one(conn, """SELECT count(*) AS broker_ack,
      count(*) FILTER(WHERE e.processing_status IN ('PROCESSED','QUARANTINED','FAILED') OR
        (e.event_id IS NULL AND o.outcome IN ('QUARANTINED','FAILED'))) AS reconciled,
      count(*) FILTER(WHERE e.processing_status='PROCESSED') AS processed,
      count(*) FILTER(WHERE e.processing_status='QUARANTINED' OR
        (e.event_id IS NULL AND o.outcome='QUARANTINED')) AS quarantined,
      count(*) FILTER(WHERE e.processing_status='FAILED' OR
        (e.event_id IS NULL AND o.outcome='FAILED')) AS failed
      FROM broker_ack b LEFT JOIN event_registry e USING(run_id,event_id)
      LEFT JOIN broker_observation o ON o.topic=%s AND o.partition_id=b.partition_id AND o.broker_offset=b.broker_offset
      WHERE b.run_id=%s""", (cfg.topic, run_id))
    result["backlog"] = result["broker_ack"] - result["reconciled"]
    result.update(one(conn, """SELECT count(*) FILTER(WHERE outcome='DUPLICATE') AS duplicates,
                                count(*) FILTER(WHERE outcome='CONFLICT') AS conflicts
                                FROM broker_observation WHERE run_id=%s""", (run_id,)))
    return result

