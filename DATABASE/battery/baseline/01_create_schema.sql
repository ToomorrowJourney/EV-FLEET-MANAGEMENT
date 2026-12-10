-- EV Battery v1.0. Chay SAU 00_shared_demo.sql, tren database demo moi.
-- Bang/column tieng Anh giu dong bo voi ban thiet ke 5.3.
-- Chi tao schema, bang, FK, CHECK, index, trigger va ham ho tro; khong co DROP.
BEGIN;
CREATE SCHEMA ev_battery;

CREATE TABLE ev_battery.battery_profile (
    profile_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    profile_code varchar(100) NOT NULL UNIQUE,
    description text,
    measurement_level varchar(10) NOT NULL CHECK (measurement_level IN ('CELL','PACK')),
    chemistry varchar(60) NOT NULL,
    voltage_unit varchar(5) NOT NULL DEFAULT 'V' CHECK (voltage_unit = 'V'),
    temperature_unit varchar(5) NOT NULL DEFAULT 'C' CHECK (temperature_unit = 'C'),
    schema_version varchar(30) NOT NULL,
    validation_rules jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(validation_rules)='object'),
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE ev_shared.battery ADD CONSTRAINT battery_profile_fk
    FOREIGN KEY (profile_id) REFERENCES ev_battery.battery_profile(profile_id);

CREATE TABLE ev_battery.data_source (
    source_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_code varchar(100) NOT NULL UNIQUE,
    source_name varchar(200) NOT NULL,
    source_type varchar(20) NOT NULL CHECK (source_type IN ('SIMULATED','PUBLIC_DATASET','REAL_DEVICE')),
    profile_id uuid NOT NULL REFERENCES ev_battery.battery_profile,
    mapping_config jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(mapping_config)='object'),
    config_revision integer NOT NULL DEFAULT 1 CHECK (config_revision>0),
    status varchar(20) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','INACTIVE')),
    created_by uuid NOT NULL REFERENCES ev_shared.app_user,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source_id,profile_id)
);

CREATE TABLE ev_battery.dataset_version (
    dataset_version_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id uuid NOT NULL,
    profile_id uuid NOT NULL,
    dataset_name varchar(200) NOT NULL,
    version_tag varchar(50) NOT NULL,
    storage_uri text NOT NULL CHECK (btrim(storage_uri)<>''),
    checksum_sha256 varchar(64) NOT NULL CHECK (checksum_sha256 ~ '^[0-9a-f]{64}$'),
    schema_version varchar(30) NOT NULL,
    source_config_snapshot jsonb NOT NULL CHECK (jsonb_typeof(source_config_snapshot)='object'),
    manifest jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(manifest)='object'),
    status varchar(20) NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT','VALIDATING','READY','PUBLISHED','RETIRED','REJECTED')),
    created_by uuid NOT NULL REFERENCES ev_shared.app_user,
    created_at timestamptz NOT NULL DEFAULT now(),
    published_at timestamptz,
    FOREIGN KEY (source_id,profile_id) REFERENCES ev_battery.data_source(source_id,profile_id),
    UNIQUE (source_id,dataset_name,version_tag),
    UNIQUE (dataset_version_id,source_id,profile_id),
    CHECK (status NOT IN ('PUBLISHED','RETIRED') OR published_at IS NOT NULL)
);

CREATE TABLE ev_battery.quality_report (
    report_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    dataset_version_id uuid NOT NULL REFERENCES ev_battery.dataset_version,
    validator_version varchar(50) NOT NULL,
    rules_snapshot jsonb NOT NULL CHECK (jsonb_typeof(rules_snapshot)='object'),
    total_rows bigint NOT NULL CHECK (total_rows>=0),
    valid_rows bigint NOT NULL CHECK (valid_rows>=0),
    invalid_rows bigint NOT NULL CHECK (invalid_rows>=0),
    warning_rows bigint NOT NULL DEFAULT 0 CHECK (warning_rows>=0),
    passed boolean NOT NULL,
    details jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(details)='object'),
    checked_at timestamptz NOT NULL DEFAULT now(),
    CHECK (total_rows=valid_rows+invalid_rows),
    CHECK (warning_rows<=total_rows),
    CHECK (NOT passed OR (invalid_rows=0 AND total_rows>0))
);

