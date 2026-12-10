from datetime import timedelta
from decimal import Decimal
import math
import os
from pathlib import Path
import platform
from time import monotonic,sleep
from uuid import uuid4

import numpy as np
import psutil

from .admin_cli import actor_id
from .config import INPUT, asset, cfg, file_sha, utc, utcnow, write_json
from .data.normalize import batch_rows
from .db import connect, db, one, rows
from .resources import counters, enqueue_import, enqueue_replay, publish, upload
from .workers.broker import Sender, ack_batch, ensure_topic
from .workers.jobs import claim, finish, import_job, message_for


def get_dataset(username, original):
    raw_sha = file_sha(original)
    with db() as conn:
        item = one(conn, """SELECT dataset_version_id FROM dataset_version WHERE checksum_sha256=%s AND status='PUBLISHED'
                            AND source_config_snapshot->>'source_code'='pybamm_normal_v1' ORDER BY created_at LIMIT 1""",
                   (raw_sha,))
        if item:
            return item["dataset_version_id"]
        source = one(conn, "SELECT source_id FROM data_source WHERE source_code='pybamm_normal_v1'")["source_id"]
        with original.open("rb") as file:
            sha, ref = upload(file, ".csv")
        created = enqueue_import(conn,source_id=source,dataset_name="Benchmark PyBaMM normal",
                                 version_tag=uuid4().hex[:12],filename=original.name,sha=sha,raw_ref=ref,sheet=None,
                                 actor=actor_id(conn,username))
    with connect(autocommit=True) as conn:
        deadline = monotonic()+180
        while monotonic()<deadline:
            state = one(conn,"SELECT status FROM dataset_version WHERE dataset_version_id=%s",
                        (created["dataset_version_id"],))["status"]
            if state == "READY":
                return publish(conn,created["dataset_version_id"],actor_id(conn,username))["dataset_version_id"]
            if state == "REJECTED":
                raise ValueError("The benchmark source failed validation")
            job = claim(conn,"IMPORT")
            if job:
                try:
                    import_job(conn,job)
                finally:
                    conn.execute("SELECT pg_advisory_unlock(hashtextextended(%s,147))",(str(job["job_id"]),))
            else:
                sleep(.25)
    raise TimeoutError("Benchmark import did not reach READY")


def numeric_tree(data):
    if isinstance(data, Decimal):
        return float(data)
    if isinstance(data, dict):
        return {k:numeric_tree(v) for k,v in data.items()}
    if isinstance(data, list):
        return [numeric_tree(v) for v in data]
    return data


def percentiles(data):
    return {"samples":len(data),**{f"p{p}":float(np.percentile(data,p)) if data else None for p in (50,95,99)}}


def clock_sample(conn):
    before=utcnow()
    server=one(conn,"SELECT clock_timestamp() AS stamp")["stamp"]
    after=utcnow()
    return {"db_minus_client_ms":(server-(before+(after-before)/2)).total_seconds()*1000,
            "roundtrip_ms":(after-before).total_seconds()*1000}


def preflight(output):
    partitions = ensure_topic()
    deadline = monotonic()+15
    while monotonic()<deadline:
        with db() as conn:
            active = rows(conn,"""SELECT worker,detail FROM worker_health WHERE worker LIKE 'consumer%%'
                               AND updated_at>clock_timestamp()-interval '12 seconds' ORDER BY worker""")
        assigned = [w for w in active if w["detail"].get("partitions",0)>0]
        if assigned:
            return assigned,len(partitions)
        sleep(.5)
    write_json(output,{"status":"BLOCKED","reason":"No active Kafka worker with assigned partitions","at":utcnow()})
    raise ValueError("Start the Kafka consumer before benchmarking")


