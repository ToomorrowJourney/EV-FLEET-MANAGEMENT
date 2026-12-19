from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .config import ROOT, SQL_BASE, canonical, cfg, file_sha, setting


def j(value):
    return Jsonb(value, dumps=canonical)


def connect(dsn: str | None = None, *, autocommit: bool = False):
    return psycopg.connect(
        dsn or cfg.dsn, autocommit=autocommit, row_factory=dict_row, connect_timeout=4,
        options="-c search_path=ev_battery,ev_shared,public -c timezone=UTC",
    )


@contextmanager
def db(dsn: str | None = None):
    with connect(dsn) as connection:
        yield connection


def one(conn, statement, params=()):
    return conn.execute(statement, params).fetchone()


def rows(conn, statement, params=()):
    return conn.execute(statement, params).fetchall()


def audit(conn, action, resource, key, *, actor=None, request=None, before=None, after=None):
    conn.execute(
        """INSERT INTO audit_log
           (actor_kind,actor_user_id,action,resource_type,resource_id,request_id,before_data,after_data)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
        ("USER" if actor else "SYSTEM", actor, action, resource, str(key), request,
         j(before) if before is not None else None, j(after) if after is not None else None),
    )


def without_transaction(path: Path) -> str:
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    return "\n".join(line for line in lines if line.strip() not in {"BEGIN;", "COMMIT;"})


def grant_runtime(conn):
    user = setting("DB_USER", "battery_app")
    password = setting("DB_PASSWORD")
    if not password:
        raise ValueError("Set EV_DB_PASSWORD before provisioning the runtime role")
    ident = sql.Identifier(user)
    if one(conn, "SELECT current_user AS name")["name"] == user:
        raise ValueError("Runtime and migration users must differ")
    if not one(conn, "SELECT 1 FROM pg_roles WHERE rolname=%s", (user,)):
        conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(ident, sql.Literal(password)))
    conn.execute(sql.SQL("GRANT USAGE ON SCHEMA ev_battery,ev_shared TO {}").format(ident))
    conn.execute(sql.SQL("GRANT SELECT,INSERT,UPDATE ON ALL TABLES IN SCHEMA ev_battery,ev_shared TO {}").format(ident))
    conn.execute(sql.SQL("GRANT DELETE ON ev_shared.login_throttle, ev_shared.app_session TO {}").format(ident))
    conn.execute(sql.SQL("REVOKE UPDATE ON audit_log,event_registry,telemetry,prediction,quality_report,"
                         "alert_evidence,delivery_attempt,broker_ack,event_timing,mock_fleet_receipt FROM {}").format(ident))
    conn.execute(sql.SQL("REVOKE ALL ON ev_shared.vehicle_battery_installation FROM {}").format(ident))


def grant_fleet_runtime(conn):
    user = setting("FLEET_DB_USER", "fleet_app")
    password = setting("FLEET_DB_PASSWORD")
    if not password:
        return
    if user in {setting("DB_USER", "battery_app"), one(conn, "SELECT current_user AS name")["name"]}:
        raise ValueError("Fleet runtime must have its own database role")
    ident = sql.Identifier(user)
    if not one(conn, "SELECT 1 FROM pg_roles WHERE rolname=%s", (user,)):
        conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(ident, sql.Literal(password)))
    privileges = (
        "GRANT USAGE ON SCHEMA ev_shared,ev_fleet TO {}",
        "GRANT SELECT (vehicle_id, display_name, status) ON ev_shared.vehicle TO {}",
        "GRANT SELECT (battery_id, display_name, status, profile_id) ON ev_shared.battery TO {}",
        "GRANT SELECT (user_id, display_name, role_code, is_active) ON ev_shared.app_user TO {}",
        "GRANT SELECT,INSERT ON ev_shared.vehicle_battery_installation TO {}",
        "GRANT UPDATE (valid_until, closed_by, closed_at, closed_reference) ON ev_shared.vehicle_battery_installation TO {}",
        "GRANT SELECT ON ALL TABLES IN SCHEMA ev_fleet TO {}",
        "GRANT INSERT ON ev_fleet.task,ev_fleet.route_plan,ev_fleet.route_stop,ev_fleet.assignment,ev_fleet.work_shift TO {}",
        "GRANT UPDATE (status) ON ev_fleet.task TO {}",
    )
    for statement in privileges:
        conn.execute(sql.SQL(statement).format(ident))


def migrate(*, timescale=False, grant=False, dsn=None):
    plan = [SQL_BASE / "00_shared_demo.sql", SQL_BASE / "01_create_schema.sql"]
    if timescale:
        plan.append(SQL_BASE / "02_enable_timescaledb.sql")
    plan.extend(sorted((ROOT / "DATABASE/battery/migrations").glob("*.sql")))
    target = dsn or cfg.migration_dsn
    if not target:
        raise ValueError("Set EV_MIGRATION_DSN")
    with connect(target, autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(94823171)")
        conn.execute("""CREATE TABLE IF NOT EXISTS public.battery_migration
                         (name text PRIMARY KEY, sha256 text NOT NULL,
                          applied_at timestamptz NOT NULL DEFAULT clock_timestamp())""")
        applied = {row["name"]: row["sha256"] for row in rows(conn, "SELECT * FROM public.battery_migration")}
        if "00_shared_demo.sql" not in applied:
            existing = one(conn, "SELECT to_regnamespace('ev_shared') AS shared,to_regnamespace('ev_battery') AS battery")
            if existing["shared"] or existing["battery"]:
                raise ValueError("Existing baseline needs catalogue verification before adoption")
        for path in plan:
            checksum = file_sha(path)
            if path.name in applied:
                if applied[path.name] != checksum:
                    raise ValueError(f"Migration checksum changed for {path.name}")
                continue
            with conn.transaction():
                conn.execute(without_transaction(path), prepare=False)
                conn.execute("INSERT INTO public.battery_migration(name,sha256) VALUES (%s,%s)", (path.name, checksum))
        if grant:
            with conn.transaction():
                grant_runtime(conn)
                grant_fleet_runtime(conn)
        return rows(conn, "SELECT name,sha256,applied_at FROM public.battery_migration ORDER BY name")


def heartbeat(conn, worker, **detail):
    conn.execute("""INSERT INTO worker_health(worker,updated_at,detail)
                    VALUES (%s,clock_timestamp(),%s)
                    ON CONFLICT(worker) DO UPDATE SET updated_at=excluded.updated_at,detail=excluded.detail""",
                 (worker, j(detail)))