CREATE TABLE ev_battery.model_version (
    model_version_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    profile_id uuid NOT NULL REFERENCES ev_battery.battery_profile,
    model_name varchar(100) NOT NULL,
    version_tag varchar(50) NOT NULL,
    model_kind varchar(40) NOT NULL DEFAULT 'IFD_PROTOTYPE' CHECK (model_kind='IFD_PROTOTYPE'),
    artifact_uri text NOT NULL CHECK (btrim(artifact_uri)<>''),
    artifact_sha256 varchar(64) NOT NULL CHECK (artifact_sha256 ~ '^[0-9a-f]{64}$'),
    feature_schema jsonb NOT NULL CHECK (jsonb_typeof(feature_schema)='array' AND jsonb_array_length(feature_schema)>0),
    label_mapping jsonb NOT NULL CHECK (jsonb_typeof(label_mapping)='object'),
    training_manifest jsonb NOT NULL CHECK (jsonb_typeof(training_manifest)='object'),
    library_versions jsonb NOT NULL CHECK (jsonb_typeof(library_versions)='object'),
    status varchar(20) NOT NULL DEFAULT 'REGISTERED' CHECK (status IN ('REGISTERED','VALIDATED','RETIRED')),
    created_by uuid NOT NULL REFERENCES ev_shared.app_user,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (model_name,version_tag),
    UNIQUE (model_version_id,profile_id)
);

CREATE TABLE ev_battery.policy_version (
    policy_version_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    profile_id uuid NOT NULL REFERENCES ev_battery.battery_profile,
    policy_name varchar(100) NOT NULL,
    version_tag varchar(50) NOT NULL,
    config jsonb NOT NULL CHECK (jsonb_typeof(config)='object'),
    status varchar(20) NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT','PUBLISHED','RETIRED')),
    created_by uuid NOT NULL REFERENCES ev_shared.app_user,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (policy_name,version_tag),
    UNIQUE (policy_version_id,profile_id)
);

CREATE TABLE ev_battery.runtime_binding (
    profile_id uuid PRIMARY KEY REFERENCES ev_battery.battery_profile,
    model_version_id uuid NOT NULL,
    policy_version_id uuid NOT NULL,
    revision integer NOT NULL DEFAULT 1 CHECK (revision>0),
    changed_by uuid NOT NULL REFERENCES ev_shared.app_user,
    changed_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (model_version_id,profile_id) REFERENCES ev_battery.model_version(model_version_id,profile_id),
    FOREIGN KEY (policy_version_id,profile_id) REFERENCES ev_battery.policy_version(policy_version_id,profile_id)
);

CREATE TABLE ev_battery.background_job (
    job_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    job_type varchar(20) NOT NULL CHECK (job_type IN ('IMPORT','REPLAY','RECHECK','EXPORT')),
    status varchar(20) NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','RUNNING','SUCCEEDED','FAILED','CANCELLED')),
    requested_by uuid NOT NULL REFERENCES ev_shared.app_user,
    dataset_version_id uuid REFERENCES ev_battery.dataset_version,
    quarantine_id uuid,
    parameters jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(parameters)='object'),
    progress_percent numeric(5,2) NOT NULL DEFAULT 0 CHECK (progress_percent BETWEEN 0 AND 100),
    attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count>=0),
    result_uri text,
    error_code varchar(80),
    error_message text,
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    finished_at timestamptz,
    CHECK (started_at IS NULL OR started_at>=created_at),
    CHECK (finished_at IS NULL OR (started_at IS NOT NULL AND finished_at>=started_at)),
    CHECK ((job_type='RECHECK') = (quarantine_id IS NOT NULL))
);

