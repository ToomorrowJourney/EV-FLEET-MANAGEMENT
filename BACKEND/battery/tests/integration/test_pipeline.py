from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
import os
from pathlib import Path
from socket import SHUT_RDWR
import subprocess
import sys
from threading import Thread
from time import monotonic,sleep
from uuid import UUID,uuid4

from confluent_kafka import TopicPartition
from fastapi.testclient import TestClient
import httpx
import pytest

from conftest import TESTS
from ev_battery.admin_cli import model_row,policy_register,provision_service
from ev_battery.analytics import export,read_snapshot,reconcile
from ev_battery.config import ROOT,SERVICE,cfg,setting,utcnow,write_json
from ev_battery.db import connect,db,j,one,rows
from ev_battery.mock_fleet import Delivery,app as fleet_app,store_receipt
from ev_battery.resources import counters
from ev_battery.workers.broker import Sender,ack_batch
from ev_battery.workers.consumer import Contexts,commit_batch,kafka_consumer,persist_batch
from ev_battery.workers.jobs import run_once
from ev_battery.workers.outbox import outbox_once

pytestmark=pytest.mark.integration


def evidence(name,contents):
    target=setting("TEST_EVIDENCE_DIR")
    if target:
        folder=Path(target)
        folder.mkdir(parents=True,exist_ok=True)
        write_json(folder/(name+".json"),contents)


def wait_for(check,timeout=10):
    end=monotonic()+timeout
    while monotonic()<end:
        if value:=check():
            return value
        sleep(.05)
    pytest.fail("Timed out waiting for expected state")


def run_data(id):
    with db() as conn:
        return one(conn,"SELECT * FROM replay_run WHERE run_id=%s",(id,))


def event_for(run,id,*,v=3.21,t=42.0,stamp=None):
    mapping=run["config_snapshot"]["mappings"][0]
    return {"schema_version":"1","run_id":run["run_id"],"source_id":run["source_id"],"profile_id":run["profile_id"],
            "dataset_version_id":run["dataset_version_id"],"measurement_level":"CELL","source_type":"SIMULATED",
            "event_id":id,"source_sample_id":"fixture-"+id,"event_time":stamp or utcnow(),"is_replay":True,
            "vehicle_id":mapping["vehicle_id"],"battery_id":mapping["battery_id"],"voltage_v":v,"temperature_c":t}


def send(run,messages,*,record=True):
    producer=Sender()
    for i,msg in enumerate(messages):
        producer.send(i,msg)
    confirmed=sorted(producer.drained())
    assert not producer.errors and len(confirmed)==len(messages)
    if record:
        with db() as conn:
            ack_batch(conn,run["run_id"],confirmed)
            if run["status"]=="CREATED":
                conn.execute("""UPDATE replay_run SET status='COMPLETED',started_at=clock_timestamp(),
                                ended_at=clock_timestamp() WHERE run_id=%s AND status='CREATED'""",(run["run_id"],))
                conn.execute("""UPDATE background_job SET status='SUCCEEDED',started_at=clock_timestamp(),
                                finished_at=clock_timestamp(),progress_percent=100 WHERE job_id=%s AND status='PENDING'""",
                             (run["job_id"],))
    return confirmed


def test_tc_p03_stop_preserves_confirmed_backlog(client,queue,consume):
    result=queue(speed=0.15)
    assert result.status_code==202,result.text
    run_id=result.json()["run_id"]
    with ThreadPoolExecutor(max_workers=1) as pool:
        running=pool.submit(run_once,"REPLAY")
        def catch_backlog():
            view=client.get("/api/v1/replay-runs/"+run_id).json()
            return view["counters"]["backlog"]>0 and view
        before=wait_for(catch_backlog,15)
        assert before["status"]=="RUNNING"
        stopped=client.mutate("/replay-runs/"+run_id+"/stop")
        assert stopped.json()["status"]=="STOP_REQUESTED"
        running.result(timeout=15)
    assert run_data(run_id)["status"]=="STOPPED"
    after=consume(run_id)
    assert after["broker_ack"]<6 and after["reconciled"]==after["broker_ack"] and after["backlog"]==0
    assert client.mutate("/replay-runs/"+run_id+"/stop").json()["status"]=="STOPPED"


