"""Fleet HTTP endpoints and confirmation workflow."""

from datetime import timedelta
from hmac import compare_digest
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from psycopg.errors import ExclusionViolation
from pydantic import AwareDatetime

from ..auth import Actor, check_origin, error, session_actor
from ..config import cfg
from ..db import j, one
from . import store
from .battery_reader import read_assessment
from .energy import plan_energy
from .routing import DEMO_PLACES, MockRoutingProvider, RoutingFailure, provider_name, selected_provider
from .schemas import (
    BatteryReading, Catalog, ConfirmInput, Feasibility, Identifier, InstallationInput, InstallationView, PlanInput,
    Preview, PreviewInput, Search, ShiftInput, ShiftView, Suggestions, TaskInput, TaskView,
)

router = APIRouter(tags=["Điều phối đội xe"])
ROUTING_MESSAGES = {
    "NO_ROUTE": "Không tìm thấy tuyến theo các điểm đã chọn.",
    "ROUTING_TIMEOUT": "Dịch vụ định tuyến phản hồi quá chậm.",
    "GOOGLE_QUOTA": "Dịch vụ định tuyến Google đã chạm hạn mức.",
    "ROUTING_RATE_LIMIT": "Đã đạt giới hạn tìm tuyến. Vui lòng thử lại sau.",
    "GOOGLE_KEY_REQUIRED": "Máy chủ chưa được cấu hình cho định tuyến Google.",
    "GOOGLE_ACCESS_DENIED": "Google chưa cấp quyền cho cấu hình định tuyến của máy chủ.",
}


def manager(request: Request):
    actor = session_actor(request)
    if actor.role_code != "MANAGER":
        raise error(403, "FLEET_MANAGER_REQUIRED", "Chức năng dành cho quản lý đội xe.")
    return actor


def change_manager(request: Request):
    actor = manager(request)
    check_origin(request)
    if not compare_digest(request.headers.get("x-csrf-token", "").encode(), actor.csrf_token.encode()):
        raise error(403, "CSRF_DENIED", "Phiên điều phối cần mã CSRF hợp lệ.")
    return actor


Manager = Annotated[Actor, Depends(manager)]
Mutator = Annotated[Actor, Depends(change_manager)]


def routing_error(exc):
    return error(exc.status, exc.code, ROUTING_MESSAGES.get(exc.code, "Dịch vụ định tuyến chưa có kết quả."))


def active_provider(expected=None):
    try:
        mode = provider_name()
    except RoutingFailure as exc:
        raise routing_error(exc) from None
    if expected is not None and expected != mode:
        raise error(409, "ROUTING_PROVIDER_CHANGED", "Nguồn định tuyến đã đổi. Hãy tải lại cấu hình.")
    return mode


def allow_replay(value):
    if value and not cfg.is_demo:
        raise error(403, "REPLAY_DEMO_ONLY", "Dữ liệu phát lại chỉ được dùng trong môi trường mô phỏng.")
    return value


def blocked(*reasons):
    return Feasibility(status="BLOCKED", reasons=list(reasons))


def assess_feasibility(conn, task, candidate, route, station, pair, snapshot, battery, now):
    reasons = []
    if not pair["installation_id"]:
        reasons.append("NO_INSTALLATION")
    elif pair["battery_status"] != "ACTIVE" or pair["profile_id"] != pair["allowed_profile_id"]:
        reasons.append("BATTERY_INCOMPATIBLE")
    if pair["vehicle_status"] != "ACTIVE" or pair["operating_state"] != "READY":
        reasons.append("VEHICLE_NOT_READY")
    if task.starts_at <= now:
        reasons.append("START_TIME_PASSED")
    if battery.data_status != "FRESH":
        reasons.append(f"BATTERY_{battery.data_status}")
    elif not battery.prediction_id or battery.inference_status != "SUCCESS":
        reasons.append("BATTERY_INFERENCE_INVALID")
    elif battery.predicted_label != "NORMAL":
        reasons.append("BATTERY_HEALTH_BLOCKED")
    elif battery.as_of is None or not now - timedelta(seconds=15) <= battery.as_of <= now + timedelta(seconds=2):
        reasons.append("BATTERY_CHECK_EXPIRED")
    if snapshot is None or pair["consumption_kwh_per_km"] is None:
        return blocked(*reasons, "PACK_ENERGY_MISSING"), None
    energy = plan_energy(task, route, snapshot, pair["consumption_kwh_per_km"], station)
    shift = None
    if energy.status == "FEASIBLE":
        if pair["valid_until"] is not None and pair["valid_until"] < energy.finishes_at:
            reasons.append("INSTALLATION_ENDS_BEFORE_TRIP")
        shift = store.shift_for(conn, candidate, task.starts_at, energy.finishes_at)
        if not shift:
            reasons.append("NO_MATCHING_SHIFT")
        if store.schedule_conflict(conn, candidate, task.starts_at, energy.finishes_at):
            reasons.append("SCHEDULE_CONFLICT")
    if reasons:
        energy = energy.model_copy(update={"status": "BLOCKED", "reasons": energy.reasons + reasons})
    return energy, shift


