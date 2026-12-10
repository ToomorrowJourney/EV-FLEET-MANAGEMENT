import base64
from datetime import timedelta
import json
from uuid import UUID

from .auth import error
from .config import canonical, utc, utcnow
from .db import one, rows


def range_of(start, end, *, default_recent=False):
    floor = utc(start) if start else None
    ceiling = utc(end) if end else None
    if default_recent:
        ceiling = ceiling or utcnow()
        floor = floor or ceiling - timedelta(hours=24)
    if floor and ceiling and (ceiling <= floor or ceiling - floor > timedelta(days=31)):
        raise error(422, "INVALID_TIME_RANGE", "Use a positive UTC window of at most 31 days")
    return floor, ceiling


def encode_cursor(stamp, key):
    return base64.urlsafe_b64encode(canonical([stamp, key]).encode()).decode().rstrip("=")


def decode_cursor(encoded, uuid=False):
    try:
        if len(encoded) > 256:
            raise ValueError("Cursor size")
        time_value, key = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
        if not isinstance(key, str) or not key or len(key) > 128:
            raise ValueError("Cursor key")
        return utc(time_value), UUID(key) if uuid else key
    except (ValueError, TypeError, UnicodeError, AttributeError) as exc:
        raise error(422, "INVALID_CURSOR", "Use the cursor returned by the previous page") from exc


def where_equal(filters, values):
    clauses, keys = [], []
    for name, value in zip(filters, values):
        if value is not None:
            clauses.append(f"{name}=%s")
            keys.append(value)
    return clauses, keys


def query_results(conn, kind, *, vehicle, battery, run_id, version, policy, start, end, include_replay, limit, cursor):
    pred = kind == "predictions"
    columns = "p.*,e.event_time" if pred else "t.*"
    table = "prediction p" if pred else "telemetry t"
    key = "p.prediction_id" if pred else "e.run_id::text || '/' || e.event_id"
    source = "e.raw_payload->>'source_type' AS source_type, e.raw_payload->>'is_replay'='true' AS is_replay"
    clauses, args = where_equal(("e.vehicle_id","e.battery_id","e.run_id","r.model_version_id","r.policy_version_id"),
                               (vehicle,battery,run_id,version,policy))
    for operator, value in ((">=", start), ("<", end)):
        if value:
            clauses.append(f"e.event_time{operator}%s")
            args.append(value)
    if not include_replay:
        clauses.append("COALESCE(e.raw_payload->>'is_replay','true')='false'")
    if cursor:
        clauses.append(f"(e.event_time,({key}))<(%s,%s)")
        args.extend(decode_cursor(cursor, uuid=pred))
    condition = " AND ".join(clauses) if clauses else "true"
    interim = rows(conn, f"""SELECT {columns},{source},r.policy_version_id,({key}) AS page_key
                             FROM {table} JOIN event_registry e USING(run_id,event_id)
                             JOIN replay_run r USING(run_id) WHERE {condition}
                             ORDER BY e.event_time DESC,({key}) DESC LIMIT %s""", [*args, limit+1])
    output = interim[:limit]
    next_cursor = encode_cursor(output[-1]["event_time"], output[-1]["page_key"]) if len(interim) > limit else None
    for item in output:
        item.pop("page_key")
    return {"items": output, "next_cursor": next_cursor}


def assessments(conn, *, vehicle, battery, allowed_batteries, start, end, include_replay, limit, cursor):
    as_of = utcnow()
    clauses = ["e.vehicle_id=%s", "e.event_time>=%s", "e.event_time<%s"]
    params = [vehicle, start, end]
    if not include_replay:
        clauses.append("e.raw_payload->>'is_replay'='false' AND e.raw_payload->>'source_type'='REAL_DEVICE'")
    if battery:
        clauses.append("e.battery_id=%s")
        params.append(battery)
    if allowed_batteries is not None:
        clauses.append("e.battery_id=ANY(%s)")
        params.append(allowed_batteries)
    condition = " AND ".join(clauses)
    core = f"""
        FROM event_registry e JOIN replay_run r USING(run_id)
        JOIN battery_profile b ON e.profile_id=b.profile_id
        LEFT JOIN LATERAL (
          SELECT p.prediction_id,p.attempt_no,p.processing_status AS inference_status,p.reason_code,p.inference_ms,
                 p.predicted_label,p.evaluated_at
          FROM prediction p WHERE p.run_id=e.run_id AND p.event_id=e.event_id AND p.model_version_id=r.model_version_id
          ORDER BY p.attempt_no DESC,p.prediction_id DESC LIMIT 1
        ) p ON true WHERE {condition}
    """
    latest = one(conn, f"""SELECT e.event_time,COALESCE((b.validation_rules->>'freshness_seconds')::int,120) AS threshold
                        {core} AND p.inference_status='SUCCESS'
                        ORDER BY e.event_time DESC,p.prediction_id DESC LIMIT 1""", params)
    candidates = rows(conn, f"""SELECT p.*,e.event_time,e.run_id,e.event_id,e.vehicle_id,e.battery_id,e.profile_id,
                 r.model_version_id,r.policy_version_id,e.raw_payload->>'source_type' AS source_type,
                 e.raw_payload->>'is_replay'='true' AS is_replay,e.processing_status AS event_status
                 {core} AND p.prediction_id IS NOT NULL
                 { "AND (e.event_time,p.prediction_id)<(%s,%s)" if cursor else "" }
                 ORDER BY e.event_time DESC,p.prediction_id DESC LIMIT %s""",
                      [*params, *(decode_cursor(cursor, uuid=True) if cursor else ()), limit+1])
    found = latest or one(conn, f"SELECT 1 {core} LIMIT 1", params)
    if not found and include_replay:
        args = [vehicle, start, end]
        filters = ["q.details->>'vehicle_id'=%s", "(q.details->>'event_time')::timestamptz>=%s",
                   "(q.details->>'event_time')::timestamptz<%s"]
        if battery:
            filters.append("q.details->>'battery_id'=%s")
            args.append(battery)
        if allowed_batteries is not None:
            filters.append("q.details->>'battery_id'=ANY(%s)")
            args.append(allowed_batteries)
        found = one(conn, f"SELECT 1 FROM quarantine_record q WHERE {' AND '.join(filters)} LIMIT 1", args)
    if latest:
        status = "FRESH" if latest["event_time"] >= as_of-timedelta(seconds=latest["threshold"]) else "STALE"
    else:
        status = "INVALID" if found else "MISSING"
    data = candidates[:limit]
    return {"items": data, "next_cursor": encode_cursor(data[-1]["event_time"],data[-1]["prediction_id"])
            if len(candidates)>limit else None, "data_status": status, "as_of": as_of}