def test_tc_p04_and_p06_inference_failure(client,queue,consume,services):
    run=run_data(queue(pair=2).json()["run_id"])
    events=[event_for(run,"missing",t=None),event_for(run,"warm-valid",t=52)]
    send(run,events)
    stats=consume(run["run_id"])
    assert stats["processed"]==1 and stats["quarantined"]==1
    p=client.get("/api/v1/predictions",params={"run_id":run["run_id"],"include_replay":"true"}).json()["items"][0]
    assert p["predicted_label"]=="ANOMALOUS"
    q=client.get("/api/v1/quarantine",params={"run_id":run["run_id"],"reason":"MISSING_FEATURE"}).json()
    assert len(q)==1 and q[0]["event_id"]=="missing"
    with db() as conn:
        pid=one(conn,"""INSERT INTO battery_profile(profile_code,measurement_level,chemistry,schema_version)
                      VALUES (%s,'PACK','LFP','1') RETURNING profile_id""",("PACK-TEST-"+uuid4().hex,))["profile_id"]
        foreign=one(conn,"""INSERT INTO model_version(profile_id,model_name,version_tag,artifact_uri,artifact_sha256,
                  feature_schema,label_mapping,training_manifest,library_versions,status,created_by)
                  SELECT %s,'pack-test',%s,artifact_uri,artifact_sha256,feature_schema,label_mapping,
                         training_manifest,library_versions,'VALIDATED',created_by
                  FROM model_version WHERE model_version_id=%s RETURNING model_version_id""",
                    (pid,uuid4().hex,services["model_version_id"]))["model_version_id"]
    assert queue(model=foreign,policy=services["policy_version_id"]).status_code==409
    failing=run_data(queue(pair=2).json()["run_id"])
    send(failing,[event_for(failing,"model-error",t=37)])
    stats=consume(failing["run_id"],force_failure=True)
    assert stats["failed"]==1
    failure=client.get("/api/v1/predictions",params={"run_id":failing["run_id"],"include_replay":"true"}).json()["items"][0]
    assert failure["processing_status"]=="FAILED" and failure["predicted_label"] is None
    assert failure["reason_code"]=="IFD_INFERENCE_ERROR"


def test_tc_p05_hard_exit_after_db_and_kafka_recovery(queue,consume):
    run=run_data(queue(pair=3).json()["run_id"])
    first=event_for(run,"recovery")
    ordinal,event_id,partition,offset,sent_at=send(run,[first])[0]
    group=cfg.group+".crash."+uuid4().hex
    env={**os.environ, "PYTHONPATH": os.pathsep.join(map(str,(SERVICE/"src",ROOT/"AI/battery/src")))}
    crash=subprocess.run([sys.executable,str(TESTS/"fixtures/crash_consumer.py"),str(partition),str(offset),group],
                         env=env,check=False,capture_output=True,timeout=22)
    assert crash.returncode==47,crash.stderr.decode(errors="replace")
    with db() as conn:
        assert one(conn,"SELECT count(*) AS n FROM prediction WHERE run_id=%s",(run["run_id"],))["n"]==1
    receiver=kafka_consumer(group)
    receiver.unsubscribe()
    coord=TopicPartition(cfg.topic,partition)
    try:
        current=receiver.committed([coord],timeout=5)[0].offset
        assert current<0 or current<=offset
        receiver.assign([TopicPartition(cfg.topic,partition,offset)])
        end=monotonic()+10
        msg=None
        while monotonic()<end and not msg:
            item=receiver.poll(.5)
            if item and not item.error():
                msg=item
        assert msg and msg.offset()==offset
        with connect(autocommit=True) as conn:
            persist_batch(conn,[msg],Contexts())
            commit_batch(receiver,[msg])
        assert receiver.committed([coord],timeout=5)[0].offset==offset+1
    finally:
        receiver.close()
    send(run,[first,{**first,"voltage_v":3.6}],record=False)
    stats=consume(run["run_id"],until=lambda _,r:r["duplicates"]==1 and r["conflicts"]==1)
    assert stats["broker_ack"]==stats["reconciled"]==stats["processed"]==1
    with db() as conn:
        assert one(conn,"SELECT count(*) AS n FROM telemetry WHERE run_id=%s",(run["run_id"],))["n"]==1
        assert one(conn,"SELECT count(*) AS n FROM audit_log WHERE resource_id=%s",(f"{run['run_id']}/recovery",))["n"]==1
    evidence("TC-P05",{"status":"PASS","run_id":run["run_id"],"partition":partition,"broker_offset":offset,
                       "child_exit_code":crash.returncode,"committed_before_restart":current,
                       "committed_after_restart":offset+1,"counters":stats})


