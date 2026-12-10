-- Du lieu GIA de kiem thu schema; KHONG phai model da train hay ket qua thuc nghiem.
-- Chay 1 lan tren database demo sau 00+01 (va 02 neu su dung TimescaleDB).
BEGIN;
DO $$
DECLARE
    u uuid; p uuid; s uuid; d uuid; m uuid; po uuid; j uuid; r uuid;
    pr_normal uuid; pr_bad uuid; a uuid; out_id uuid;
BEGIN
    INSERT INTO ev_shared.app_user(username,display_name,role_code)
        VALUES('demo_admin','Quan tri vien demo','ADMIN') RETURNING user_id INTO u;
    INSERT INTO ev_battery.battery_profile(profile_code,measurement_level,chemistry,schema_version,description)
        VALUES('DEMO-CELL-V1','CELL','DEMO_ONLY','1','Du lieu gia, khong la profile an toan') RETURNING profile_id INTO p;
    INSERT INTO ev_shared.vehicle VALUES('DEMO-EV-01','Xe demo 01','ACTIVE',now());
    INSERT INTO ev_shared.battery(battery_id,display_name,profile_id) VALUES('DEMO-BAT-01','Pin demo 01',p);
    INSERT INTO ev_battery.data_source(source_code,source_name,source_type,profile_id,created_by)
        VALUES('DEMO-SOURCE','Nguon gia de test','SIMULATED',p,u) RETURNING source_id INTO s;
    INSERT INTO ev_battery.dataset_version(source_id,profile_id,dataset_name,version_tag,storage_uri,checksum_sha256,
        schema_version,source_config_snapshot,manifest,created_by)
        VALUES(s,p,'DEMO_ONLY','v1','demo://not-a-real-dataset.csv',repeat('a',64),'1','{}','{"synthetic_fixture":true}',u)
        RETURNING dataset_version_id INTO d;
    INSERT INTO ev_battery.quality_report(dataset_version_id,validator_version,rules_snapshot,total_rows,valid_rows,invalid_rows,passed)
        VALUES(d,'fixture-only','{}',2,2,0,true);
    UPDATE ev_battery.dataset_version SET status='PUBLISHED',published_at=now() WHERE dataset_version_id=d;
    INSERT INTO ev_battery.model_version(profile_id,model_name,version_tag,artifact_uri,artifact_sha256,feature_schema,
        label_mapping,training_manifest,library_versions,status,created_by)
        VALUES(p,'IFD_FIXTURE_NOT_TRAINED','v1','demo://not-a-real-model',repeat('b',64),
        '["voltage_v","temperature_c"]','{"NORMAL":0,"ANOMALOUS":1}',
        '{"fixture_only":true,"warning":"No model trained"}','{}','VALIDATED',u) RETURNING model_version_id INTO m;
    INSERT INTO ev_battery.policy_version(profile_id,policy_name,version_tag,config,status,created_by)
        VALUES(p,'DEMO_POLICY','v1','{"fixture_only":true}','PUBLISHED',u) RETURNING policy_version_id INTO po;
    PERFORM ev_battery.set_runtime_binding(p,m,po,0,u);
    INSERT INTO ev_battery.background_job(job_type,requested_by,dataset_version_id)
        VALUES('REPLAY',u,d) RETURNING job_id INTO j;
    INSERT INTO ev_battery.replay_run(job_id,dataset_version_id,source_id,profile_id,model_version_id,policy_version_id,config_snapshot,requested_by)
        VALUES(j,d,s,p,m,po,'{"fixture_only":true}',u) RETURNING run_id INTO r;
    INSERT INTO ev_battery.event_registry(run_id,event_id,source_id,profile_id,vehicle_id,battery_id,event_time,
        ingested_at,payload_sha256,raw_payload)
        VALUES
        (r,'event-001',s,p,'DEMO-EV-01','DEMO-BAT-01',now(),now(),repeat('c',64),'{"fixture":1}'),
        (r,'event-002',s,p,'DEMO-EV-01','DEMO-BAT-01',now()+interval '1 second',now(),repeat('d',64),'{"fixture":2}');
    INSERT INTO ev_battery.telemetry(event_time,run_id,event_id,profile_id,vehicle_id,battery_id,voltage_v,temperature_c,normalization_version)
        SELECT event_time,run_id,event_id,profile_id,vehicle_id,battery_id,3.3,
            CASE WHEN event_id='event-001' THEN 30 ELSE 60 END,'fixture-v1'
        FROM ev_battery.event_registry WHERE run_id=r;
    INSERT INTO ev_battery.prediction(run_id,event_id,profile_id,vehicle_id,battery_id,model_version_id,input_snapshot,processing_status,predicted_label,model_votes)
        VALUES(r,'event-001',p,'DEMO-EV-01','DEMO-BAT-01',m,'{"voltage_v":3.3,"temperature_c":30}','SUCCESS','NORMAL','{"fixture":true}')
        RETURNING prediction_id INTO pr_normal;
    INSERT INTO ev_battery.prediction(run_id,event_id,profile_id,vehicle_id,battery_id,model_version_id,input_snapshot,processing_status,predicted_label,model_votes)
        VALUES(r,'event-002',p,'DEMO-EV-01','DEMO-BAT-01',m,'{"voltage_v":3.3,"temperature_c":60}','SUCCESS','ANOMALOUS','{"fixture":true}')
        RETURNING prediction_id INTO pr_bad;
    INSERT INTO ev_battery.alert(run_id,profile_id,vehicle_id,battery_id,policy_version_id,alert_code,severity)
        VALUES(r,p,'DEMO-EV-01','DEMO-BAT-01',po,'DEMO_ANOMALY','WARNING') RETURNING alert_id INTO a;
    INSERT INTO ev_battery.alert_evidence VALUES(a,pr_bad,r,p,'DEMO-EV-01','DEMO-BAT-01',now());
    out_id:=gen_random_uuid();
    INSERT INTO ev_battery.delivery_outbox(delivery_id,alert_id,payload)
        VALUES(out_id,a,jsonb_build_object('delivery_id',out_id::text,'alert_id',a::text,'source_type','REPLAY','fixture_only',true));
    UPDATE ev_battery.event_registry SET processing_status='PROCESSED',processed_at=now() WHERE run_id=r;
END;
$$;
COMMIT;
