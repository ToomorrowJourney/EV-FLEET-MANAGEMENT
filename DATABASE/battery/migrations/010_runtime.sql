ALTER TABLE ev_shared.app_user ADD COLUMN password_hash text;
ALTER TABLE ev_shared.app_user ADD COLUMN can_manage_accounts boolean NOT NULL DEFAULT false;

CREATE TABLE ev_shared.app_session (
    session_hash text PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES ev_shared.app_user,
    csrf_hash text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz
);
CREATE INDEX app_session_user ON ev_shared.app_session(user_id) WHERE revoked_at IS NULL;

CREATE TABLE ev_shared.login_throttle (
    bucket text PRIMARY KEY,
    window_started timestamptz NOT NULL,
    attempts integer NOT NULL CHECK (attempts >= 0)
);

CREATE TABLE ev_shared.service_identity (
    name text PRIMARY KEY,
    token_hash text NOT NULL UNIQUE,
    vehicle_ids text[] NOT NULL,
    battery_ids text[],
    allow_replay boolean NOT NULL DEFAULT false,
    enabled boolean NOT NULL DEFAULT true
);

CREATE TABLE ev_battery.idempotency_request (
    actor_id uuid NOT NULL REFERENCES ev_shared.app_user,
    endpoint text NOT NULL,
    request_key varchar(180) NOT NULL,
    body_sha256 text NOT NULL,
    response jsonb,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(actor_id, endpoint, request_key)
);

ALTER TABLE ev_battery.background_job ADD COLUMN lease_until timestamptz;

CREATE TABLE ev_battery.broker_ack (
    run_id uuid NOT NULL REFERENCES ev_battery.replay_run,
    ordinal bigint NOT NULL CHECK (ordinal>=0),
    event_id text NOT NULL,
    partition_id integer NOT NULL DEFAULT 0,
    broker_offset bigint NOT NULL DEFAULT 0,
    sent_at timestamptz NOT NULL,
    acknowledged_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (run_id, ordinal),
    UNIQUE (run_id, event_id)
);

CREATE TABLE ev_battery.event_timing (
    run_id uuid NOT NULL,
    event_id varchar(128) NOT NULL,
    sent_at timestamptz,
    commit_seen_at timestamptz NOT NULL,
    PRIMARY KEY(run_id,event_id),
    FOREIGN KEY(run_id,event_id) REFERENCES ev_battery.event_registry
);

CREATE TABLE ev_battery.broker_observation (
    topic text NOT NULL,
    partition_id integer NOT NULL,
    broker_offset bigint NOT NULL,
    run_id uuid,
    event_id text,
    outcome text NOT NULL CHECK (outcome IN
        ('PROCESSED','QUARANTINED','FAILED','DUPLICATE','CONFLICT')),
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(topic,partition_id,broker_offset)
);
CREATE INDEX broker_observation_run ON ev_battery.broker_observation(run_id, outcome);

CREATE TABLE ev_battery.episode_state (
    run_id uuid NOT NULL REFERENCES ev_battery.replay_run,
    vehicle_id text NOT NULL,
    battery_id text NOT NULL,
    anomalous_ids uuid[] NOT NULL DEFAULT '{}',
    normal_streak integer NOT NULL DEFAULT 0,
    open_alert_id uuid REFERENCES ev_battery.alert,
    last_event_time timestamptz,
    PRIMARY KEY(run_id,vehicle_id,battery_id)
);

CREATE TABLE ev_battery.worker_health (
    worker text PRIMARY KEY,
    updated_at timestamptz NOT NULL,
    detail jsonb NOT NULL DEFAULT '{}'
);

CREATE TABLE ev_battery.mock_fleet_receipt (
    delivery_id uuid PRIMARY KEY,
    body_sha256 text NOT NULL,
    receipt_reference text NOT NULL UNIQUE,
    payload jsonb NOT NULL,
    accepted_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX event_by_vehicle_time ON ev_battery.event_registry(vehicle_id, battery_id, event_time DESC);
CREATE INDEX job_claim ON ev_battery.background_job(job_type, status, created_at);