def test_registry_uses_database_clock_when_consumer_clock_is_ahead(queue,consume,monkeypatch):
    from ev_battery.workers import consumer
    run=run_data(queue(pair=8).json()["run_id"])
    messages=[event_for(run,f"clock-{index}",t=temperature) for index,temperature in enumerate((25,25,44,None))]
    send(run,messages)
    monkeypatch.setattr(consumer,"utcnow",lambda:utcnow()+timedelta(seconds=2))
    state=consume(run["run_id"])
    assert state["processed"]==3 and state["quarantined"]==1
    with db() as conn:
        times=rows(conn,"SELECT ingested_at,processed_at FROM event_registry WHERE run_id=%s",(run["run_id"],))
    assert len(times)==4 and all(row["processed_at"]>=row["ingested_at"] for row in times)


def alternate_versions(services,tmp_path):
    with db() as conn:
        base=one(conn,"SELECT * FROM model_version WHERE model_version_id=%s",(services["model_version_id"],))
        actor=services["user_id"]
        alternate=model_row(conn,base["training_manifest"],base["artifact_sha256"],base["artifact_uri"],
                            "integration-fixture-alt",uuid4().hex,actor)
        txt=(SERVICE/"configs/policies/demo.yaml").read_text(encoding="utf8")
        path=tmp_path/"policy.yaml"
        path.write_text(txt.replace('version_tag: "1"','version_tag: "'+uuid4().hex+'"'),encoding="utf8")
        policy=policy_register(conn,path,actor)
        return alternate["model_version_id"],policy["policy_version_id"]


def test_tc_p07_and_p13_versions_binding_and_rollback(client,queue,consume,services,tmp_path):
    profile=str(services["profile_id"])
    path="/model-bindings/"+profile
    original=client.get("/api/v1"+path).json()
    old=queue(pair=4).json()["run_id"]
    model,policy=alternate_versions(services,tmp_path)
    activated=client.mutate(path+"/activate",json={"model_version_id":str(model),"policy_version_id":str(policy),
                                                  "expected_revision":original["revision"]})
    assert activated.status_code==200,activated.text
    new=queue(pair=4).json()["run_id"]
    assert str(run_data(new)["model_version_id"])==str(model)
    assert str(run_data(new)["policy_version_id"])==str(policy)
    stale=client.mutate(path+"/rollback",json={"model_version_id":original["model_version_id"],
                                              "expected_revision":original["revision"]})
    assert stale.status_code==409
    restored=client.mutate(path+"/rollback",json={"model_version_id":original["model_version_id"],
                                                  "expected_revision":original["revision"]+1})
    assert restored.status_code==200
    restored_policy=client.mutate("/policy-bindings/"+profile+"/restore",json={"policy_version_id":original["policy_version_id"],
                                                                             "expected_revision":original["revision"]+2})
    assert restored_policy.status_code==200
    for id in (old,new):
        run=run_data(id)
        send(run,[event_for(run,"pinned",t=25)])
        consume(id)
        items=client.get("/api/v1/predictions",params={"run_id":id,"include_replay":"true"}).json()["items"]
        proof=client.get("/api/v1/predictions/"+items[0]["prediction_id"]+"/evidence").json()
        assert proof["policy_version_id"]==str(run["policy_version_id"])
        assert proof["model_version_id"]==str(run["model_version_id"])
    assert str(run_data(old)["model_version_id"])==original["model_version_id"]


