from datetime import timedelta
import logging
import time

import httpx
import psycopg

from ..config import cfg, utcnow
from ..db import db, heartbeat, j, one

log = logging.getLogger(__name__)


def claim(conn):
    work = one(conn, """SELECT * FROM delivery_outbox WHERE
               (status IN ('PENDING','RETRY') AND next_attempt_at<=clock_timestamp()) OR
               (status='SENDING' AND locked_until<=clock_timestamp())
               ORDER BY next_attempt_at,created_at LIMIT 1 FOR UPDATE SKIP LOCKED""")
    if not work:
        return None
    key = work["delivery_id"]
    attempt = work["attempt_count"]
    if work["status"] == "SENDING":
        conn.execute("""INSERT INTO delivery_attempt(delivery_id,attempt_no,started_at,finished_at,outcome,error_message)
                     VALUES (%s,%s,%s,clock_timestamp(),'RETRYABLE_ERROR','SENDER_LEASE_EXPIRED') ON CONFLICT DO NOTHING""",
                     (key, attempt, work["locked_until"] - timedelta(seconds=30)))
        if attempt >= cfg.delivery_tries:
            conn.execute("""UPDATE delivery_outbox SET status='DEAD_LETTER',locked_until=NULL,last_error='SENDER_LEASE_EXPIRED'
                            WHERE delivery_id=%s""", (key,))
            return None
    return one(conn, """UPDATE delivery_outbox SET status='SENDING',attempt_count=attempt_count+1,
                       locked_until=clock_timestamp()+interval '30 seconds' WHERE delivery_id=%s
                       RETURNING *,clock_timestamp() AS attempt_started""", (key,))


def send(work, client, *, url=None):
    url = url or cfg.fleet_url
    if not url or not cfg.fleet_token:
        return "RETRYABLE_ERROR", None, "FLEET_CONFIG_REQUIRED", None, None
    try:
        response = client.post(url, json=work["payload"], headers={
            "Authorization": f"Bearer {cfg.fleet_token}", "Idempotency-Key": str(work["delivery_id"])})
    except httpx.RequestError:
        return "RETRYABLE_ERROR", None, "FLEET_NETWORK", None, None
    status = response.status_code
    if status in {200, 201}:
        try:
            receipt = response.json()
            ref = receipt["receipt_reference"]
            if (receipt["delivery_id"] == str(work["delivery_id"]) and receipt["status"] == "ACCEPTED" and
                    isinstance(ref, str) and 1 <= len(ref.strip()) <= 200 and "\x00" not in ref):
                return "ACKNOWLEDGED", status, None, ref, None
        except (ValueError, TypeError, KeyError):
            pass
        return "RETRYABLE_ERROR", status, "RECEIPT_INVALID", None, None
    if status >= 500 or status in {408,429}:
        requested = response.headers.get("Retry-After", "")
        seconds = min(120, int(requested)) if requested.isdigit() and len(requested) <= 5 else None
        return "RETRYABLE_ERROR", status, f"FLEET_HTTP_{status}", None, seconds
    return "REJECTED", status, f"FLEET_HTTP_{status}", None, None


def record(conn, work, result, received):
    outcome, http_status, detail, ref, retry_after = result
    number = work["attempt_count"]
    status = outcome
    if outcome == "RETRYABLE_ERROR":
        status = "DEAD_LETTER" if number >= cfg.delivery_tries else "RETRY"
    backoff = max(min(60, 2 ** (number - 1)), retry_after or 0)
    claim_id = one(conn, """UPDATE delivery_outbox SET status=%s,locked_until=NULL,last_error=%s,
                receipt_reference=%s, acknowledged_at=CASE WHEN %s::timestamptz IS NULL THEN NULL
                  ELSE GREATEST(created_at,%s::timestamptz) END,next_attempt_at=clock_timestamp()+make_interval(secs=>%s)
                WHERE delivery_id=%s AND status='SENDING' AND attempt_count=%s AND locked_until>clock_timestamp()
                RETURNING delivery_id""",
                   (status, detail, ref, received if ref else None, received if ref else None, backoff, work["delivery_id"], number))
    if claim_id:
        conn.execute("""INSERT INTO delivery_attempt(delivery_id,attempt_no,started_at,finished_at,outcome,http_status,
                        response_metadata,error_message) VALUES (%s,%s,%s,clock_timestamp(),%s,%s,%s,%s)""",
                     (work["delivery_id"], number, work["attempt_started"], outcome, http_status,
                      j({"receipt_reference":ref,"received_at":received} if ref else {}), detail))


def outbox_once(client, *, url=None):
    with db() as conn:
        heartbeat(conn, "outbox")
        work = claim(conn)
    if not work:
        return False
    result = send(work, client, url=url)
    received = utcnow()
    with db() as conn:
        record(conn, work, result, received)
    return True


def work_outbox():
    with httpx.Client(timeout=5, follow_redirects=False, trust_env=False) as client:
        while True:
            try:
                more = outbox_once(client)
            except psycopg.Error:
                log.exception("Outbox database unavailable")
                more = False
            if not more:
                time.sleep(0.5)