CREATE TABLE ev_battery.replay_run (
    run_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id uuid NOT NULL UNIQUE REFERENCES ev_battery.background_job,
    dataset_version_id uuid NOT NULL,
    source_id uuid NOT NULL,
    profile_id uuid NOT NULL,
    model_version_id uuid NOT NULL,
    policy_version_id uuid NOT NULL,
    rerun_of uuid REFERENCES ev_battery.replay_run,
    replay_speed numeric(8,3) NOT NULL DEFAULT 1 CHECK (replay_speed>0 AND replay_speed<=1000),
    config_snapshot jsonb NOT NULL CHECK (jsonb_typeof(config_snapshot)='object'),
    status varchar(20) NOT NULL DEFAULT 'CREATED' CHECK (status IN ('CREATED','RUNNING','STOP_REQUESTED','STOPPED','COMPLETED','FAILED')),
    requested_by uuid NOT NULL REFERENCES ev_shared.app_user,
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    ended_at timestamptz,
    FOREIGN KEY (dataset_version_id,source_id,profile_id) REFERENCES ev_battery.dataset_version(dataset_version_id,source_id,profile_id),
    FOREIGN KEY (model_version_id,profile_id) REFERENCES ev_battery.model_version(model_version_id,profile_id),
    FOREIGN KEY (policy_version_id,profile_id) REFERENCES ev_battery.policy_version(policy_version_id,profile_id),
    UNIQUE (run_id,source_id,profile_id),
    UNIQUE (run_id,model_version_id,profile_id),
    UNIQUE (run_id,policy_version_id,profile_id),
    CHECK (started_at IS NULL OR started_at>=created_at),
    CHECK (ended_at IS NULL OR (started_at IS NOT NULL AND ended_at>=started_at))
);

CREATE TABLE ev_battery.event_registry (
    run_id uuid NOT NULL,
    event_id varchar(128) NOT NULL CHECK (btrim(event_id)<>''),
    source_id uuid NOT NULL,
    profile_id uuid NOT NULL,
    vehicle_id varchar(64) NOT NULL REFERENCES ev_shared.vehicle,
    battery_id varchar(64) NOT NULL,
    event_time timestamptz NOT NULL,
    source_time_s double precision CHECK (source_time_s IS NULL OR (source_time_s>=0 AND source_time_s<'Infinity'::float8)),
    ingested_at timestamptz NOT NULL,
    payload_sha256 varchar(64) NOT NULL CHECK (payload_sha256 ~ '^[0-9a-f]{64}$'),
    raw_payload jsonb NOT NULL CHECK (jsonb_typeof(raw_payload)='object'),
    processing_status varchar(20) NOT NULL DEFAULT 'RECEIVED' CHECK (processing_status IN ('RECEIVED','PROCESSED','QUARANTINED','FAILED')),
    processed_at timestamptz,
    PRIMARY KEY (run_id,event_id),
    FOREIGN KEY (run_id,source_id,profile_id) REFERENCES ev_battery.replay_run(run_id,source_id,profile_id),
    FOREIGN KEY (battery_id,profile_id) REFERENCES ev_shared.battery(battery_id,profile_id),
    UNIQUE (run_id,event_id,profile_id,vehicle_id,battery_id),
    UNIQUE (run_id,event_id,event_time,profile_id,vehicle_id,battery_id),
    CHECK (processed_at IS NULL OR processed_at>=ingested_at)
);

CREATE TABLE ev_battery.telemetry (
    event_time timestamptz NOT NULL,
    run_id uuid NOT NULL,
    event_id varchar(128) NOT NULL,
    profile_id uuid NOT NULL,
    vehicle_id varchar(64) NOT NULL,
    battery_id varchar(64) NOT NULL,
    voltage_v double precision NOT NULL CHECK (voltage_v>=0 AND voltage_v<'Infinity'::float8),
    temperature_c double precision NOT NULL CHECK (temperature_c>=-273.15 AND temperature_c<'Infinity'::float8),
    current_a double precision CHECK (current_a IS NULL OR (current_a>'-Infinity'::float8 AND current_a<'Infinity'::float8)),
    soc_fraction double precision CHECK (soc_fraction IS NULL OR soc_fraction BETWEEN 0 AND 1),
    quality_flags jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(quality_flags)='object'),
    normalization_version varchar(50) NOT NULL,
    stored_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (event_time,run_id,event_id),
    FOREIGN KEY (run_id,event_id,event_time,profile_id,vehicle_id,battery_id)
        REFERENCES ev_battery.event_registry(run_id,event_id,event_time,profile_id,vehicle_id,battery_id)
);

