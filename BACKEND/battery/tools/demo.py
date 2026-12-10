"""Exercise the QTV and fleet contracts through the running Compose API."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import time
from uuid import uuid4

import httpx


def require(response,status):
    if response.status_code!=status:
        raise RuntimeError(f"{response.request.method} {response.request.url.path}: {response.status_code} {response.text}")
    return response.json() if status!=204 else None


def wait_until(action,done,s=90):
    end=time.monotonic()+s
    while time.monotonic()<end:
        data=action()
        if done(data):
            return data
        time.sleep(.35)
    raise TimeoutError(f"Condition not reached: {data}")


def read(client,path,**kwargs):
    end=time.monotonic()+20
    while True:
        try:
            response=client.get(path,**kwargs)
            if response.status_code not in (502,503,504) or time.monotonic()>=end:
                return require(response,200)
        except httpx.RequestError:
            if time.monotonic()>=end:
                raise
        time.sleep(.5)


def run(origin,username,password,source_file,*,normal=False,resume_job=None):
    with httpx.Client(base_url=origin,timeout=20,trust_env=False) as client:
        headers={"Origin":origin}
        identity=require(client.post("/api/v1/auth/login",headers=headers,json={"username":username,"password":password}),200)
        headers["X-CSRF-Token"]=identity["csrf_token"]
        cookie=client.cookies.get("evfleet_battery_session")
        def post(path,status,**kwargs):
            custom=kwargs.pop("headers",{})
            return require(client.post("/api/v1"+path,headers={**headers,**custom},**kwargs),status)
        def get(path,**kwargs):
            return read(client,"/api/v1"+path,**kwargs)
        sources=get("/sources")
        code="pybamm_normal_v1" if normal else "demo_fixture_v1"
        source=next(s for s in sources if s["source_code"]==code)
        if resume_job:
            job=get("/jobs/"+resume_job)
            queued={"dataset_version_id":job["dataset_version_id"],"status_url":"/api/v1/jobs/"+resume_job}
            chosen=get("/datasets/"+queued["dataset_version_id"])
            if (job["job_type"]!="IMPORT" or chosen["source_id"]!=source["source_id"] or
                    chosen["checksum_sha256"]!=sha256(source_file.read_bytes()).hexdigest()):
                raise ValueError("The import job does not match the demo source and file content")
        else:
            with source_file.open("rb") as file:
                queued=post("/datasets/import",202,data={"source_id":source["source_id"],"dataset_name":source_file.stem,
                            "version_tag":uuid4().hex[:10]},files={"file":(source_file.name,file,"text/csv")},
                            headers={"Idempotency-Key":uuid4().hex})
        dataset=queued["dataset_version_id"]
        wait_until(lambda:read(client,queued["status_url"]),
                   lambda j:j["status"] in {"SUCCEEDED","FAILED","CANCELLED"})
        report=get("/datasets/"+dataset+"/quality-report")
        assert report["passed"],report
        post("/datasets/"+dataset+"/publish",200)
        catalog=get("/catalog")
        series=next(iter(report["details"]["series"]))
        pair={"vehicle_id":catalog["vehicles"][0]["vehicle_id"],"battery_id":catalog["batteries"][0]["battery_id"],"series_id":series}
        versions={}
        if normal:
            versions={"model_version_id":next(m["model_version_id"] for m in get("/model-versions") if m["model_name"]=="ifd-cell"),
                      "policy_version_id":next(p["policy_version_id"] for p in get("/policy-versions") if p["status"]=="PUBLISHED")}
        created=post("/replay-runs",202,json={"dataset_version_id":dataset,"mappings":[pair],"speed":1000,
                     "use_default":not normal,"max_rows":50 if normal else None,**versions})
        run_id=created["run_id"]
        run=wait_until(lambda:get("/replay-runs/"+run_id),
                       lambda r:r["status"] in {"STOPPED","COMPLETED","FAILED"} and r["counters"]["backlog"]==0)
        assert run["status"]=="COMPLETED" and run["counters"]["broker_ack"]==run["config_snapshot"]["expected"]
        opts={"run_id":run_id,"include_replay":True}
        predictions=get("/predictions",params=opts)["items"]
        proof=get("/predictions/"+predictions[0]["prediction_id"]+"/evidence")
        ids=get("/alerts",params=opts)
        deliveries=[]
        for alert in ids:
            path="/alerts/"+alert["alert_id"]+"/deliveries"
            deliveries.extend(wait_until(lambda:get(path),lambda d:d and all(x["status"]=="ACKNOWLEDGED" for x in d)))
        if not normal:
            assert len(ids)==1 and deliveries[0]["receipt_reference"]
        post("/auth/logout",204)
        assert client.get("/api/v1/auth/me",headers={"Cookie":"evfleet_battery_session="+cookie}).status_code==401
    return {"status":"PASS","purpose":"NORMAL_SOURCE" if normal else "ALERT_MOCK_DEMO","run_id":run_id,
            "dataset_version_id":dataset,"source_sha256":sha256(source_file.read_bytes()).hexdigest(),
            "counts":run["counters"],"quality":{"rows":report["total_rows"],"invalid":report["invalid_rows"],
            "series":len(report["details"]["series"])},"witness":{"source_sample_id":proof["source_sample_id"],
            "raw_locator":proof["raw_locator"],"model_version_id":run["model_version_id"],"policy_version_id":run["policy_version_id"]},
            "alerts":ids,"deliveries":[{k:d[k] for k in ("delivery_id","receipt_reference","status","attempt_count")} for d in deliveries]}


def main():
    p=ArgumentParser()
    p.add_argument("--origin",default="http://localhost:58400")
    p.add_argument("--username",default="dacn-admin")
    p.add_argument("--file",type=Path,default=Path("BACKEND/battery/tests/fixtures/demo_cell.csv"))
    p.add_argument("--normal",action="store_true")
    p.add_argument("--resume-job")
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    password=os.environ["EV_ADMIN_PASSWORD"]
    result=run(args.origin,args.username,password,args.file,normal=args.normal,resume_job=args.resume_job)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
    print(json.dumps({k:result[k] for k in ("status","run_id","counts","deliveries")},ensure_ascii=False))


if __name__=="__main__":
    main()

