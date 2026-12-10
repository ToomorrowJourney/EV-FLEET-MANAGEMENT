import json
import os
from pathlib import Path
from uuid import uuid4

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from .config import WAREHOUSE_SQL, asset, canonical, digest, file_sha, write_json
from .db import connect, one
from .resources import counters

# Stable order also makes repeated extraction of an unchanged run produce identical object hashes.
EXTRACTS = {
    "dim_run": "SELECT * FROM replay_run WHERE run_id=%s ORDER BY run_id",
    "dim_model": "SELECT m.* FROM model_version m JOIN replay_run r USING(model_version_id) WHERE r.run_id=%s",
    "dim_policy": "SELECT p.* FROM policy_version p JOIN replay_run r USING(policy_version_id) WHERE r.run_id=%s",
    "dim_vehicle": """SELECT DISTINCT v.* FROM vehicle v JOIN replay_run r ON EXISTS (
                       SELECT 1 FROM jsonb_array_elements(r.config_snapshot->'mappings') j
                       WHERE j->>'vehicle_id'=v.vehicle_id) WHERE r.run_id=%s ORDER BY v.vehicle_id""",
    "dim_battery_profile": "SELECT p.* FROM battery_profile p JOIN replay_run r USING(profile_id) WHERE r.run_id=%s",
    "dim_source_version": """SELECT d.*,d.source_config_snapshot->>'source_type' AS source_type,
                    d.source_config_snapshot->>'license' AS license FROM dataset_version d JOIN replay_run r
                    USING(dataset_version_id) WHERE r.run_id=%s""",
    "fact_event": "SELECT * FROM event_registry WHERE run_id=%s ORDER BY event_id",
    "fact_telemetry": """SELECT t.*,r.dataset_version_id,r.source_id,e.raw_payload->>'source_type' AS source_type,
                     e.raw_payload->>'is_replay'='true' AS is_replay FROM telemetry t
                     JOIN replay_run r USING(run_id) JOIN event_registry e USING(run_id,event_id)
                     WHERE t.run_id=%s ORDER BY t.event_time,t.event_id""",
    "fact_assessment": """SELECT p.*,e.event_time,r.policy_version_id,r.dataset_version_id,
                        e.raw_payload->>'source_type' AS source_type,e.raw_payload->>'is_replay'='true' AS is_replay
                        FROM prediction p JOIN event_registry e USING(run_id,event_id)
                        JOIN replay_run r USING(run_id) WHERE p.run_id=%s ORDER BY p.prediction_id""",
    "fact_alert": "SELECT * FROM alert WHERE run_id=%s ORDER BY alert_id",
    "bridge_alert_evidence": "SELECT * FROM alert_evidence WHERE run_id=%s ORDER BY alert_id,prediction_id",
    "fact_delivery": """SELECT d.*,(d.payload->>'is_replay')::boolean AS is_replay,d.payload->>'source_type' AS source_type
                      FROM delivery_outbox d JOIN alert a USING(alert_id) WHERE a.run_id=%s ORDER BY d.delivery_id""",
    "fact_delivery_attempt": """SELECT t.* FROM delivery_attempt t JOIN delivery_outbox d USING(delivery_id)
                      JOIN alert a USING(alert_id) WHERE a.run_id=%s ORDER BY t.delivery_id,t.attempt_no""",
    "fact_data_quality": """SELECT q.* FROM quality_report q JOIN replay_run r USING(dataset_version_id)
                            WHERE r.run_id=%s ORDER BY q.report_id""",
    "fact_quarantine": """SELECT * FROM quarantine_record WHERE COALESCE(run_id,(details->>'run_id')::uuid)=%s
                           ORDER BY quarantine_id""",
}
INTEGER_OIDS = {20,21,23}
FLOAT_OIDS = {700,701,1700}
JSON_OIDS = {114,3802}


def arrow_type(oid):
    if oid == 16:
        return pa.bool_()
    if oid in INTEGER_OIDS:
        return pa.int64()
    if oid in FLOAT_OIDS:
        return pa.float64()
    if oid in (1114,1184):
        return pa.timestamp("us",tz="UTC")
    if oid == 1082:
        return pa.date32()
    return pa.string()


def arrow_value(oid,value):
    if value is None:
        return None
    if oid in JSON_OIDS:
        return canonical(value)
    if oid in FLOAT_OIDS:
        return float(value)
    if oid == 2950:
        return str(value)
    return value


def dump_table(conn,name,statement,run_id,folder):
    with conn.cursor(name="export_"+name) as current:
        current.execute(statement,(run_id,))
        records=current.fetchmany(4096)
        fields=[(column.name,column.type_code) for column in current.description]
        schema=pa.schema([(key,arrow_type(oid)) for key,oid in fields])
        file=folder/(name+".parquet")
        count=0
        with pq.ParquetWriter(file,schema) as writer:
            while records:
                table=pa.Table.from_pylist([{key:arrow_value(oid,row[key]) for key,oid in fields} for row in records],schema)
                writer.write_table(table)
                count+=len(records)
                records=current.fetchmany(4096)
        return {"path":file.name,"rows":count,"sha256":file_sha(file)}