CREATE TABLE ev_battery.quarantine_record (
    quarantine_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id uuid,
    event_id varchar(128),
    raw_envelope text NOT NULL,
    kafka_topic varchar(200),
    kafka_partition integer CHECK (kafka_partition>=0),
    kafka_offset bigint CHECK (kafka_offset>=0),
    error_code varchar(80) NOT NULL,
    reason text NOT NULL,
    stage varchar(30) NOT NULL CHECK (stage IN ('INGEST','SCHEMA','MAPPING','VALIDATION','INFERENCE','PROCESSING')),
    status varchar(20) NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN','RECHECKING','RESOLVED','IGNORED')),
    details jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(details)='object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    resolved_at timestamptz,
    FOREIGN KEY (run_id,event_id) REFERENCES ev_battery.event_registry(run_id,event_id) MATCH FULL,
    UNIQUE (kafka_topic,kafka_partition,kafka_offset),
    CHECK ((kafka_topic IS NULL AND kafka_partition IS NULL AND kafka_offset IS NULL)
        OR (kafka_topic IS NOT NULL AND kafka_partition IS NOT NULL AND kafka_offset IS NOT NULL)),
    CHECK (resolved_at IS NULL OR resolved_at>=created_at),
    CHECK ((status='RESOLVED') = (resolved_at IS NOT NULL))
);
ALTER TABLE ev_battery.background_job ADD CONSTRAINT job_quarantine_fk
    FOREIGN KEY (quarantine_id) REFERENCES ev_battery.quarantine_record;

CREATE TABLE ev_battery.prediction (
    prediction_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id uuid NOT NULL,
    event_id varchar(128) NOT NULL,
    profile_id uuid NOT NULL,
    vehicle_id varchar(64) NOT NULL,
    battery_id varchar(64) NOT NULL,
    model_version_id uuid NOT NULL,
    attempt_no integer NOT NULL DEFAULT 1 CHECK (attempt_no>0),
    input_snapshot jsonb NOT NULL CHECK (jsonb_typeof(input_snapshot)='object'),
    processing_status varchar(20) NOT NULL CHECK (processing_status IN ('SUCCESS','FAILED','SKIPPED')),
    predicted_label varchar(20) CHECK (predicted_label IN ('NORMAL','ANOMALOUS')),
    model_votes jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(model_votes)='object'),
    reason_code varchar(80),
    inference_ms numeric(14,3) CHECK (inference_ms>=0 AND inference_ms<'Infinity'::numeric),
    evaluated_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (run_id,event_id,profile_id,vehicle_id,battery_id)
        REFERENCES ev_battery.event_registry(run_id,event_id,profile_id,vehicle_id,battery_id),
    FOREIGN KEY (run_id,model_version_id,profile_id)
        REFERENCES ev_battery.replay_run(run_id,model_version_id,profile_id),
    UNIQUE (run_id,event_id,model_version_id,attempt_no),
    UNIQUE (prediction_id,run_id,profile_id,vehicle_id,battery_id),
    CHECK ((processing_status='SUCCESS' AND predicted_label IS NOT NULL AND reason_code IS NULL)
        OR (processing_status IN ('FAILED','SKIPPED') AND predicted_label IS NULL AND reason_code IS NOT NULL)),
    CHECK (processing_status<>'SUCCESS' OR COALESCE(
        jsonb_typeof(input_snapshot->'voltage_v')='number' AND jsonb_typeof(input_snapshot->'temperature_c')='number',false))
);

CREATE TABLE ev_battery.alert (
    alert_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id uuid NOT NULL,
    profile_id uuid NOT NULL,
    vehicle_id varchar(64) NOT NULL REFERENCES ev_shared.vehicle,
    battery_id varchar(64) NOT NULL,
    policy_version_id uuid NOT NULL,
    alert_code varchar(80) NOT NULL,
    severity varchar(20) NOT NULL CHECK (severity IN ('INFO','WARNING','CRITICAL')),
    technical_status varchar(20) NOT NULL DEFAULT 'OPEN' CHECK (technical_status IN ('OPEN','RESOLVED')),
    opened_at timestamptz NOT NULL DEFAULT now(),
    last_seen_at timestamptz NOT NULL DEFAULT now(),
    resolved_at timestamptz,
    FOREIGN KEY (run_id,policy_version_id,profile_id) REFERENCES ev_battery.replay_run(run_id,policy_version_id,profile_id),
    FOREIGN KEY (battery_id,profile_id) REFERENCES ev_shared.battery(battery_id,profile_id),
    UNIQUE (alert_id,run_id,profile_id,vehicle_id,battery_id),
    CHECK (last_seen_at>=opened_at),
    CHECK ((technical_status='OPEN' AND resolved_at IS NULL)
        OR (technical_status='RESOLVED' AND resolved_at IS NOT NULL AND resolved_at>=last_seen_at))
);
CREATE UNIQUE INDEX alert_one_open_episode ON ev_battery.alert
    (run_id,vehicle_id,battery_id,policy_version_id,alert_code) WHERE technical_status='OPEN';

