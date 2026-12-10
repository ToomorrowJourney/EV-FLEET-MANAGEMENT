from dataclasses import dataclass
import hashlib
from hmac import compare_digest
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import HTTPException, Request

from .config import cfg
from .db import audit, db, one

COOKIE = "evfleet_battery_session"
PASSWORD = PasswordHasher()
DUMMY_HASH = PASSWORD.hash(secrets.token_urlsafe(32))


@dataclass(frozen=True)
class Actor:
    user_id: str
    username: str
    display_name: str
    role_code: str
    can_manage_accounts: bool
    csrf_token: str
    session_hash: str

    def identity(self):
        return {key: value for key, value in vars(self).items() if key != "session_hash"}


def hash_token(value):
    return hashlib.sha256(value.encode()).hexdigest()


def csrf_for(session):
    return hash_token("battery:csrf:v1:" + session)


def error(status, code, message):
    return HTTPException(status, detail={"code": code, "message": message})


def check_origin(request: Request):
    trusted = {cfg.origin}
    if cfg.is_demo and cfg.dev_origin:
        trusted.add(cfg.dev_origin)
    if request.headers.get("origin") not in trusted:
        raise error(403, "ORIGIN_DENIED", "Request origin is not allowed")


def session_actor(request: Request):
    session = request.cookies.get(COOKIE, "")
    if not session or len(session) > 160:
        raise error(401, "AUTH_REQUIRED", "Sign in to continue")
    session_hash = hash_token(session)
    with db() as conn:
        result = one(conn,
                     """SELECT u.user_id,u.username,u.display_name,u.role_code,u.can_manage_accounts,s.csrf_hash
                        FROM app_session s JOIN app_user u USING(user_id)
                        WHERE s.session_hash=%s AND s.revoked_at IS NULL AND s.expires_at>clock_timestamp()
                          AND u.is_active""", (session_hash,))
    if not result:
        raise error(401, "AUTH_REQUIRED", "The session is invalid or has expired")
    csrf = csrf_for(session)
    if not compare_digest(result.pop("csrf_hash"), hash_token(csrf)):
        raise error(401, "AUTH_REQUIRED", "The session is invalid")
    return Actor(**result, csrf_token=csrf, session_hash=session_hash)


def admin(request: Request):
    actor = session_actor(request)
    if actor.role_code != "ADMIN":
        raise error(403, "ADMIN_REQUIRED", "Administrator access is required")
    return actor


def change_admin(request: Request):
    actor = admin(request)
    check_origin(request)
    supplied = request.headers.get("x-csrf-token", "")
    if not compare_digest(supplied.encode(), actor.csrf_token.encode()):
        raise error(403, "CSRF_DENIED", "A valid session CSRF token is required")
    return actor


def validate_mutation(conn, actor, *, management=False):
    # Serialize mutation authorization with account lock, reset and session revocation.
    user = one(conn, "SELECT * FROM app_user WHERE user_id=%s FOR UPDATE", (actor.user_id,))
    active = one(conn, """SELECT 1 FROM app_session WHERE session_hash=%s AND revoked_at IS NULL
                           AND expires_at>clock_timestamp()""", (actor.session_hash,))
    if not user or not user["is_active"] or not active:
        raise error(401, "AUTH_REQUIRED", "The session is invalid")
    if user["role_code"] != "ADMIN" or (management and not user["can_manage_accounts"]):
        raise error(403, "ACCOUNT_PERMISSION_REQUIRED" if management else "ADMIN_REQUIRED", "Permission is required")


def try_login(request: Request, username: str, password: str):
    check_origin(request)
    name = username.strip().lower()
    ip = request.client.host if request.client else "local"
    windows = sorted([(hash_token("account:" + name), cfg.login_attempts),
                      (hash_token("peer:" + ip), cfg.login_attempts * 5)])
    with db() as conn:
        attempts = []
        for key, limit in windows:
            row = one(conn, """INSERT INTO login_throttle(bucket,window_started,attempts)
                               VALUES (%s,clock_timestamp(),1) ON CONFLICT(bucket) DO UPDATE SET
                               window_started=CASE WHEN login_throttle.window_started < clock_timestamp()
                                   - make_interval(secs=>%s) THEN clock_timestamp() ELSE login_throttle.window_started END,
                               attempts=CASE WHEN login_throttle.window_started < clock_timestamp()
                                   - make_interval(secs=>%s) THEN 1 ELSE login_throttle.attempts+1 END
                               RETURNING attempts""", (key, cfg.login_window, cfg.login_window))
            attempts.append(row["attempts"] > limit)
        if any(attempts):
            return None, None, 429
        user = one(conn, "SELECT * FROM app_user WHERE username=%s FOR UPDATE", (name,))
        stored = user["password_hash"] if user and user["password_hash"] else DUMMY_HASH
        try:
            matched = PASSWORD.verify(stored, password)
        except VerificationError:
            matched = False
        if not matched or not user or not user["is_active"] or not user["password_hash"]:
            audit(conn, "LOGIN_DENIED", "authentication", "session", request=request.state.request_id)
            return None, None, 401
        conn.execute("DELETE FROM login_throttle WHERE bucket=%s", (hash_token("account:" + name),))
        token = secrets.token_urlsafe(32)
        csrf = csrf_for(token)
        session_hash = hash_token(token)
        conn.execute("""INSERT INTO app_session(session_hash,user_id,csrf_hash,expires_at)
                        VALUES (%s,%s,%s,clock_timestamp()+make_interval(secs=>%s))""",
                     (session_hash, user["user_id"], hash_token(csrf), cfg.session_seconds))
        audit(conn, "LOGIN", "authentication", user["user_id"], actor=user["user_id"], request=request.state.request_id)
        keys = ("user_id", "username", "display_name", "role_code", "can_manage_accounts")
        return token, Actor(**{k: user[k] for k in keys}, csrf_token=csrf, session_hash=session_hash), 200


def set_session_cookie(response, value):
    response.set_cookie(COOKIE, value, max_age=cfg.session_seconds, httponly=True, secure=cfg.secure_cookie,
                        samesite="lax", path="/")


def revoke_sessions(conn, user_id):
    conn.execute("UPDATE app_session SET revoked_at=clock_timestamp() WHERE user_id=%s AND revoked_at IS NULL", (user_id,))


def service_identity(request: Request):
    prefix, _, token = request.headers.get("authorization", "").partition(" ")
    if prefix.lower() != "bearer" or not token or len(token) > 512:
        raise error(401, "SERVICE_AUTH_REQUIRED", "Service bearer token is required")
    with db() as conn:
        identity = one(conn, """SELECT name,vehicle_ids,battery_ids,allow_replay FROM service_identity
                               WHERE token_hash=%s AND enabled""", (hash_token(token),))
    if not identity:
        raise error(401, "SERVICE_AUTH_REQUIRED", "Service authentication failed")
    return identity

