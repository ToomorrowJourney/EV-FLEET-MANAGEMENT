from datetime import datetime, timedelta
from uuid import uuid4

import pytest

from conftest import Browser,PASSWORD
from ev_battery.admin_cli import create_operator
from ev_battery.auth import COOKIE,PASSWORD as HASHER,hash_token
from ev_battery.config import cfg,utcnow
from ev_battery.db import db,j,one
from ev_battery.workers.jobs import run_once

pytestmark=pytest.mark.integration


def test_tc_p01_source_mapping(client):
    base=next(r for r in client.get("/api/v1/sources").json() if r["source_code"]=="demo_fixture_v1")
    valid={**base["mapping_config"],"source_code":"tc01-"+uuid4().hex,"source_name":"Nguồn CELL test"}
    invalid={**valid,"measurement_level":"PACK","source_code":"bad-"+uuid4().hex}
    assert client.mutate("/sources",json=invalid).status_code==422
    created=client.mutate("/sources",json=valid)
    assert created.status_code==201,created.text
    source=created.json()
    patch=client.patch("/api/v1/sources/"+source["source_id"],json={"mapping":valid,"expected_revision":1},
                       headers={"Origin":cfg.origin,"X-CSRF-Token":client.csrf})
    assert patch.status_code==200 and patch.json()["config_revision"]==2
    with db() as conn:
        assert one(conn,"SELECT count(*) AS n FROM audit_log WHERE resource_id=%s",(source["source_id"],))["n"]==2


def test_tc_p02_import_publish_and_idempotency(client,import_file):
    key=uuid4().hex
    ids,report,data=import_file(key=key)
    from pathlib import Path
    from conftest import TESTS
    raw=(TESTS/"fixtures/demo_cell.csv").read_bytes()
    accepted=client.mutate("/datasets/import",data=data,files={"file":("fixture.csv",raw,"text/csv")},
                           headers={"Idempotency-Key":key})
    assert accepted.status_code==202 and accepted.json()==ids and report["valid_rows"]==6
    different=client.mutate("/datasets/import",data=data,files={"file":("fixture.csv",raw+b"\n","text/csv")},
                            headers={"Idempotency-Key":key})
    assert different.status_code==409
    invalid=b"time_s,vehicle_id,scenario,voltage_v,temperature_c\n0,EV,smoke,3.2,\n"
    failed,detail,_=import_file(invalid,do_publish=False)
    assert detail["invalid_rows"]==1 and detail["issues"][0]["code"]=="MISSING_FEATURE"
    assert client.mutate("/datasets/"+failed["dataset_version_id"]+"/publish").status_code==409
    assert client.get("/api/v1/datasets/"+failed["dataset_version_id"]).json()["status"]=="REJECTED"


def test_tc_p14_login_rate_origin(services):
    username="rate-"+uuid4().hex[:10]
    create_operator(username,PASSWORD)
    with Browser(__import__("ev_battery.api",fromlist=["app"]).app,base_url=cfg.origin) as session:
        wrong_origin=session.post("/api/v1/auth/login",json={"username":username,"password":PASSWORD},
                                  headers={"Origin":"http://other.invalid"})
        assert wrong_origin.status_code==403
        assert session.login(username).status_code==200
        for _ in range(cfg.login_attempts):
            response=session.login(username,"wrong")
            assert response.status_code==401 and response.json()["code"]=="LOGIN_DENIED"
        assert session.login(username,PASSWORD).status_code==429


def test_tc_p15_auth_required_role_and_expiry(client):
    from ev_battery.api import app
    role="driver-"+uuid4().hex[:10]
    with Browser(app,base_url=cfg.origin) as anonymous:
        assert anonymous.get("/api/v1/sources").status_code==401
        with db() as conn:
            conn.execute("INSERT INTO app_user(username,display_name,role_code,password_hash) VALUES (%s,%s,'DRIVER',%s)",
                         (role,role,HASHER.hash(PASSWORD)))
        assert anonymous.login(role).status_code==200
        assert anonymous.get("/api/v1/sources").status_code==403
    token=client.cookies.get(COOKIE)
    with db() as conn:
        conn.execute("UPDATE app_session SET expires_at=clock_timestamp()-interval '1 day' WHERE session_hash=%s",
                     (hash_token(token),))
    assert client.get("/api/v1/sources").status_code==401


def test_tc_p16_logout_revokes(client):
    token=client.cookies.get(COOKIE)
    result=client.mutate("/auth/logout")
    assert result.status_code==204 and "Max-Age=0" in result.headers["set-cookie"]
    result=client.get("/api/v1/auth/me",headers={"Cookie":COOKIE+"="+token})
    assert result.status_code==401
    with db() as conn:
        assert one(conn,"SELECT revoked_at FROM app_session WHERE session_hash=%s",(hash_token(token),))["revoked_at"]


def test_tc_p17_csrf_preserves_state(client,import_file):
    ids,_,_=import_file(do_publish=False)
    path="/api/v1/datasets/"+ids["dataset_version_id"]
    assert client.get(path).json()["status"]=="READY"
    result=client.post(path+"/publish",headers={"Origin":cfg.origin})
    assert result.status_code==403 and result.json()["code"]=="CSRF_DENIED"
    assert client.get(path).json()["status"]=="READY"


def test_tc_p18_account_management_and_sessions(client):
    from ev_battery.api import app
    user="account-"+uuid4().hex[:10]
    create=client.mutate("/admin/accounts",json={"username":user,"password":PASSWORD,"display_name":"Operator"})
    assert create.status_code==201,create.text
    key=create.json()["user_id"]
    with Browser(app,base_url=cfg.origin) as operator:
        assert operator.login(user).status_code==200
        assert operator.mutate("/admin/accounts",json={"username":"no-permission","password":PASSWORD,
                                                    "display_name":"Blocked"}).status_code==403
        assert operator.mutate("/admin/accounts/"+key+"/lock").status_code==403
        assert operator.mutate("/admin/accounts/"+key+"/unlock").status_code==403
        assert operator.mutate("/admin/accounts/"+key+"/reset-password",json={"password":PASSWORD}).status_code==403
        assert client.mutate("/admin/accounts/"+key+"/lock").status_code==200
        assert operator.get("/api/v1/auth/me").status_code==401
        assert operator.login(user).status_code==401
        assert client.mutate("/admin/accounts/"+key+"/unlock").status_code==200
        assert operator.login(user).status_code==200
        new_password="fresh-"+PASSWORD
        assert client.mutate("/admin/accounts/"+key+"/reset-password",json={"password":new_password}).status_code==200
        assert operator.get("/api/v1/auth/me").status_code==401
        assert operator.login(user,PASSWORD).status_code==401
        assert operator.login(user,new_password).status_code==200
    with db() as conn:
        assert one(conn,"SELECT count(*) AS n FROM audit_log WHERE resource_type='app_user' AND resource_id=%s",(key,))["n"]==4