CREATE TABLE ev_battery.alert_evidence (
    alert_id uuid NOT NULL,
    prediction_id uuid NOT NULL,
    run_id uuid NOT NULL,
    profile_id uuid NOT NULL,
    vehicle_id varchar(64) NOT NULL,
    battery_id varchar(64) NOT NULL,
    linked_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (alert_id,prediction_id),
    FOREIGN KEY (alert_id,run_id,profile_id,vehicle_id,battery_id)
        REFERENCES ev_battery.alert(alert_id,run_id,profile_id,vehicle_id,battery_id),
    FOREIGN KEY (prediction_id,run_id,profile_id,vehicle_id,battery_id)
        REFERENCES ev_battery.prediction(prediction_id,run_id,profile_id,vehicle_id,battery_id)
);

CREATE TABLE ev_battery.delivery_outbox (
    delivery_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    alert_id uuid NOT NULL REFERENCES ev_battery.alert,
    destination varchar(100) NOT NULL DEFAULT 'FLEET',
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload)='object'),
    status varchar(20) NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','SENDING','RETRY','ACKNOWLEDGED','REJECTED','DEAD_LETTER')),
    attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count>=0),
    next_attempt_at timestamptz NOT NULL DEFAULT now(),
    locked_until timestamptz,
    last_error text,
    receipt_reference varchar(200),
    created_at timestamptz NOT NULL DEFAULT now(),
    acknowledged_at timestamptz,
    UNIQUE (alert_id,destination),
    CHECK (COALESCE(payload->>'delivery_id'=delivery_id::text,false)),
    CHECK (COALESCE(payload->>'alert_id'=alert_id::text,false)),
    CHECK ((status='ACKNOWLEDGED' AND acknowledged_at IS NOT NULL AND receipt_reference IS NOT NULL)
        OR (status<>'ACKNOWLEDGED' AND acknowledged_at IS NULL)),
    CHECK (acknowledged_at IS NULL OR acknowledged_at>=created_at)
);

CREATE TABLE ev_battery.delivery_attempt (
    delivery_id uuid NOT NULL REFERENCES ev_battery.delivery_outbox,
    attempt_no integer NOT NULL CHECK (attempt_no>0),
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz NOT NULL,
    outcome varchar(25) NOT NULL CHECK (outcome IN ('ACKNOWLEDGED','RETRYABLE_ERROR','REJECTED')),
    http_status smallint CHECK (http_status BETWEEN 100 AND 599),
    response_metadata jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(response_metadata)='object'),
    error_message text,
    PRIMARY KEY (delivery_id,attempt_no),
    CHECK (finished_at>=started_at),
    CHECK (outcome<>'ACKNOWLEDGED' OR COALESCE(http_status BETWEEN 200 AND 299,false))
);

CREATE TABLE ev_battery.audit_log (
    audit_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_kind varchar(10) NOT NULL CHECK (actor_kind IN ('USER','SYSTEM')),
    actor_user_id uuid REFERENCES ev_shared.app_user,
    action varchar(100) NOT NULL,
    resource_type varchar(100) NOT NULL,
    resource_id text NOT NULL,
    request_id varchar(128),
    before_data jsonb,
    after_data jsonb,
    occurred_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((actor_kind='USER') = (actor_user_id IS NOT NULL))
);

