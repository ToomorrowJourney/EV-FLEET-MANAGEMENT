-- Run AFTER 00,01,03. All test mutations are rolled back.
BEGIN;
CREATE TEMP TABLE schema_test_results(name text,passed boolean,sqlstate text,detail text);
CREATE FUNCTION pg_temp.run_schema_test(p_name text,p_sql text,p_expected_state text,p_expected_value text)
RETURNS void LANGUAGE plpgsql AS $body$
DECLARE actual text; state text; detail text; ok boolean;
BEGIN
  BEGIN
    IF p_expected_value IS NULL THEN EXECUTE p_sql;
    ELSE
      EXECUTE p_sql INTO actual;
      IF actual IS DISTINCT FROM p_expected_value THEN
        RAISE EXCEPTION 'Expected %, got %',p_expected_value,actual USING ERRCODE='P9002';
      END IF;
    END IF;
    IF p_expected_state IS NOT NULL THEN
      RAISE EXCEPTION 'Expected SQLSTATE %, query succeeded',p_expected_state USING ERRCODE='P9002';
    END IF;
    RAISE EXCEPTION 'PASS' USING ERRCODE='P9001';
  EXCEPTION WHEN OTHERS THEN
    GET STACKED DIAGNOSTICS state=RETURNED_SQLSTATE,detail=MESSAGE_TEXT;
    ok := (p_expected_state IS NULL AND state='P9001') OR (p_expected_state IS NOT NULL AND state=p_expected_state);
  END;
  INSERT INTO schema_test_results VALUES(p_name,ok,state,detail);
