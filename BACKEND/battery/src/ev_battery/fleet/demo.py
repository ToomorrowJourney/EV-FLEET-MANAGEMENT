"""Provision one declared shared pair and independent energy fixtures in demo mode."""

from datetime import timedelta
from getpass import getpass
import secrets

from ..auth import PASSWORD
from ..config import cfg, setting
from ..db import db, one
from .store import clock, pair_at, vehicle_gate

VEHICLE_ID = "DEMO-EV-001"
BATTERY_ID = "DEMO-BAT-001"
DRIVER_USERNAME = "fleet-demo-driver"
CHARGERS = (
    ("demo-charge-near", "Điểm sạc mô phỏng gần", 10.80, 106.68, 30),
    ("demo-charge-far", "Điểm sạc mô phỏng xa", 10.88, 106.76, 30),
)


def seed_demo(manager):
    if not cfg.is_demo or not cfg.migration_dsn:
        raise ValueError("Fleet demo seeding requires demo/test mode and EV_MIGRATION_DSN")
    manager = manager.strip().lower()
    if not manager or manager == DRIVER_USERNAME or len(manager) > 100:
        raise ValueError("Choose a distinct demo manager username of at most 100 characters")
    with db(cfg.migration_dsn) as conn:
        existing = one(conn, "SELECT user_id FROM app_user WHERE username=%s", (manager,))
        pair = one(conn, """SELECT b.profile_id FROM ev_shared.vehicle v CROSS JOIN ev_shared.battery b
            JOIN ev_battery.battery_profile p USING(profile_id)
            WHERE v.vehicle_id=%s AND v.status='ACTIVE' AND b.battery_id=%s AND b.status='ACTIVE'
                AND p.profile_code='DEMO-CELL-V1'""", (VEHICLE_ID, BATTERY_ID))
    if not pair:
        raise ValueError("Run the battery demo seed before provisioning Fleet fixtures")
    password = None
    if not existing:
        password = setting("FLEET_MANAGER_PASSWORD") or getpass("Fleet demo manager password: ")
        if not 12 <= len(password) <= 512:
            raise ValueError("Fleet demo manager password must have 12 to 512 characters")
        password = PASSWORD.hash(password)
    with db(cfg.migration_dsn) as conn:
        vehicle_gate(conn, VEHICLE_ID)
        if password is not None:
            conn.execute("""INSERT INTO app_user(username,display_name,role_code,password_hash)
                VALUES (%s,'Quản lý đội xe mô phỏng','MANAGER',%s) ON CONFLICT(username) DO NOTHING""",
                (manager, password))
        manager_row = one(conn, """SELECT user_id FROM app_user
            WHERE username=%s AND role_code='MANAGER' AND is_active""", (manager,))
        if not manager_row:
            raise ValueError("The Fleet manager username is unavailable")
        manager_id = manager_row["user_id"]
        driver = one(conn, "SELECT user_id,role_code,is_active FROM app_user WHERE username=%s", (DRIVER_USERNAME,))
        if driver is None:
            driver = one(conn, """INSERT INTO app_user(username,display_name,role_code,password_hash)
                VALUES (%s,'Tài xế mô phỏng 001','DRIVER',%s) RETURNING user_id,role_code,is_active""",
                (DRIVER_USERNAME, PASSWORD.hash(secrets.token_urlsafe(32))))
        if driver["role_code"] != "DRIVER" or not driver["is_active"]:
            raise ValueError("The Fleet demo driver username is unavailable")
        driver_id = driver["user_id"]
        now = clock(conn)
        current = pair_at(conn, VEHICLE_ID, now)
        if current["battery_id"] not in (None, BATTERY_ID):
            raise ValueError("The demo vehicle already has a different installation")
        conn.execute("""INSERT INTO ev_fleet.vehicle_operation(vehicle_id,allowed_profile_id,operating_state,
            consumption_kwh_per_km) VALUES (%s,%s,'READY',0.2) ON CONFLICT(vehicle_id) DO NOTHING""",
            (VEHICLE_ID, pair["profile_id"]))
        installation_id = current["installation_id"]
        if installation_id is None:
            installation_id = one(conn, """INSERT INTO ev_shared.vehicle_battery_installation
                (vehicle_id,battery_id,valid_from,recorded_by,opened_reference)
                VALUES (%s,%s,%s,%s,'FLEET-DEMO-SEED') RETURNING installation_id""",
                (VEHICLE_ID, BATTERY_ID, now, manager_id))["installation_id"]
        if not one(conn, """SELECT 1 FROM ev_fleet.pack_snapshot
            WHERE installation_id=%s AND source='DEMO_PACK' LIMIT 1""", (installation_id,)):
            conn.execute("""INSERT INTO ev_fleet.pack_snapshot
                (installation_id,measured_at,source,full_kwh,soc_fraction,reserve_fraction,charge_ceiling_fraction)
                VALUES (%s,%s,'DEMO_PACK',34,0.6,0.2,0.8)""", (installation_id, now))
        with conn.cursor() as cursor:
            cursor.executemany("""INSERT INTO ev_fleet.charging_point
                (charging_point_id,display_name,latitude,longitude,effective_power_kw) VALUES (%s,%s,%s,%s,%s)
                ON CONFLICT(charging_point_id) DO NOTHING""", CHARGERS)
        shift = one(conn, """SELECT shift_id,ends_at FROM ev_fleet.work_shift
            WHERE demo_key='fleet-demo-shift-v1'""")
        if shift is None:
            shift = one(conn, """INSERT INTO ev_fleet.work_shift
                (vehicle_id,driver_id,starts_at,ends_at,created_by,demo_key)
                VALUES (%s,%s,%s,%s,%s,'fleet-demo-shift-v1') RETURNING shift_id,ends_at""",
                (VEHICLE_ID, driver_id, now, now + timedelta(hours=8), manager_id))
        return {"vehicle_id": VEHICLE_ID, "battery_id": BATTERY_ID, "manager_id": manager_id,
                "driver_id": driver_id, "installation_id": installation_id, "shift": shift}