@router.get("/catalog", response_model=Catalog)
def fleet_catalog(_: Manager):
    mode = active_provider()
    with store.fleet_db() as conn:
        return {"provider": mode, "replay_available": cfg.is_demo and mode == "mock", **store.catalog(conn)}


@router.post("/places/autocomplete", response_model=Suggestions)
def autocomplete(payload: Search, _: Mutator):
    try:
        return Suggestions(provider=provider_name(), items=selected_provider().autocomplete(payload.query))
    except RoutingFailure as exc:
        raise routing_error(exc) from None


@router.post("/routes/preview", response_model=Preview)
def preview(payload: PreviewInput, _: Mutator):
    mode = active_provider(payload.provider)
    with store.fleet_db() as conn:
        station = store.charger_for(conn, payload.charging_point_id)
    task = payload.task
    try:
        route = selected_provider().route(task.pickup_place_id, task.delivery_place_id, station)
    except RoutingFailure as exc:
        return Preview(route=None, routing_error=exc.code, feasibility=blocked(exc.code))
    if mode == "google":
        return Preview(route=route, feasibility=blocked("GOOGLE_PREVIEW_ONLY"))
    candidate = payload.candidate
    if candidate is None:
        return Preview(route=route, feasibility=blocked("CANDIDATE_REQUIRED"))
    with store.fleet_db() as conn:
        at = store.clock(conn)
        original_pair = store.pair_at(conn, candidate.vehicle_id, at)
    battery = read_assessment(candidate.vehicle_id, original_pair, at, allow_replay(candidate.include_replay))
    with store.fleet_db() as conn:
        now = store.clock(conn)
        pair = store.pair_at(conn, candidate.vehicle_id, now)
        if pair["installation_id"] != original_pair["installation_id"]:
            return Preview(route=route, feasibility=blocked("INSTALLATION_CHANGED"))
        snapshot = store.energy_at(conn, pair["installation_id"], now)
        feasible, _ = assess_feasibility(conn, task, candidate, route, station, pair, snapshot, battery, now)
    return Preview(route=route, feasibility=feasible, battery=battery)


@router.get("/tasks", response_model=list[TaskView])
def tasks(actor: Manager, limit: Annotated[int, Query(ge=1, le=200)] = 100):
    with store.fleet_db() as conn:
        return store.list_tasks(conn, actor.user_id, limit)


@router.post("/tasks", status_code=201, response_model=TaskView)
def create_task(payload: PlanInput, actor: Mutator):
    mode = active_provider(payload.provider)
    stops = (payload.task.pickup_place_id, payload.task.delivery_place_id)
    if mode == "mock" and any(stop not in DEMO_PLACES for stop in stops):
        raise error(422, "UNKNOWN_MOCK_PLACE", "Hãy chọn hai điểm từ danh mục mô phỏng.")
    with store.fleet_write(actor) as conn:
        store.charger_for(conn, payload.charging_point_id)
        return store.insert_task(conn, actor.user_id, payload)


@router.get("/tasks/{task_id}", response_model=TaskView)
def get_task(task_id: UUID, actor: Manager):
    with store.fleet_db() as conn:
        return store.load_task(conn, actor.user_id, task_id)