def test_tc_p08_p09_service_scope_and_freshness(client,queue,consume):
    endpoint="/api/v1/internal/battery-assessments"
    secret="test-scope-"+uuid4().hex
    reference=utcnow()-timedelta(minutes=10)
    provision_service("fleet-test-"+uuid4().hex,secret,["DEMO-EV-005","DEMO-EV-006"],["DEMO-BAT-005","DEMO-BAT-006"],True)
    headers={"Authorization":"Bearer "+secret}
    for pair,key,timer,temperature in ((5,"old",reference,25),(6,"invalid",utcnow()-timedelta(seconds=5),None)):
        id=queue(pair=pair).json()["run_id"]
        run=run_data(id)
        send(run,[event_for(run,key,t=temperature,stamp=timer)])
        consume(id)
    args={"vehicle_id":"DEMO-EV-005","include_replay":"true","limit":1}
    assert client.get(endpoint,params=args).status_code==401
    response=client.get(endpoint,params=args,headers=headers)
    assert response.status_code==200,response.text
    assert response.json()["data_status"]=="STALE" and len(response.json()["items"])==1
    assert client.get(endpoint,params={**args,"include_replay":"false"},headers=headers).json()["data_status"]=="MISSING"
    assert client.get(endpoint,params={**args,"vehicle_id":"DEMO-EV-006"},headers=headers).json()["data_status"]=="INVALID"
    assert client.get(endpoint,params={**args,"vehicle_id":"DEMO-EV-007"},headers=headers).status_code==403
    assert client.get(endpoint,params={**args,"battery_id":"DEMO-BAT-007"},headers=headers).status_code==403
    limited=secret+"ro"
    provision_service("fleet-real-"+uuid4().hex,limited,["DEMO-EV-005"],["DEMO-BAT-005"],False)
    assert client.get(endpoint,params=args,headers={"Authorization":"Bearer "+limited}).status_code==403
    interval={**args,"from":(utcnow()-timedelta(minutes=3)).isoformat(),"to":utcnow().isoformat()}
    assert client.get(endpoint,params=interval,headers=headers).json()["data_status"]=="MISSING"


