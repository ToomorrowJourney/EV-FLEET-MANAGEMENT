"""Fleet persistence uses a dedicated PostgreSQL role in the existing database."""

from contextlib import contextmanager
from datetime import timedelta

from ..auth import error
from ..config import cfg, setting
from ..db import db, one, rows
from .schemas import ChargePoint, TaskView


@contextmanager
def fleet_db():
    dsn = setting("FLEET_DATABASE_DSN")
    if not dsn:
        raise error(503, "FLEET_DB_NOT_CONFIGURED", "Cơ sở dữ liệu điều phối chưa được cấu hình.")
    with db(dsn) as conn:
        yield conn


@contextmanager
def fleet_write(actor):
    # Lock only auth rows during the local write, after all external requests have returned.
    with db() as auth:
        actual = one(auth, """SELECT u.role_code FROM app_user u JOIN app_session s USING(user_id)
            WHERE u.user_id=%s AND u.is_active AND s.session_hash=%s AND s.revoked_at IS NULL
                AND s.expires_at>clock_timestamp() FOR NO KEY UPDATE OF u,s""", (actor.user_id, actor.session_hash))
        if not actual:
            raise error(401, "AUTH_REQUIRED", "Phiên điều phối cần đăng nhập lại.")
        if actual["role_code"] != "MANAGER":
            raise error(403, "FLEET_MANAGER_REQUIRED", "Thao tác cần quyền quản lý đội xe.")
        with fleet_db() as conn:
            yield conn


def clock(conn):
    return one(conn, "SELECT clock_timestamp() AS now")["now"]


def vehicle_gate(conn, vehicle_id):
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 20421))", (vehicle_id,))


def charger_for(conn, charge_id):
    if charge_id is None:
        return None
    row = one(conn, """SELECT charging_point_id,display_name,latitude,longitude,effective_power_kw
                        FROM ev_fleet.charging_point WHERE charging_point_id=%s AND is_active""", (charge_id,))
    if not row:
        raise error(404, "CHARGER_NOT_FOUND", "Điểm sạc mô phỏng không còn trong cấu hình.")
    return ChargePoint.model_validate(row)


PAIR_SQL = """
    SELECT v.vehicle_id,v.status AS vehicle_status,o.operating_state,o.consumption_kwh_per_km,o.allowed_profile_id,
        i.installation_id,i.battery_id,i.valid_from,i.valid_until,b.status AS battery_status,b.profile_id
    FROM ev_shared.vehicle v
    LEFT JOIN ev_fleet.vehicle_operation o USING(vehicle_id)
    LEFT JOIN ev_shared.vehicle_battery_installation i ON i.vehicle_id=v.vehicle_id
        AND tstzrange(i.valid_from,i.valid_until,'[)') @> %s::timestamptz
    LEFT JOIN ev_shared.battery b USING(battery_id)
    WHERE v.vehicle_id=%s
"""


def pair_at(conn, vehicle_id, at):
    pair = one(conn, PAIR_SQL, (at, vehicle_id))
    if not pair:
        raise error(404, "VEHICLE_NOT_FOUND", "Xe không có trong danh mục dùng chung.")
    return pair


def energy_at(conn, installation_id, now):
    if not installation_id:
        return None
    snapshot = one(conn, """SELECT * FROM ev_fleet.pack_snapshot
        WHERE installation_id=%s AND measured_at<=%s AND (source='VERIFIED_PACK' OR %s)
        ORDER BY measured_at DESC LIMIT 1""", (installation_id, now, cfg.is_demo))
    if snapshot and snapshot["source"] == "VERIFIED_PACK" and now - snapshot["measured_at"] > timedelta(minutes=5):
        return None
    return snapshot


def shift_for(conn, candidate, start, end):
    return one(conn, """SELECT s.shift_id FROM ev_fleet.work_shift s JOIN ev_shared.app_user u ON u.user_id=s.driver_id
        WHERE s.vehicle_id=%s AND s.driver_id=%s AND s.is_active AND u.role_code='DRIVER' AND u.is_active
            AND s.starts_at<=%s AND s.ends_at>=%s""", (candidate.vehicle_id, candidate.driver_id, start, end))