-- Index phuc vu FK va cac truy van chinh.
CREATE INDEX dataset_profile_idx ON ev_battery.dataset_version(profile_id);
CREATE INDEX quality_dataset_idx ON ev_battery.quality_report(dataset_version_id,checked_at DESC);
CREATE INDEX job_pending_idx ON ev_battery.background_job(status,created_at);
CREATE INDEX job_recheck_idx ON ev_battery.background_job(quarantine_id) WHERE quarantine_id IS NOT NULL;
CREATE INDEX replay_dataset_idx ON ev_battery.replay_run(dataset_version_id);
CREATE INDEX event_vehicle_time_idx ON ev_battery.event_registry(vehicle_id,event_time DESC);
CREATE INDEX event_processing_idx ON ev_battery.event_registry(run_id,processing_status);
CREATE INDEX telemetry_vehicle_time_idx ON ev_battery.telemetry(vehicle_id,event_time DESC);
CREATE INDEX telemetry_battery_time_idx ON ev_battery.telemetry(battery_id,event_time DESC);
CREATE INDEX quarantine_open_idx ON ev_battery.quarantine_record(status,created_at DESC);
CREATE INDEX prediction_history_idx ON ev_battery.prediction(vehicle_id,evaluated_at DESC);
CREATE INDEX prediction_model_idx ON ev_battery.prediction(model_version_id);
CREATE INDEX alert_history_idx ON ev_battery.alert(vehicle_id,opened_at DESC);
CREATE INDEX evidence_prediction_idx ON ev_battery.alert_evidence(prediction_id);
CREATE INDEX outbox_pending_idx ON ev_battery.delivery_outbox(next_attempt_at) WHERE status IN ('PENDING','RETRY','SENDING');
CREATE INDEX audit_resource_idx ON ev_battery.audit_log(resource_type,resource_id,occurred_at DESC);

-- Giu payload bat bien, chi cho phep thay cac cot duoc liet ke trong TG_ARGV.
CREATE FUNCTION ev_battery.guard_immutable_payload() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='DELETE' THEN
        RAISE EXCEPTION 'Append-only/versioned table %: delete is not allowed by v1 policy',TG_TABLE_NAME USING ERRCODE='23514';
    END IF;
    IF (to_jsonb(NEW)-COALESCE(TG_ARGV,ARRAY[]::text[])) IS DISTINCT FROM
       (to_jsonb(OLD)-COALESCE(TG_ARGV,ARRAY[]::text[])) THEN
        RAISE EXCEPTION 'Immutable payload in %; create a new version/attempt',TG_TABLE_NAME USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER profile_immutable BEFORE UPDATE OR DELETE ON ev_battery.battery_profile
    FOR EACH ROW EXECUTE FUNCTION ev_battery.guard_immutable_payload('is_active');
CREATE TRIGGER model_immutable BEFORE UPDATE OR DELETE ON ev_battery.model_version
    FOR EACH ROW EXECUTE FUNCTION ev_battery.guard_immutable_payload('status');
CREATE TRIGGER event_identity_immutable BEFORE UPDATE OR DELETE ON ev_battery.event_registry
    FOR EACH ROW EXECUTE FUNCTION ev_battery.guard_immutable_payload('processing_status','processed_at');
CREATE TRIGGER prediction_immutable BEFORE UPDATE OR DELETE ON ev_battery.prediction
    FOR EACH ROW EXECUTE FUNCTION ev_battery.guard_immutable_payload();
CREATE TRIGGER telemetry_immutable BEFORE UPDATE OR DELETE ON ev_battery.telemetry
    FOR EACH ROW EXECUTE FUNCTION ev_battery.guard_immutable_payload();
CREATE TRIGGER quality_immutable BEFORE UPDATE OR DELETE ON ev_battery.quality_report
    FOR EACH ROW EXECUTE FUNCTION ev_battery.guard_immutable_payload();
CREATE TRIGGER evidence_immutable BEFORE UPDATE OR DELETE ON ev_battery.alert_evidence
    FOR EACH ROW EXECUTE FUNCTION ev_battery.guard_immutable_payload();
CREATE TRIGGER attempt_immutable BEFORE UPDATE OR DELETE ON ev_battery.delivery_attempt
    FOR EACH ROW EXECUTE FUNCTION ev_battery.guard_immutable_payload();
CREATE TRIGGER audit_immutable BEFORE UPDATE OR DELETE ON ev_battery.audit_log
    FOR EACH ROW EXECUTE FUNCTION ev_battery.guard_immutable_payload();
CREATE TRIGGER replay_snapshot_immutable BEFORE UPDATE OR DELETE ON ev_battery.replay_run
    FOR EACH ROW EXECUTE FUNCTION ev_battery.guard_immutable_payload('status','started_at','ended_at');
CREATE TRIGGER alert_context_immutable BEFORE UPDATE OR DELETE ON ev_battery.alert
    FOR EACH ROW EXECUTE FUNCTION ev_battery.guard_immutable_payload('technical_status','last_seen_at','resolved_at');