@pytest.mark.e2e
def test_tc_p10_e2e_dw_lost_receipt_and_snapshots(client,queue,consume,tmp_path):
    id=queue(pair=7,key=uuid4().hex).json()["run_id"]
    assert run_once("REPLAY")
    stats=consume(id)
    assert stats["processed"]==stats["broker_ack"]==6
    lookup=client.get("/api/v1/alerts",params={"run_id":id,"include_replay":"true"}).json()
    assert len(lookup)==1 and lookup[0]["technical_status"]=="RESOLVED",lookup
    alert=lookup[0]["alert_id"]
    detail=client.get("/api/v1/alerts/"+alert).json()
    assert len(detail["evidence"])==3
    pred=detail["evidence"][0]["prediction_id"]
    proof=client.get("/api/v1/predictions/"+pred+"/evidence").json()
    assert proof["raw_locator"] and proof["source_sample_id"] and proof["telemetry"]["voltage_v"]>0
    before=export(id,destination=tmp_path/"snapshots")
    assert read_snapshot(before)["phase"]=="PARTIAL"
    assert export(id,destination=tmp_path/"snapshots")==before
    bad=before.parent/".staging-abandoned"
    bad.mkdir()
    with pytest.raises(FileNotFoundError):
        read_snapshot(bad)
    calls=[]
    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.headers["Authorization"]!="Bearer "+cfg.fleet_token:
                self.send_error(401)
                return
            if self.headers["Idempotency-Key"]!=data["delivery_id"]:
                self.send_error(422)
                return
            calls.append(data["delivery_id"])
            status,receipt=store_receipt(Delivery.model_validate(data))
            if len(calls)==1:
                self.connection.shutdown(SHUT_RDWR)
                self.connection.close()
                return
            encoded=receipt.model_dump_json().encode()
            self.send_response(status)
            self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)
        def log_message(self,*_):
            pass
    with ThreadingHTTPServer(("127.0.0.1",0),Receiver) as server:
        thread=Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            with httpx.Client(timeout=4,trust_env=False) as sender:
                url=f"http://127.0.0.1:{server.server_port}/api/v1/fleet/battery-events"
                # Claim any unrelated alerts left by previous test runs with a separate rejection path.
                with db() as conn:
                    conn.execute("""UPDATE delivery_outbox SET next_attempt_at=clock_timestamp()+interval '1 hour'
                                    WHERE alert_id<>%s AND status IN ('PENDING','RETRY')""",(alert,))
                assert outbox_once(sender,url=url)
                data=client.get("/api/v1/alerts/"+alert+"/deliveries").json()[0]
                assert data["status"]=="RETRY" and data["attempts"][0]["error_message"]=="FLEET_NETWORK"
                assert wait_for(lambda:outbox_once(sender,url=url),timeout=6)
                data=client.get("/api/v1/alerts/"+alert+"/deliveries").json()[0]
                assert data["status"]=="ACKNOWLEDGED" and len(data["attempts"])==2
                assert calls==[data["delivery_id"],data["delivery_id"]]
        finally:
            server.shutdown()
            thread.join(timeout=3)
    with TestClient(fleet_app) as fleet:
        path="/api/v1/fleet/battery-events"
        headers={"Authorization":"Bearer "+cfg.fleet_token,"Idempotency-Key":data["delivery_id"]}
        accepted=fleet.post(path,json=data["payload"],headers=headers)
        assert accepted.status_code==200 and accepted.json()["receipt_reference"]==data["receipt_reference"]
        conflict=fleet.post(path,json={**data["payload"],"severity":"CRITICAL"},headers=headers)
        assert conflict.status_code==409
    with db() as conn:
        assert one(conn,"SELECT count(*) AS n FROM mock_fleet_receipt WHERE delivery_id=%s",(data["delivery_id"],))["n"]==1
    after=export(id,destination=tmp_path/"snapshots")
    assert after!=before and read_snapshot(after)["phase"]=="FINAL"
    report=reconcile(after)
    assert report["status"]=="PASS"
    assert report["gold"]=={"telemetry_gold":6,"telemetry_silver":6,"alert_episodes":1,"evidence_links":3,
                            "delivery_gold":1,"delivery_silver":1,"attempt_gold":2,"attempt_silver":2,"ack_gold":1,"ack_silver":1}
    with db() as conn:
        another=one(conn,"""INSERT INTO alert(run_id,profile_id,vehicle_id,battery_id,policy_version_id,alert_code,severity)
                       SELECT run_id,profile_id,vehicle_id,battery_id,policy_version_id,'TC10_REFUSAL','CRITICAL'
                       FROM alert WHERE alert_id=%s RETURNING alert_id""",(alert,))["alert_id"]
        rejected_id=uuid4()
        payload={**data["payload"], "alert_id":str(another), "delivery_id":str(rejected_id), "severity":"CRITICAL"}
        conn.execute("INSERT INTO delivery_outbox(delivery_id,alert_id,payload) VALUES (%s,%s,%s)",
                     (rejected_id,another,j(payload)))
    with httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(409))) as rejected:
        assert outbox_once(rejected,url="http://127.0.0.1/refusal")
    refusal=client.get("/api/v1/alerts/"+str(another)+"/deliveries").json()[0]
    assert refusal["status"]=="REJECTED" and refusal["attempts"][0]["http_status"]==409
    assert client.mutate("/auth/logout").status_code==204
    evidence("TC-P10-DW",{"status":"PASS","mode":"MOCK","run_id":id,"alert_id":alert,"delivery_id":data["delivery_id"],
                         "receipt_reference":data["receipt_reference"],"outcomes":[{"attempt":a["attempt_no"],
                         "outcome":a["outcome"],"http_status":a["http_status"],"error":a["error_message"]}
                         for a in data["attempts"]],"read_again_http_status":accepted.status_code,
                         "conflict_http_status":conflict.status_code,"permanent_refusal":refusal["status"],
                         "before_ack":read_snapshot(before)["snapshot_id"],
                         "after_ack":read_snapshot(after)["snapshot_id"],"reconciliation":report})

