"""Check Fleet constraints in a disposable PostgreSQL database with the demo seed."""

from datetime import timedelta

from psycopg import sql
from psycopg.errors import ExclusionViolation, ForeignKeyViolation, InsufficientPrivilege

from ev_battery.config import canonical, setting
from ev_battery.db import db, one
from ev_battery.fleet.schemas import PlanInput
from ev_battery.fleet.store import clock, insert_task, pair_at

VEHICLE = "DEMO-EV-001"
OTHER_VEHICLE = "DEMO-EV-002"
BATTERY = "DEMO-BAT-001"
INSTALL = """INSERT INTO ev_shared.vehicle_battery_installation(vehicle_id,battery_id,valid_from,recorded_by)
             VALUES (%s,%s,%s,%s)"""
SHIFT = """INSERT INTO ev_fleet.work_shift(vehicle_id,driver_id,starts_at,ends_at,created_by)
           VALUES (%s,%s,%s,%s,%s)"""


def expect_rejected(conn, exc_type, statement, args=()):
    try:
        with conn.transaction():
            conn.execute(statement, args)
    except exc_type:
        return
    raise AssertionError(f"Expected {exc_type.__name__}")


def check(conn):
    seed = one(conn, """SELECT shift_id,driver_id,starts_at,ends_at,created_by FROM ev_fleet.work_shift
        WHERE demo_key='fleet-demo-shift-v1'""")
    assert seed, "Run the Fleet demo seed in the disposable database first"
    actor, driver = seed["created_by"], seed["driver_id"]
    now = clock(conn)
    existing = pair_at(conn, VEHICLE, now)
    assert existing["battery_id"] == BATTERY
    expect_rejected(conn, ExclusionViolation, INSTALL, (VEHICLE, "DEMO-BAT-002", now, actor))
    expect_rejected(conn, ExclusionViolation, INSTALL, (OTHER_VEHICLE, BATTERY, now, actor))
    expect_rejected(conn, ForeignKeyViolation, INSTALL, ("FLEET-TEST-ABSENT", "DEMO-BAT-002", now, actor))
    end = now + timedelta(minutes=1)
    conn.execute("""INSERT INTO ev_shared.vehicle_battery_installation
        (vehicle_id,battery_id,valid_from,valid_until,recorded_by,closed_by,closed_at)
        VALUES (%s,'DEMO-BAT-002',%s,%s,%s,%s,%s)""", (OTHER_VEHICLE, now, end, actor, actor, end))
    conn.execute(INSTALL, (OTHER_VEHICLE, "DEMO-BAT-003", end, actor))
    assert pair_at(conn, OTHER_VEHICLE, end - timedelta(microseconds=1))["battery_id"] == "DEMO-BAT-002"
    assert pair_at(conn, OTHER_VEHICLE, end)["battery_id"] == "DEMO-BAT-003"

    other_driver = one(conn, """INSERT INTO ev_shared.app_user(username,display_name,role_code)
        VALUES ('fleet-constraint-probe','Fixture for DB check','DRIVER') RETURNING user_id""")["user_id"]
    start = seed["starts_at"] + timedelta(minutes=1)
    finish = start + timedelta(minutes=30)
    expect_rejected(conn, ExclusionViolation, SHIFT, (VEHICLE, other_driver, start, finish, actor))
    expect_rejected(conn, ExclusionViolation, SHIFT, (OTHER_VEHICLE, driver, start, finish, actor))
    conn.execute(SHIFT, (VEHICLE, driver, seed["ends_at"], seed["ends_at"] + timedelta(minutes=30), actor))

    task_input = {
        "title": "Draft probe", "starts_at": start, "ends_at": finish,
        "pickup_place_id": "fixture-place-1", "delivery_place_id": "fixture-place-2",
    }
    conn.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(setting("FLEET_DB_USER", "fleet_app"))))
    expect_rejected(conn, InsufficientPrivilege, "SELECT password_hash FROM ev_shared.app_user")
    expect_rejected(conn, InsufficientPrivilege, "SELECT session_hash FROM ev_shared.app_session")
    expect_rejected(conn, InsufficientPrivilege, "SELECT prediction_id FROM ev_battery.prediction LIMIT 1")
    expect_rejected(conn, InsufficientPrivilege, "UPDATE ev_shared.vehicle SET status='ACTIVE' WHERE vehicle_id='DEMO-EV-001'")
    plan = insert_task(conn, actor, PlanInput(provider="google", task=task_input))
    stored = one(conn, """SELECT to_jsonb(p) AS plan, jsonb_agg(to_jsonb(s) ORDER BY s.ordinal) AS stops
        FROM ev_fleet.route_plan p JOIN ev_fleet.route_stop s USING(plan_id)
        WHERE p.plan_id=%s GROUP BY p.plan_id""", (plan.plan.plan_id,))
    assert set(stored["plan"]) == {"plan_id", "version", "provider", "task_id", "created_at", "created_by"}
    assert [stop["place_id"] for stop in stored["stops"]] == ["fixture-place-1", "fixture-place-2"]
    for stop in stored["stops"]:
        assert set(stop) == {"plan_id", "ordinal", "kind", "place_id", "charging_point_id"}
    conn.execute("RESET ROLE")
    conn.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(setting("DB_USER", "battery_app"))))
    expect_rejected(conn, InsufficientPrivilege, "SELECT * FROM ev_fleet.task")
    expect_rejected(conn, InsufficientPrivilege, "SELECT installation_id FROM ev_shared.vehicle_battery_installation")
    conn.execute("RESET ROLE")

    constraints = one(conn, """SELECT count(*) AS total FROM pg_constraint
        WHERE contype='x' AND conrelid='ev_fleet.assignment'::regclass""")
    assert constraints["total"] == 2
    return {"status": "PASS", "installation_vehicle_overlap": True, "installation_battery_overlap": True,
            "half_open_history": True, "missing_vehicle_fk": True, "shift_vehicle_overlap": True,
            "shift_driver_overlap": True, "shift_adjacent": True, "separate_runtime_roles": True,
            "google_draft_ids_only": True, "assignment_exclusion_constraints": constraints["total"]}


def main():
    migration_dsn = setting("MIGRATION_DSN")
    if not migration_dsn or setting("MODE") != "test":
        raise ValueError("Set EV_MODE=test and EV_MIGRATION_DSN for a disposable seeded database")
    with db(migration_dsn) as conn, conn.transaction(force_rollback=True):
        print(canonical(check(conn)))


if __name__ == "__main__":
    main()
