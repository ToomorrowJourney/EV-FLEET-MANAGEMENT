from pathlib import Path
from time import monotonic,sleep
from uuid import UUID,uuid4

from fastapi.testclient import TestClient
import pytest
from psycopg.conninfo import conninfo_to_dict

from ev_battery.admin_cli import create_operator,seed_demo
from ev_battery.api import app
from ev_battery.config import ROOT,cfg,setting
from ev_battery.db import connect,db,migrate,one
from ev_battery.resources import counters
from ev_battery.workers.broker import ensure_topic
from ev_battery.workers.consumer import Contexts,commit_batch,kafka_consumer,persist_batch
from ev_battery.workers.jobs import run_once

TESTS=Path(__file__).resolve().parent
PASSWORD="DACN-local-test-2026"


class Browser(TestClient):
    def __init__(self,*args,**kwargs):
        # Each independent browser fixture gets a separate peer rate-limit bucket.
        identifier=uuid4().int
        kwargs.setdefault("client",(f"127.{(identifier>>16)&255}.{(identifier>>8)&255}.{identifier&255}",50000))
        super().__init__(*args,**kwargs)

    def login(self,user,password=PASSWORD):
        response=self.post("/api/v1/auth/login",json={"username":user,"password":password},headers={"Origin":cfg.origin})
        if response.status_code==200:
            self.csrf=response.json()["csrf_token"]
        return response

    def mutate(self,path,**kw):
        headers=kw.pop("headers",{})
        return self.post("/api/v1"+path,headers={"Origin":cfg.origin,"X-CSRF-Token":self.csrf,**headers},**kw)


@pytest.fixture(scope="session")
def services():
    if setting("RUN_INTEGRATION")!="1":
        pytest.skip("Requires a separate PostgreSQL database and Kafka topic")
    names=[conninfo_to_dict(dsn).get("dbname","") for dsn in (cfg.dsn,cfg.migration_dsn)]
    if (cfg.mode!="test" or names[0]!=names[1] or not names[0].startswith("dacn_tests_")
        or not cfg.topic.startswith("battery.telemetry.test.")):
        pytest.fail("Use test mode, a dacn_tests_ database and dedicated battery.telemetry.test.* topic")
    with connect(cfg.migration_dsn,autocommit=True) as conn:
        fresh=one(conn,"SELECT to_regnamespace('ev_battery') IS NULL AS new")["new"]
    applied=migrate(timescale=setting("TIMESCALE").lower()=="true",grant=True)
    assert applied==migrate(timescale=setting("TIMESCALE").lower()=="true",grant=True)
    with db() as conn:
        assert one(conn,"SELECT current_user AS name")["name"]!=conninfo_to_dict(cfg.migration_dsn)["user"]
        assert one(conn,"SELECT count(*) AS n FROM app_user")["n"]==0 if fresh else True
    ensure_topic()
    user="test-admin-"+uuid4().hex[:8]
    owner=create_operator(user,PASSWORD)
    seed=seed_demo(user,8)
    return {"username":user,"user_id":owner,**seed}


@pytest.fixture
def client(services):
    with Browser(app,base_url=cfg.origin) as browser:
        login=browser.login(services["username"])
        assert login.status_code==200,login.text
        yield browser


@pytest.fixture
def import_file(client):
    def run(payload=None,*,key=None,source_code="demo_fixture_v1",version=None,rounds=6,do_publish=True):
        raw=payload or (TESTS/"fixtures/demo_cell.csv").read_bytes()
        if not version:
            version=uuid4().hex[:10]
        source=next(s for s in client.get("/api/v1/sources").json() if s["source_code"]==source_code)
        data={"source_id":source["source_id"],"dataset_name":"Fixture "+source_code,"version_tag":version}
        headers={"Idempotency-Key":key} if key else {}
        queued=client.mutate("/datasets/import",data=data,files={"file":("fixture.csv",raw,"text/csv")},headers=headers)
        assert queued.status_code==202,queued.text
        ids=queued.json()
        for _ in range(rounds):
            job=client.get(ids["status_url"]).json()
            if job["status"] in {"SUCCEEDED","FAILED","CANCELLED"}:
                break
            run_once("IMPORT")
        report=client.get("/api/v1/datasets/"+ids["dataset_version_id"]+"/quality-report")
        assert report.status_code==200,report.text
        if do_publish:
            published=client.mutate("/datasets/"+ids["dataset_version_id"]+"/publish")
            assert published.status_code==200,published.text
        return ids,report.json(),data
    return run


@pytest.fixture
def published(import_file):
    return import_file()


@pytest.fixture
def queue(client,published):
    def make(*,pair=1,speed=1000,stamp=None,model=None,policy=None,key=None):
        ids,report,_=published
        series=next(iter(report["details"]["series"]))
        body={"dataset_version_id":ids["dataset_version_id"],"mappings":[{"series_id":series,"vehicle_id":f"DEMO-EV-{pair:03}",
                      "battery_id":f"DEMO-BAT-{pair:03}"}],"speed":speed,"use_default":not bool(model or policy)}
        if model or policy:
            body.update(model_version_id=str(model),policy_version_id=str(policy))
        if stamp:
            body["anchor"]=stamp.isoformat()
        headers={"Idempotency-Key":key} if key else {}
        return client.mutate("/replay-runs",json=body,headers=headers)
    return make


@pytest.fixture
def consume():
    def drain(run_id,*,minutes=.45,force_failure=False, until=None):
        deadline=monotonic()+minutes*60
        broker=kafka_consumer()
        contexts=Contexts()
        try:
            with connect(autocommit=True) as conn:
                while monotonic()<deadline:
                    messages=[m for m in broker.consume(16,.25) if not m.error()]
                    if messages:
                        persist_batch(conn,messages,contexts,force_failure=force_failure)
                        commit_batch(broker,messages)
                    report=counters(conn,run_id)
                    if until is not None and until(conn,report):
                        return report
                    if until is None and report["broker_ack"] and not report["backlog"]:
                        return report
        finally:
            broker.close()
        pytest.fail(f"Kafka did not drain for {run_id}: {report}")
    return drain