def read_snapshot(directory):
    directory = Path(directory)
    manifest=json.loads((directory/"manifest.json").read_text(encoding="utf-8"))
    if manifest.get("schema_version")!="1" or set(manifest["tables"])!=EXTRACTS.keys():
        raise ValueError("Unsupported or incomplete snapshot")
    for name,entry in manifest["tables"].items():
        if entry["path"] != name+".parquet":
            raise ValueError("Snapshot has an unexpected asset name")
        file = directory / entry["path"]
        if file_sha(file)!=entry["sha256"] or pq.ParquetFile(file).metadata.num_rows!=entry["rows"]:
            raise ValueError(f"Snapshot object hash or row count mismatch: {name}")
    identity=digest([manifest["run_id"],manifest["phase"],manifest["tables"]])
    if manifest["snapshot_id"]!=identity or directory.name!=identity:
        raise ValueError("Snapshot identity mismatch")
    return manifest


def export(run_id,*, destination=None):
    root=(Path(destination) if destination else asset("warehouse/snapshots"))/str(run_id)
    root.mkdir(parents=True,exist_ok=True)
    staging=root/(".staging-"+uuid4().hex)
    staging.mkdir()
    with connect() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        run=one(conn,"SELECT * FROM replay_run WHERE run_id=%s",(run_id,))
        if not run:
            raise ValueError("Run not found")
        started=one(conn,"SELECT transaction_timestamp() AS stamp")["stamp"]
        state=counters(conn,run_id)
        pending=one(conn,"""SELECT count(*) AS n FROM delivery_outbox d JOIN alert a USING(alert_id)
                             WHERE a.run_id=%s AND d.status IN ('PENDING','SENDING','RETRY')""",(run_id,))["n"]
        phase="PARTIAL" if run["status"] not in {"COMPLETED","FAILED","STOPPED"} or state["backlog"] or pending else "FINAL"
        tables={name:dump_table(conn,name,statement,run_id,staging) for name,statement in EXTRACTS.items()}
    snapshot_id=digest([str(run_id),phase,tables])
    manifest={"schema_version":"1","snapshot_id":snapshot_id,"run_id":str(run_id),"phase":phase,
              "run_status":run["status"],"as_of":started,"tables":tables,"replay_counts":state,"pending_delivery":pending}
    write_json(staging/"manifest.json",manifest)
    target=root/snapshot_id
    try:
        os.rename(staging,target)
    except OSError:
        if not target.is_dir():
            raise
        read_snapshot(target)
    finally:
        # This directory was just created by this call and contains only its own export assets.
        if staging.is_dir():
            for item in staging.iterdir():
                item.unlink()
            staging.rmdir()
    return target


def open_catalog(directory,db_path=":memory:"):
    directory=Path(directory).resolve()
    manifest=read_snapshot(directory)
    cx=duckdb.connect(str(db_path))
    try:
        cx.execute("SET TimeZone='UTC'")
        cx.execute("CREATE SCHEMA IF NOT EXISTS silver")
        for name,entry in manifest["tables"].items():
            safe=str(directory/entry["path"]).replace("'","''")
            cx.execute(f"CREATE OR REPLACE VIEW silver.{name} AS SELECT * FROM read_parquet('{safe}')")
        cx.execute((WAREHOUSE_SQL/"marts.sql").read_text(encoding="utf-8"))
        return cx,manifest
    except Exception:
        cx.close()
        raise


def reconcile(directory):
    cx,manifest=open_catalog(directory)
    with cx:
        counts={name:{"postgres_snapshot":entry["rows"],"parquet":pq.ParquetFile(Path(directory)/entry["path"]).metadata.num_rows,
                      "duckdb":cx.execute(f"SELECT count(*) FROM silver.{name}").fetchone()[0]}
                for name,entry in manifest["tables"].items()}
        summary=cx.execute("""SELECT
             (SELECT COALESCE(sum(samples),0) FROM mart.vehicle_hourly) AS telemetry_gold,
             (SELECT count(*) FROM warehouse.fact_telemetry) AS telemetry_silver,
             (SELECT count(*) FROM warehouse.fact_alert) AS alert_episodes,
             (SELECT count(*) FROM warehouse.bridge_alert_evidence) AS evidence_links,
             (SELECT COALESCE(sum(deliveries),0) FROM mart.delivery_daily) AS delivery_gold,
             (SELECT count(*) FROM warehouse.fact_delivery) AS delivery_silver,
             (SELECT COALESCE(sum(attempts),0) FROM mart.delivery_daily) AS attempt_gold,
             (SELECT count(*) FROM warehouse.fact_delivery_attempt) AS attempt_silver,
             (SELECT COALESCE(sum(acked),0) FROM mart.delivery_daily) AS ack_gold,
             (SELECT count(*) FROM warehouse.fact_delivery WHERE status='ACKNOWLEDGED') AS ack_silver""")
        values=dict(zip((c[0] for c in summary.description),summary.fetchone()))
        checks=[values[f"{grain}_gold"]==values[f"{grain}_silver"] for grain in ("telemetry","delivery","attempt","ack")]
        status="PASS" if all(len(set(n.values()))==1 for n in counts.values()) and all(checks) else "FAIL"
        return {"status":status,"snapshot_id":manifest["snapshot_id"],"phase":manifest["phase"],"counts":counts,"gold":values}

