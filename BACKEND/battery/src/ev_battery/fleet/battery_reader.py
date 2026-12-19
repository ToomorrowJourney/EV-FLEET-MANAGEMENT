"""Fleet reads battery assessments over the existing scoped bearer contract."""

from datetime import timedelta
from threading import BoundedSemaphore

import httpx

from ..config import setting
from .schemas import BatteryReading

# A loopback call also needs a FastAPI thread for the existing assessment handler.
assessment_slots = BoundedSemaphore(8)


def read_assessment(vehicle_id, installation, at, include_replay, transport=None):
    if not installation or not installation["battery_id"]:
        return BatteryReading(vehicle_id=vehicle_id, data_status="MISSING", reason="NO_INSTALLATION")
    battery_id = installation["battery_id"]
    start = max(installation["valid_from"], at - timedelta(hours=24))
    until = at + timedelta(microseconds=1)
    token = setting("FLEET_BATTERY_READ_TOKEN")
    if not token:
        return BatteryReading(vehicle_id=vehicle_id, battery_id=battery_id,
                              data_status="UNAVAILABLE", reason="BATTERY_SERVICE_NOT_CONFIGURED")
    params = {
        "vehicle_id": vehicle_id, "battery_id": battery_id, "limit": 1,
        "from": start.isoformat(), "to": until.isoformat(),
    }
    if include_replay:
        params["include_replay"] = "true"
    url = setting("FLEET_BATTERY_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
    if not assessment_slots.acquire(blocking=False):
        return BatteryReading(vehicle_id=vehicle_id, battery_id=battery_id,
                              data_status="UNAVAILABLE", reason="BATTERY_SERVICE_BUSY")
    try:
        with httpx.Client(timeout=3.0, follow_redirects=False, trust_env=False, transport=transport) as client:
            response = client.get(url + "/api/v1/internal/battery-assessments", params=params,
                                  headers={"Authorization": f"Bearer {token}"})
        if response.status_code != 200:
            code = "BATTERY_SERVICE_SCOPE" if response.status_code in (401, 403) else "BATTERY_SERVICE_UNAVAILABLE"
            return BatteryReading(vehicle_id=vehicle_id, battery_id=battery_id, data_status="UNAVAILABLE", reason=code)
        page = response.json()
        item = next(iter(page["items"]), None)
        metadata = {"vehicle_id": vehicle_id, "battery_id": battery_id,
                    "data_status": page["data_status"], "as_of": page["as_of"]}
        if item is None:
            if page["data_status"] in ("FRESH", "STALE"):
                raise ValueError
            return BatteryReading(**metadata)
        result = BatteryReading(**metadata, **{key: item[key] for key in (
            "predicted_label", "prediction_id", "event_time", "is_replay", "inference_status", "source_type",
        )})
        if (item["vehicle_id"] != vehicle_id or item["battery_id"] != battery_id or
                not start <= result.event_time < until or
                result.is_replay is None or
                (result.is_replay and not include_replay) or
                (not include_replay and result.source_type != "REAL_DEVICE")):
            raise ValueError
        return result
    except (httpx.RequestError, ValueError, KeyError, TypeError, AttributeError):
        return BatteryReading(vehicle_id=vehicle_id, battery_id=battery_id,
                              data_status="UNAVAILABLE", reason="BATTERY_SERVICE_UNAVAILABLE")
    finally:
        assessment_slots.release()