def benchmark(vehicles,hz,duration,output,*,username="dacn-admin",original=None,drain_s=75,invalid_every=0):
    if not (1<=vehicles<=100 and 0<hz<=20 and duration>0 and drain_s>=0 and invalid_every>=0):
        raise ValueError("Invalid load parameters")
    output.parent.mkdir(parents=True,exist_ok=True)
    active,partitions=preflight(output)
    original=original or INPUT/"task_1_2_normal.csv"
    dataset_id=get_dataset(username,original)
    per_vehicle=round(duration*hz)
    if not per_vehicle:
        raise ValueError("Duration and rate plan zero samples")
    plan={"vehicles":vehicles,"hz":hz,"duration_s":duration,"planned":vehicles*per_vehicle,
          "invalid_every_n":invalid_every,"sampler":"latest recorded source sample at or before k/hz",
          "partition_key":"vehicle_id and battery_id","topic":cfg.topic,"consumer_group":cfg.group,
          "topic_partitions":partitions,"consumers":active,"warmup_events_excluded":0,
          "environment":{"os":platform.platform(),"python":platform.python_version(),"logical_cpus":os.cpu_count(),
                         "processor":platform.processor(),"ram_bytes":psutil.virtual_memory().total}}
    with db() as conn:
        dataset=one(conn,"SELECT storage_uri,profile_id FROM dataset_version WHERE dataset_version_id=%s",(dataset_id,))
        profile=dataset["profile_id"]
        model=one(conn,"""SELECT model_version_id,model_name,version_tag FROM model_version
             WHERE profile_id=%s AND status='VALIDATED' AND model_name='ifd-cell'
             ORDER BY created_at DESC LIMIT 1""",(profile,))
        if not model:
            write_json(output,{"status":"BLOCKED","reason":"No trained and validated IFD model available","at":utcnow()})
            raise ValueError("Register a trained IFD model before the benchmark")
        policy=one(conn,"SELECT policy_version_id FROM runtime_binding WHERE profile_id=%s",(profile,))["policy_version_id"]
    storage=asset(dataset["storage_uri"])
    series={}
    for row in batch_rows(storage/"samples.parquet"):
        series.setdefault(row["series_id"],[]).append(row)
    ids=sorted(series)
    samples={}
    series_assign=[ids[i%len(ids)] for i in range(vehicles)]
    for key in set(series_assign):
        source=sorted(series[key],key=lambda r:(r["source_time_s"],r["ordinal"]))
        times=np.array([r["source_time_s"] for r in source])
        stops=np.arange(per_vehicle)/hz
        if float(stops[-1])>times[-1]:
            raise ValueError("Source series is shorter than the requested benchmark time")
        samples[key]=[source[int(i)] for i in np.searchsorted(times,stops,side="right").clip(1)-1]
    mappings=[{"series_id":series_assign[i],"vehicle_id":f"DEMO-EV-{i+1:03}","battery_id":f"DEMO-BAT-{i+1:03}"}
              for i in range(vehicles)]
    with db() as conn:
        version=one(conn,"SELECT version() AS v,current_setting('max_connections') AS connections")
        clock_before=clock_sample(conn)
        plan["database"]=version
        queued=enqueue_replay(conn,{"dataset_version_id":dataset_id,"mappings":mappings,"speed":1.0,"use_default":False,
                                    "model_version_id":model["model_version_id"],"policy_version_id":policy},
                              actor_id(conn,username),benchmark=plan)
        id=queued["run_id"]
        run=one(conn,"UPDATE replay_run SET status='RUNNING',started_at=clock_timestamp() WHERE run_id=%s RETURNING *",(id,))
        conn.execute("""UPDATE background_job SET status='RUNNING',started_at=clock_timestamp(),attempt_count=1
                        WHERE job_id=%s""",(run["job_id"],))
    write_json(output,{"status":"RUNNING","run_id":id,"config":plan,"started_at":utcnow()})
    failure=None
    sender=Sender()
    anchor=utc(run["config_snapshot"]["anchor"])
    started=utcnow()
    start=monotonic()
    sent=0
    schedule_lateness=[]
    with connect(autocommit=True) as conn:
        try:
            for k in range(per_vehicle):
                if one(conn,"SELECT status FROM replay_run WHERE run_id=%s",(id,))["status"] == "STOP_REQUESTED":
                    failure="STOP_REQUESTED"
                    break
                for i,pair in enumerate(mappings):
                    scheduled=k/hz+i/(vehicles*hz)
                    lag=start+scheduled-monotonic()
                    if lag>0:
                        sleep(lag)
                    schedule_lateness.append(max(0,(monotonic()-start-scheduled)*1000))
                    row={**samples[pair["series_id"]][k],**pair}
                    event=message_for(run,row,repeat=k,simulated_time=anchor+timedelta(seconds=scheduled))
                    if invalid_every and (sent+1)%invalid_every==0:
                        event["temperature_c"]=None
                    sender.send(sent,event)
                    sent+=1
                if k%max(1,math.ceil(hz))==0:
                    ack_batch(conn,id,sender.drained())
                    if sender.errors:
                        raise TimeoutError("A scheduled message was not confirmed by Kafka")
            ack_batch(conn,id,sender.drained())
            if sender.errors:
                raise TimeoutError("A scheduled message was not confirmed by Kafka")
        except (Exception,KeyboardInterrupt) as exc:
            failure=type(exc).__name__
        stopped=utcnow()
        with conn.transaction():
            final="STOPPED" if failure=="STOP_REQUESTED" else "FAILED" if failure else "COMPLETED"
            conn.execute("UPDATE replay_run SET status=%s,ended_at=clock_timestamp() WHERE run_id=%s",(final,id))
            finish(conn,run,"SUCCEEDED" if not failure else "CANCELLED" if final=="STOPPED" else "FAILED",code=failure)
        deadline=monotonic()+drain_s
        current=counters(conn,id)
        while current["backlog"] and monotonic()<deadline:
            sleep(.5)
            current=counters(conn,id)
        timings=rows(conn,"""SELECT extract(epoch FROM (commit_seen_at-coalesce(t.sent_at,b.sent_at)))*1000 AS commit_ms,
                           p.inference_ms FROM broker_ack b JOIN event_timing t USING(run_id,event_id)
                           LEFT JOIN prediction p USING(run_id,event_id) WHERE b.run_id=%s""",(id,))
        receipt=rows(conn,"""SELECT d.status,d.attempt_count,
                      extract(epoch FROM (acknowledged_at-t.commit_seen_at))*1000 AS receipt_ms
                      FROM delivery_outbox d JOIN alert a USING(alert_id) LEFT JOIN prediction p
                      ON p.prediction_id=(d.payload->>'prediction_id')::uuid
                      LEFT JOIN event_timing t ON t.run_id=p.run_id AND t.event_id=p.event_id
                      WHERE a.run_id=%s""",(id,))
        clock_after=clock_sample(conn)
    end_to_end=percentiles([float(r["commit_ms"]) for r in timings])
    inference=percentiles([float(r["inference_ms"]) for r in timings if r["inference_ms"] is not None])
    coverage=(current["reconciled"]/plan["planned"])
    complete=(coverage==1 and current["broker_ack"]==plan["planned"] and not failure)
    expected_success = plan["planned"] - (plan["planned"] // invalid_every if invalid_every else 0)
    nfr1=complete and end_to_end["samples"]==plan["planned"] and 0<=end_to_end["p95"]<=2000
    nfr2=(inference["samples"]>0 and inference["samples"]==expected_success and current["failed"]==0
          and 0<=inference["p95"]<=500)
    result={"status":"PASS" if nfr1 and nfr2 else "FAIL","run_id":id,"config":plan,"model":model,"policy_version_id":policy,
            "dataset_version_id":dataset_id,"input_sha256":file_sha(original),"started_at":started,
            "producer_finished_at":stopped,"measured_at":utcnow(),"producer_failure":failure,
            "counters":current,"emitted":sent,"completion_fraction":coverage,
            "ingest_rate_per_s":current["broker_ack"]/max(.001,(stopped-started).total_seconds()),
            "error_rate": (current["quarantined"]+current["failed"]+current["backlog"])/max(current["broker_ack"],1),
            "schedule_delay_ms":percentiles(schedule_lateness),"end_to_end_ms":end_to_end,"inference_ms":inference,
            "clock":{"before":clock_before,"after":clock_after,"t0_t3":"Windows host clock or same Docker host clock; check negative samples",
                     "negative_samples":sum(r["commit_ms"]<0 for r in timings)},
            "delivery":{"statuses":{s:sum(r["status"]==s for r in receipt)
                                    for s in ("PENDING","SENDING","RETRY","ACKNOWLEDGED","REJECTED","DEAD_LETTER")},
                        "extra_attempts":sum(max(0,r["attempt_count"]-1) for r in receipt),
                        "receipt_minus_commit_ms":percentiles([float(r["receipt_ms"]) for r in receipt if r["receipt_ms"] is not None])},
            "nfr_p01":"PASS" if nfr1 else "FAIL","nfr_p02":"PASS" if nfr2 else "FAIL",
            "reconciliation":"PASS" if complete else "FAIL"}
    result=numeric_tree(result)
    write_json(output,result)
    return result