def confirmed_or_draft(current, candidate):
    if current.plan.plan_id != candidate.plan_id:
        raise error(409, "PLAN_CHANGED", "Phương án đã thay đổi. Hãy tải lại nhiệm vụ.")
    previous = current.assignment
    if previous is None:
        return False
    if previous.vehicle_id == candidate.vehicle_id and previous.driver_id == candidate.driver_id:
        return True
    raise error(409, "TASK_ALREADY_ASSIGNED", "Nhiệm vụ đã được phân công.")


@router.post("/tasks/{task_id}/confirm", response_model=TaskView)
def confirm(task_id: UUID, candidate: ConfirmInput, actor: Mutator):
    allow_replay(candidate.include_replay)
    with store.fleet_db() as conn:
        current = store.load_task(conn, actor.user_id, task_id)
        if confirmed_or_draft(current, candidate):
            return current
        if current.plan.provider != "mock":
            raise error(409, "GOOGLE_PREVIEW_ONLY", "Nhiệm vụ dùng tuyến Google chỉ hỗ trợ xem trước và lưu nháp.")
        active_provider("mock")
        at = store.clock(conn)
        original_pair = store.pair_at(conn, candidate.vehicle_id, at)
    battery = read_assessment(candidate.vehicle_id, original_pair, at, candidate.include_replay)
    try:
        with store.fleet_write(actor) as conn:
            store.vehicle_gate(conn, candidate.vehicle_id)
            one(conn, "SELECT task_id FROM ev_fleet.task WHERE task_id=%s AND created_by=%s FOR UPDATE",
                (task_id, actor.user_id))
            current = store.load_task(conn, actor.user_id, task_id)
            if confirmed_or_draft(current, candidate):
                return current
            now = store.clock(conn)
            pair = store.pair_at(conn, candidate.vehicle_id, now)
            if pair["installation_id"] != original_pair["installation_id"]:
                raise error(409, "INSTALLATION_CHANGED", "Pin đang lắp đã thay đổi. Hãy kiểm tra lại.")
            task = TaskInput(
                title=current.title, starts_at=current.starts_at, ends_at=current.ends_at,
                pickup_service_min=current.pickup_service_min, delivery_service_min=current.delivery_service_min,
                pickup_place_id=current.plan.pickup_place_id, delivery_place_id=current.plan.delivery_place_id,
            )
            station = store.charger_for(conn, current.plan.charging_point_id)
            route = MockRoutingProvider().route(task.pickup_place_id, task.delivery_place_id, station)
            snapshot = store.energy_at(conn, pair["installation_id"], now)
            schedule, shift = assess_feasibility(conn, task, candidate, route, station, pair, snapshot, battery, now)
            if schedule.reasons:
                raise error(409, schedule.reasons[0], "Điều kiện đã đổi hoặc chưa đạt. Hãy xem tuyến và kiểm tra lại.")
            conn.execute("""INSERT INTO ev_fleet.assignment (
                task_id,plan_id,route_provider,shift_id,installation_id,vehicle_id,battery_id,driver_id,
                starts_at,ends_at,schedule,energy_snapshot_id,assessment_prediction_id,assessment_event_time,
                assessment_is_replay,confirmed_by) VALUES (%s,%s,'mock',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (task_id, current.plan.plan_id, shift["shift_id"], pair["installation_id"], candidate.vehicle_id,
                 pair["battery_id"], candidate.driver_id, schedule.starts_at, schedule.finishes_at,
                 j(schedule.model_dump(mode="json")), snapshot["snapshot_id"], battery.prediction_id,
                 battery.event_time, battery.is_replay, actor.user_id))
            conn.execute("UPDATE ev_fleet.task SET status='ASSIGNED' WHERE task_id=%s", (task_id,))
            return store.load_task(conn, actor.user_id, task_id)
    except ExclusionViolation:
        raise error(409, "SCHEDULE_CONFLICT", "Lịch xe hoặc tài xế đã được sử dụng.") from None
    except RoutingFailure as exc:
        raise routing_error(exc) from None


@router.get("/vehicles/{vehicle_id}/battery-assessment", response_model=BatteryReading)
def vehicle_assessment(vehicle_id: Identifier, _: Manager, at: AwareDatetime | None = None, include_replay: bool = False):
    allow_replay(include_replay)
    with store.fleet_db() as conn:
        now = store.clock(conn)
        stamp = at or now
        if stamp > now:
            raise error(422, "ASSESSMENT_IN_FUTURE", "Thời điểm tra cứu phải ở hiện tại hoặc quá khứ.")
        pair = store.pair_at(conn, vehicle_id, stamp)
    return read_assessment(vehicle_id, pair, stamp, include_replay)


@router.post("/shifts", status_code=201, response_model=ShiftView)
def create_shift(payload: ShiftInput, actor: Mutator):
    try:
        with store.fleet_write(actor) as conn:
            store.vehicle_gate(conn, payload.vehicle_id)
            pair = store.pair_at(conn, payload.vehicle_id, store.clock(conn))
            if pair["vehicle_status"] != "ACTIVE" or not one(conn, """SELECT 1 FROM ev_shared.app_user
                WHERE user_id=%s AND role_code='DRIVER' AND is_active""", (payload.driver_id,)):
                raise error(409, "SHIFT_ASSET_NOT_ACTIVE", "Ca cần xe và tài xế đang hoạt động.")
            return one(conn, """INSERT INTO ev_fleet.work_shift(vehicle_id,driver_id,starts_at,ends_at,created_by)
                VALUES (%s,%s,%s,%s,%s) RETURNING shift_id,vehicle_id,driver_id,starts_at,ends_at""",
                (payload.vehicle_id, payload.driver_id, payload.starts_at, payload.ends_at, actor.user_id))
    except ExclusionViolation:
        raise error(409, "SHIFT_CONFLICT", "Ca xe hoặc tài xế bị trùng.") from None


@router.post("/vehicles/{vehicle_id}/installation", response_model=InstallationView)
def record_installation(vehicle_id: Identifier, payload: InstallationInput, actor: Mutator):
    try:
        with store.fleet_write(actor) as conn:
            store.vehicle_gate(conn, vehicle_id)
            now = store.clock(conn)
            pair = store.pair_at(conn, vehicle_id, now)
            if pair["battery_id"] == payload.battery_id:
                return {"vehicle_id": vehicle_id, "installation_id": pair["installation_id"],
                        "battery_id": pair["battery_id"], "valid_from": pair["valid_from"]}
            if one(conn, "SELECT 1 FROM ev_fleet.assignment WHERE vehicle_id=%s AND ends_at>%s LIMIT 1",
                   (vehicle_id, now)):
                raise error(409, "VEHICLE_HAS_ASSIGNMENT", "Xe còn nhiệm vụ đã phân công.")
            if payload.battery_id:
                battery = one(conn, "SELECT status,profile_id FROM ev_shared.battery WHERE battery_id=%s",
                              (payload.battery_id,))
                if (not battery or battery["status"] != "ACTIVE" or pair["vehicle_status"] != "ACTIVE"
                        or battery["profile_id"] != pair["allowed_profile_id"]):
                    raise error(409, "BATTERY_INCOMPATIBLE", "Pin và hồ sơ khai thác của xe không tương thích.")
            if pair["installation_id"]:
                conn.execute("""UPDATE ev_shared.vehicle_battery_installation
                    SET valid_until=%s,closed_at=%s,closed_by=%s,closed_reference=%s WHERE installation_id=%s""",
                    (now, now, actor.user_id, payload.reference, pair["installation_id"]))
            if payload.battery_id:
                return one(conn, """INSERT INTO ev_shared.vehicle_battery_installation
                    (vehicle_id,battery_id,valid_from,recorded_by,opened_reference) VALUES (%s,%s,%s,%s,%s)
                    RETURNING installation_id,vehicle_id,battery_id,valid_from""",
                    (vehicle_id, payload.battery_id, now, actor.user_id, payload.reference))
            return {"vehicle_id": vehicle_id, "installation_id": None, "battery_id": None, "valid_from": None}
    except ExclusionViolation:
        raise error(409, "INSTALLATION_CONFLICT", "Pin hoặc xe đã có lịch sử lắp trùng khoảng hiệu lực.") from None