CREATE TRIGGER outbox_payload_immutable BEFORE UPDATE OR DELETE ON ev_battery.delivery_outbox
    FOR EACH ROW EXECUTE FUNCTION ev_battery.guard_immutable_payload('status','attempt_count','next_attempt_at','locked_until','last_error','receipt_reference','acknowledged_at');

CREATE FUNCTION ev_battery.guard_version_publication() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='DELETE' THEN
        RAISE EXCEPTION 'Version records are retained' USING ERRCODE='23514';
    END IF;
    IF TG_OP='INSERT' THEN
        IF TG_TABLE_NAME='dataset_version' AND NEW.status IN ('PUBLISHED','RETIRED') THEN
            RAISE EXCEPTION 'Create draft dataset, validate, then publish' USING ERRCODE='23514';
        END IF;
        RETURN NEW;
    END IF;
    IF TG_TABLE_NAME='dataset_version' AND
        (to_jsonb(NEW)-ARRAY['status','published_at']) IS DISTINCT FROM
        (to_jsonb(OLD)-ARRAY['status','published_at']) THEN
        RAISE EXCEPTION 'Dataset content is immutable from creation; create a new version' USING ERRCODE='23514';
    END IF;
    IF OLD.status IN ('PUBLISHED','RETIRED') THEN
        IF (to_jsonb(NEW)-'status') IS DISTINCT FROM (to_jsonb(OLD)-'status')
            OR NEW.status NOT IN ('PUBLISHED','RETIRED') THEN
            RAISE EXCEPTION 'Published version is immutable' USING ERRCODE='23514';
        END IF;
    END IF;
    IF TG_TABLE_NAME='dataset_version' AND NEW.status='PUBLISHED' AND OLD.status<>'PUBLISHED' THEN
        IF NOT EXISTS (SELECT 1 FROM ev_battery.quality_report q WHERE q.dataset_version_id=NEW.dataset_version_id AND q.passed) THEN
            RAISE EXCEPTION 'Cannot publish dataset without a passing quality report' USING ERRCODE='23514';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER dataset_publication BEFORE INSERT OR UPDATE OR DELETE ON ev_battery.dataset_version
    FOR EACH ROW EXECUTE FUNCTION ev_battery.guard_version_publication();
CREATE TRIGGER policy_publication BEFORE UPDATE OR DELETE ON ev_battery.policy_version
    FOR EACH ROW EXECUTE FUNCTION ev_battery.guard_version_publication();

CREATE FUNCTION ev_battery.validate_runtime_binding() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='UPDATE' AND (NEW.profile_id<>OLD.profile_id OR NEW.revision<>OLD.revision+1) THEN
        RAISE EXCEPTION 'Binding update must preserve profile and increment revision by one' USING ERRCODE='23514';
    END IF;
    PERFORM 1 FROM ev_battery.model_version WHERE model_version_id=NEW.model_version_id AND profile_id=NEW.profile_id AND status='VALIDATED' FOR SHARE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Model must be validated and compatible' USING ERRCODE='23514'; END IF;
    PERFORM 1 FROM ev_battery.policy_version WHERE policy_version_id=NEW.policy_version_id AND profile_id=NEW.profile_id AND status='PUBLISHED' FOR SHARE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Policy must be published and compatible' USING ERRCODE='23514'; END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER runtime_compatibility BEFORE INSERT OR UPDATE ON ev_battery.runtime_binding
    FOR EACH ROW EXECUTE FUNCTION ev_battery.validate_runtime_binding();

CREATE FUNCTION ev_battery.validate_new_replay() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM ev_battery.dataset_version WHERE dataset_version_id=NEW.dataset_version_id AND status='PUBLISHED' FOR SHARE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Replay requires a published dataset' USING ERRCODE='23514'; END IF;
    PERFORM 1 FROM ev_battery.model_version WHERE model_version_id=NEW.model_version_id AND status='VALIDATED' FOR SHARE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Replay requires a validated model' USING ERRCODE='23514'; END IF;
    PERFORM 1 FROM ev_battery.policy_version WHERE policy_version_id=NEW.policy_version_id AND status='PUBLISHED' FOR SHARE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Replay requires a published policy' USING ERRCODE='23514'; END IF;
    PERFORM 1 FROM ev_battery.background_job WHERE job_id=NEW.job_id AND job_type='REPLAY' FOR SHARE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Replay requires a REPLAY job' USING ERRCODE='23514'; END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER replay_preconditions BEFORE INSERT ON ev_battery.replay_run
    FOR EACH ROW EXECUTE FUNCTION ev_battery.validate_new_replay();