def schedule_conflict(conn, candidate, start, end):
    return one(conn, """SELECT 1 FROM ev_fleet.assignment
        WHERE (vehicle_id=%s OR driver_id=%s)
            AND tstzrange(starts_at,ends_at,'[)') && tstzrange(%s,%s,'[)') LIMIT 1""",
        (candidate.vehicle_id, candidate.driver_id, start, end))


TASK_SQL = """
    SELECT t.*,to_jsonb(p) AS plan,to_jsonb(a) AS assignment
    FROM ev_fleet.task t
    JOIN LATERAL (
        SELECT plan_id,version,provider,
            max(place_id) FILTER(WHERE kind='PICKUP') AS pickup_place_id,
            max(place_id) FILTER(WHERE kind='DELIVERY') AS delivery_place_id,
            max(charging_point_id) AS charging_point_id
        FROM ev_fleet.route_plan JOIN ev_fleet.route_stop USING(plan_id)
        WHERE task_id=t.task_id
        GROUP BY plan_id,version,provider ORDER BY version DESC LIMIT 1
    ) p ON true
    LEFT JOIN ev_fleet.assignment a USING(task_id)
    WHERE t.created_by=%s
"""


def list_tasks(conn, owner, limit):
    return [TaskView.model_validate(row) for row in rows(
        conn, TASK_SQL + " ORDER BY t.created_at DESC,t.task_id DESC LIMIT %s", (owner, limit),
    )]


def load_task(conn, owner, task_id):
    row = one(conn, TASK_SQL + " AND t.task_id=%s", (owner, task_id))
    if not row:
        raise error(404, "FLEET_TASK_NOT_FOUND", "Nhiệm vụ không có trong phạm vi của bạn.")
    return TaskView.model_validate(row)


def insert_task(conn, actor, draft):
    task = draft.task
    task_id = one(conn, """INSERT INTO ev_fleet.task(title,starts_at,ends_at,pickup_service_min,delivery_service_min,created_by)
        VALUES (%s,%s,%s,%s,%s,%s) RETURNING task_id""",
        (task.title, task.starts_at, task.ends_at, task.pickup_service_min, task.delivery_service_min, actor))["task_id"]
    plan_id = one(conn, """INSERT INTO ev_fleet.route_plan(task_id,version,provider,created_by)
        VALUES (%s,1,%s,%s) RETURNING plan_id""", (task_id, draft.provider, actor))["plan_id"]
    stops = [(plan_id, 0, "PICKUP", task.pickup_place_id, None)]
    if draft.charging_point_id:
        stops.append((plan_id, 1, "CHARGE", None, draft.charging_point_id))
    stops.append((plan_id, len(stops), "DELIVERY", task.delivery_place_id, None))
    with conn.cursor() as cur:
        cur.executemany("""INSERT INTO ev_fleet.route_stop(plan_id,ordinal,kind,place_id,charging_point_id)
            VALUES (%s,%s,%s,%s,%s)""", stops)
    return load_task(conn, actor, task_id)


def catalog(conn):
    vehicles = rows(conn, """SELECT v.vehicle_id,v.display_name,o.operating_state,i.battery_id FROM ev_shared.vehicle v
        LEFT JOIN ev_fleet.vehicle_operation o USING(vehicle_id)
        LEFT JOIN ev_shared.vehicle_battery_installation i ON i.vehicle_id=v.vehicle_id
          AND tstzrange(i.valid_from,i.valid_until,'[)') @> statement_timestamp()
        WHERE v.status='ACTIVE' ORDER BY v.vehicle_id LIMIT 200""")
    drivers = rows(conn, """SELECT user_id,display_name FROM ev_shared.app_user
                        WHERE role_code='DRIVER' AND is_active ORDER BY display_name,user_id LIMIT 200""")
    charging_points = rows(conn, """SELECT charging_point_id,display_name,latitude,longitude,effective_power_kw
                                FROM ev_fleet.charging_point WHERE is_active ORDER BY charging_point_id LIMIT 200""")
    return {"vehicles": vehicles, "drivers": drivers, "charging_points": charging_points}
