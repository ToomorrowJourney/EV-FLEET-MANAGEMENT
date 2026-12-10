from hmac import compare_digest
from typing import Literal
from uuid import UUID

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from .config import cfg, digest
from .db import db, j, one

app = FastAPI(title="Bộ nhận đội xe giả lập DACN", version="1")


class Delivery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["1"]
    delivery_id: UUID
    alert_id: UUID
    prediction_id: UUID
    run_id: UUID
    vehicle_id: str = Field(min_length=1, max_length=64)
    battery_id: str = Field(min_length=1, max_length=64)
    profile_id: UUID
    predicted_label: Literal["ANOMALOUS"]
    severity: Literal["INFO","WARNING","CRITICAL"]
    event_time: AwareDatetime
    evaluated_at: AwareDatetime
    opened_at: AwareDatetime
    source_type: Literal["SIMULATED","REAL_DEVICE","PUBLIC_DATASET"]
    is_replay: Literal[True]
    model_version_id: UUID
    policy_version_id: UUID
    evidence: dict[str, str]


class Receipt(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples":[{
        "delivery_id":"3b0e9185-a383-4343-a534-45539bcbd37b",
        "receipt_reference":"mock-3b0e9185-a383-4343-a534-45539bcbd37b","status":"ACCEPTED"}]})
    delivery_id: UUID
    receipt_reference: str
    status: Literal["ACCEPTED"] = "ACCEPTED"


def store_receipt(payload: Delivery):
    body = payload.model_dump(mode="json")
    checksum = digest(body)
    ref = "mock-" + str(payload.delivery_id)
    with db() as conn:
        first = one(conn, """INSERT INTO mock_fleet_receipt(delivery_id,body_sha256,receipt_reference,payload)
                     VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING receipt_reference""",
                    (payload.delivery_id, checksum, ref, j(body)))
        if first:
            return 201, Receipt(delivery_id=payload.delivery_id, receipt_reference=ref)
        previous = one(conn, "SELECT body_sha256,receipt_reference FROM mock_fleet_receipt WHERE delivery_id=%s",
                       (payload.delivery_id,))
        if previous["body_sha256"] != checksum:
            raise HTTPException(409, "DELIVERY_CONFLICT")
        return 200, Receipt(delivery_id=payload.delivery_id, receipt_reference=previous["receipt_reference"])


@app.get("/health/live")
def live():
    return {"mode": "MOCK"}


@app.post("/api/v1/fleet/battery-events", status_code=201, response_model=Receipt,
          responses={200: {"model": Receipt}, 409: {"description": "delivery_id was used with a different payload"}})
def accept(payload: Delivery, request: Request, idempotency_key: str = Header()):
    if not cfg.is_demo:
        raise HTTPException(404)
    supplied = request.headers.get("authorization", "")
    if not cfg.fleet_token or not compare_digest(supplied.encode(), ("Bearer " + cfg.fleet_token).encode()):
        raise HTTPException(401, "SERVICE_AUTH_REQUIRED")
    if idempotency_key != str(payload.delivery_id):
        raise HTTPException(422, "IDEMPOTENCY_KEY_MISMATCH")
    code, receipt = store_receipt(payload)
    return JSONResponse(receipt.model_dump(mode="json"), status_code=code)