CREATE FUNCTION ev_battery.validate_alert_evidence() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM ev_battery.prediction WHERE prediction_id=NEW.prediction_id
        AND processing_status='SUCCESS' AND predicted_label='ANOMALOUS';
    IF NOT FOUND THEN RAISE EXCEPTION 'Alert evidence must be a successful anomalous prediction' USING ERRCODE='23514'; END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER alert_evidence_label BEFORE INSERT ON ev_battery.alert_evidence
    FOR EACH ROW EXECUTE FUNCTION ev_battery.validate_alert_evidence();

-- CAS helper: expected_revision=0 de tao binding lan dau; cap nhat/rollback van tang revision.
-- API van phai xac thuc actor, kiem tra quyen ADMIN va ghi ly do. Ham nay KHONG thay the xac thuc.
CREATE FUNCTION ev_battery.set_runtime_binding(
    p_profile uuid,p_model uuid,p_policy uuid,p_expected_revision integer,p_actor uuid
) RETURNS ev_battery.runtime_binding LANGUAGE plpgsql AS $$
DECLARE old_row ev_battery.runtime_binding; new_row ev_battery.runtime_binding;
BEGIN
    SELECT * INTO old_row FROM ev_battery.runtime_binding WHERE profile_id=p_profile;
    IF p_expected_revision=0 THEN
        INSERT INTO ev_battery.runtime_binding(profile_id,model_version_id,policy_version_id,changed_by)
        VALUES(p_profile,p_model,p_policy,p_actor) ON CONFLICT DO NOTHING RETURNING * INTO new_row;
    ELSE
        UPDATE ev_battery.runtime_binding SET model_version_id=p_model,policy_version_id=p_policy,
            revision=revision+1,changed_by=p_actor,changed_at=clock_timestamp()
        WHERE profile_id=p_profile AND revision=p_expected_revision RETURNING * INTO new_row;
    END IF;
    IF new_row.profile_id IS NULL THEN
        RAISE EXCEPTION 'Binding revision conflict; reload before changing' USING ERRCODE='40001';
    END IF;
    INSERT INTO ev_battery.audit_log(actor_kind,actor_user_id,action,resource_type,resource_id,before_data,after_data)
    VALUES('USER',p_actor,'SET_RUNTIME_BINDING','runtime_binding',p_profile::text,to_jsonb(old_row),to_jsonb(new_row));
    RETURN new_row;
END;
$$;

CREATE VIEW ev_battery.v_daily_prediction_summary AS
SELECT (evaluated_at AT TIME ZONE 'UTC')::date AS utc_day,vehicle_id,model_version_id,
    count(*) AS total_results,
    count(*) FILTER (WHERE processing_status='SUCCESS' AND predicted_label='ANOMALOUS') AS anomalous_results,
    count(*) FILTER (WHERE processing_status<>'SUCCESS') AS unevaluated_results
FROM ev_battery.prediction GROUP BY 1,2,3;

COMMENT ON TABLE ev_battery.telemetry IS 'Time-series; khoa vat ly co event_time. Khong dat nguong an toan V/T lam CHECK de loai bo mau loi pin.';
COMMENT ON TABLE ev_battery.event_registry IS 'Dinh danh logic (run_id,event_id); raw_payload va ngu canh bat bien. Goi khong nhan dien duoc tai nguyen duoc luu o quarantine_record voi lien ket su kien NULL.';
COMMENT ON TABLE ev_battery.alert_evidence IS 'Bang noi N-N; FK ghep bao dam cung run/profile/xe/pin, trigger chi nhan ket qua ANOMALOUS thanh cong.';
COMMENT ON TABLE ev_battery.delivery_outbox IS 'Mot thong diep ban dau cho moi alert/destination; cap nhat canh bao o giai doan sau can version hop dong rieng.';
COMMENT ON TABLE ev_battery.audit_log IS 'resource_id la tham chieu da hinh dung cho audit, khong phai FK toi moi bang.';
COMMENT ON TABLE ev_battery.runtime_binding IS 'Cau hinh mac dinh cho phien moi. Phien dang chay giu snapshot cua no.';
COMMIT;