END;
$body$;
SELECT pg_temp.run_schema_test('21 base tables','SELECT count(*) FROM information_schema.tables WHERE table_schema IN (''ev_shared'',''ev_battery'') AND table_type=''BASE TABLE''',NULL,'21');
SELECT pg_temp.run_schema_test('demo has 2 telemetry rows','SELECT count(*) FROM ev_battery.telemetry',NULL,'2');
SELECT pg_temp.run_schema_test('2 traced predictions','SELECT count(*) FROM ev_battery.prediction p JOIN ev_battery.event_registry e USING(run_id,event_id)',NULL,'2');
SELECT pg_temp.run_schema_test('new event in same run','INSERT INTO ev_battery.event_registry
        SELECT run_id,''event-003'',source_id,profile_id,vehicle_id,battery_id,event_time,source_time_s,ingested_at,
        payload_sha256,raw_payload,processing_status,processed_at FROM ev_battery.event_registry WHERE event_id=''event-001'' ',NULL,NULL);
SELECT pg_temp.run_schema_test('duplicate logical event rejected','INSERT INTO ev_battery.event_registry
        SELECT run_id,''event-001'',source_id,profile_id,vehicle_id,battery_id,event_time,source_time_s,ingested_at,
        payload_sha256,raw_payload,processing_status,processed_at FROM ev_battery.event_registry WHERE event_id=''event-001'' ','23505',NULL);
SELECT pg_temp.run_schema_test('duplicate retry can be idempotent','INSERT INTO ev_battery.event_registry
        SELECT run_id,''event-001'',source_id,profile_id,vehicle_id,battery_id,event_time,source_time_s,ingested_at,
        payload_sha256,raw_payload,processing_status,processed_at FROM ev_battery.event_registry WHERE event_id=''event-001''  ON CONFLICT (run_id,event_id) DO NOTHING',NULL,NULL);
SELECT pg_temp.run_schema_test('event raw content immutable','UPDATE ev_battery.event_registry SET raw_payload=''{}'' WHERE event_id=''event-001''','23514',NULL);
SELECT pg_temp.run_schema_test('event status may change','UPDATE ev_battery.event_registry SET processing_status=''FAILED'' WHERE event_id=''event-001''',NULL,NULL);
SELECT pg_temp.run_schema_test('telemetry timestamp must match registry','INSERT INTO ev_battery.telemetry
        SELECT event_time+interval ''1 hour'',run_id,event_id,profile_id,vehicle_id,battery_id,voltage_v,temperature_c,current_a,soc_fraction,quality_flags,normalization_version,stored_at
        FROM ev_battery.telemetry LIMIT 1','23503',NULL);
SELECT pg_temp.run_schema_test('NaN voltage rejected','INSERT INTO ev_battery.telemetry SELECT event_time,run_id,''nan-event'',profile_id,vehicle_id,battery_id,''NaN''::float8,temperature_c,current_a,soc_fraction,quality_flags,normalization_version,stored_at FROM ev_battery.telemetry LIMIT 1','23514',NULL);
SELECT pg_temp.run_schema_test('infinite temperature rejected','INSERT INTO ev_battery.telemetry SELECT event_time,run_id,''inf-event'',profile_id,vehicle_id,battery_id,voltage_v,''Infinity''::float8,current_a,soc_fraction,quality_flags,normalization_version,stored_at FROM ev_battery.telemetry LIMIT 1','23514',NULL);
SELECT pg_temp.run_schema_test('raw unsafe-looking temperature still valid','
        INSERT INTO ev_battery.event_registry SELECT run_id,''hot-event'',source_id,profile_id,vehicle_id,battery_id,event_time,source_time_s,ingested_at,payload_sha256,raw_payload,processing_status,processed_at FROM ev_battery.event_registry WHERE event_id=''event-001'';
        INSERT INTO ev_battery.telemetry SELECT event_time,run_id,''hot-event'',profile_id,vehicle_id,battery_id,voltage_v,120,current_a,soc_fraction,quality_flags,normalization_version,stored_at FROM ev_battery.telemetry LIMIT 1',NULL,NULL);
SELECT pg_temp.run_schema_test('telemetry immutable','UPDATE ev_battery.telemetry SET voltage_v=4','23514',NULL);
SELECT pg_temp.run_schema_test('prediction immutable','UPDATE ev_battery.prediction SET predicted_label=''NORMAL''','23514',NULL);
SELECT pg_temp.run_schema_test('normal prediction cannot be alert evidence','INSERT INTO ev_battery.alert_evidence
        SELECT a.alert_id,p.prediction_id,p.run_id,p.profile_id,p.vehicle_id,p.battery_id,now()
        FROM ev_battery.alert a CROSS JOIN ev_battery.prediction p WHERE p.predicted_label=''NORMAL'' ','23514',NULL);
SELECT pg_temp.run_schema_test('one open alert per episode key','INSERT INTO ev_battery.alert(run_id,profile_id,vehicle_id,battery_id,policy_version_id,alert_code,severity)
        SELECT run_id,profile_id,vehicle_id,battery_id,policy_version_id,alert_code,severity FROM ev_battery.alert','23505',NULL);
SELECT pg_temp.run_schema_test('outbox requires actual acknowledgement','UPDATE ev_battery.delivery_outbox SET status=''ACKNOWLEDGED''','23514',NULL);
SELECT pg_temp.run_schema_test('outbox accepts acknowledgement with receipt','UPDATE ev_battery.delivery_outbox SET status=''ACKNOWLEDGED'',acknowledged_at=clock_timestamp(),receipt_reference=''TEST-RECEIPT''',NULL,NULL);
SELECT pg_temp.run_schema_test('outbox payload immutable','UPDATE ev_battery.delivery_outbox SET payload=payload||''{"changed":true}''','23514',NULL);
SELECT pg_temp.run_schema_test('attempt no must be positive','INSERT INTO ev_battery.delivery_attempt(delivery_id,attempt_no,finished_at,outcome) SELECT delivery_id,0,now(),''RETRYABLE_ERROR'' FROM ev_battery.delivery_outbox','23514',NULL);
SELECT pg_temp.run_schema_test('published dataset immutable','UPDATE ev_battery.dataset_version SET checksum_sha256=repeat(''e'',64)','23514',NULL);
SELECT pg_temp.run_schema_test('published policy immutable','UPDATE ev_battery.policy_version SET config=''{"different":true}''','23514',NULL);
SELECT pg_temp.run_schema_test('profile immutable','UPDATE ev_battery.battery_profile SET measurement_level=''PACK''','23514',NULL);
SELECT pg_temp.run_schema_test('model manifest immutable','UPDATE ev_battery.model_version SET feature_schema=''["other"]''','23514',NULL);
SELECT pg_temp.run_schema_test('CAS correct revision succeeds','SELECT (ev_battery.set_runtime_binding(profile_id,model_version_id,policy_version_id,revision,changed_by)).revision FROM ev_battery.runtime_binding',NULL,'2');
SELECT pg_temp.run_schema_test('CAS stale revision rejected','SELECT ev_battery.set_runtime_binding(profile_id,model_version_id,policy_version_id,999,changed_by) FROM ev_battery.runtime_binding','40001',NULL);
SELECT pg_temp.run_schema_test('RECHECK job must identify quarantine','INSERT INTO ev_battery.background_job(job_type,requested_by) SELECT ''RECHECK'',user_id FROM ev_shared.app_user','23514',NULL);
SELECT pg_temp.run_schema_test('quality totals consistent','INSERT INTO ev_battery.quality_report(dataset_version_id,validator_version,rules_snapshot,total_rows,valid_rows,invalid_rows,passed) SELECT dataset_version_id,''test'',''{}'',10,9,0,false FROM ev_battery.dataset_version','23514',NULL);
SELECT pg_temp.run_schema_test('failed inference cannot be NORMAL','INSERT INTO ev_battery.prediction(run_id,event_id,profile_id,vehicle_id,battery_id,model_version_id,attempt_no,input_snapshot,processing_status,predicted_label,reason_code) SELECT run_id,event_id,profile_id,vehicle_id,battery_id,model_version_id,2,input_snapshot,''FAILED'',''NORMAL'',''TEST_ERROR'' FROM ev_battery.prediction LIMIT 1','23514',NULL);
SELECT pg_temp.run_schema_test('failed inference has no class','INSERT INTO ev_battery.prediction(run_id,event_id,profile_id,vehicle_id,battery_id,model_version_id,attempt_no,input_snapshot,processing_status,reason_code) SELECT run_id,event_id,profile_id,vehicle_id,battery_id,model_version_id,2,''{}'',''FAILED'',''TEST_ERROR'' FROM ev_battery.prediction LIMIT 1',NULL,NULL);
SELECT pg_temp.run_schema_test('audit USER actor required','INSERT INTO ev_battery.audit_log(actor_kind,action,resource_type,resource_id) VALUES(''USER'',''TEST'',''test'',''test'')','23514',NULL);
SELECT pg_temp.run_schema_test('system audit accepted','INSERT INTO ev_battery.audit_log(actor_kind,action,resource_type,resource_id) VALUES(''SYSTEM'',''TEST'',''test'',''test'')',NULL,NULL);
SELECT pg_temp.run_schema_test('audit append only','DELETE FROM ev_battery.audit_log','23514',NULL);
SELECT pg_temp.run_schema_test('wrong vehicle on prediction rejected','INSERT INTO ev_shared.vehicle(vehicle_id,display_name) VALUES(''WRONG-VEHICLE'',''Wrong'');
        INSERT INTO ev_battery.prediction(run_id,event_id,profile_id,vehicle_id,battery_id,model_version_id,attempt_no,input_snapshot,processing_status,predicted_label)
        SELECT run_id,event_id,profile_id,''WRONG-VEHICLE'',battery_id,model_version_id,2,input_snapshot,processing_status,predicted_label FROM ev_battery.prediction LIMIT 1','23503',NULL);
SELECT pg_temp.run_schema_test('alert evidence cannot cross vehicles','INSERT INTO ev_shared.vehicle(vehicle_id,display_name) VALUES(''WRONG-VEHICLE'',''Wrong'');
        WITH a AS (INSERT INTO ev_battery.alert(run_id,profile_id,vehicle_id,battery_id,policy_version_id,alert_code,severity)
            SELECT run_id,profile_id,''WRONG-VEHICLE'',battery_id,policy_version_id,alert_code,severity FROM ev_battery.alert RETURNING *)
        INSERT INTO ev_battery.alert_evidence SELECT a.alert_id,p.prediction_id,p.run_id,p.profile_id,p.vehicle_id,p.battery_id,now()
        FROM a CROSS JOIN ev_battery.prediction p WHERE p.predicted_label=''ANOMALOUS'' ','23503',NULL);
SELECT pg_temp.run_schema_test('cell model cannot bind different profile','WITH new_profile AS (
        INSERT INTO ev_battery.battery_profile(profile_code,measurement_level,chemistry,schema_version) VALUES(''DIFFERENT-PACK'',''PACK'',''DEMO_ONLY'',''1'') RETURNING profile_id)
        SELECT ev_battery.set_runtime_binding(p.profile_id,b.model_version_id,b.policy_version_id,0,b.changed_by)
        FROM new_profile p CROSS JOIN ev_battery.runtime_binding b','23514',NULL);
SELECT pg_temp.run_schema_test('dataset publication needs passing report','INSERT INTO ev_battery.dataset_version(source_id,profile_id,dataset_name,version_tag,storage_uri,checksum_sha256,schema_version,source_config_snapshot,status,created_by)
        SELECT source_id,profile_id,''no-report'',''v1'',storage_uri,checksum_sha256,schema_version,source_config_snapshot,''DRAFT'',created_by FROM ev_battery.dataset_version;
        UPDATE ev_battery.dataset_version SET status=''PUBLISHED'',published_at=now() WHERE dataset_name=''no-report'' ','23514',NULL);
SELECT pg_temp.run_schema_test('dataset cannot start PUBLISHED','INSERT INTO ev_battery.dataset_version(source_id,profile_id,dataset_name,version_tag,storage_uri,checksum_sha256,schema_version,source_config_snapshot,status,created_by,published_at) SELECT source_id,profile_id,''bypass'',''v1'',''demo://bypass'',checksum_sha256,schema_version,''{}'',''PUBLISHED'',created_by,now() FROM ev_battery.dataset_version','23514',NULL);
SELECT pg_temp.run_schema_test('malformed envelope can be quarantined without event','INSERT INTO ev_battery.quarantine_record(raw_envelope,error_code,reason,stage,kafka_topic,kafka_partition,kafka_offset) VALUES(''not-json'',''BAD_JSON'',''Cannot parse'',''INGEST'',''raw'',0,999)',NULL,NULL);
SELECT pg_temp.run_schema_test('partial quarantine event reference rejected','INSERT INTO ev_battery.quarantine_record(run_id,raw_envelope,error_code,reason,stage) SELECT run_id,''bad'',''BAD'',''Bad'',''INGEST'' FROM ev_battery.replay_run LIMIT 1','23503',NULL);
SELECT pg_temp.run_schema_test('partial Kafka coordinates rejected','INSERT INTO ev_battery.quarantine_record(raw_envelope,error_code,reason,stage,kafka_topic) VALUES(''bad'',''BAD'',''Bad'',''INGEST'',''raw'')','23514',NULL);
SELECT 'REPORT:'||replace(encode(convert_to(jsonb_build_object(
    'postgres_version',version(),'mode','single-user PostgreSQL, no sockets',
    'timescaledb_executed',false,'passed',(SELECT count(*) FROM schema_test_results WHERE passed),
    'total',(SELECT count(*) FROM schema_test_results),
    'tests',(SELECT jsonb_agg(to_jsonb(t) ORDER BY name) FROM schema_test_results t))::text,'UTF8'),'base64'),E'\n','') AS export_blob;
SELECT name,passed,sqlstate,detail FROM schema_test_results ORDER BY name;
SELECT count(*) AS total_tests,count(*) FILTER(WHERE passed) AS passed_tests,
       bool_and(passed) AS all_passed FROM schema_test_results;
ROLLBACK;
