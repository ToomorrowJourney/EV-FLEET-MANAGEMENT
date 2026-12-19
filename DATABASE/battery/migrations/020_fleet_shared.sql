CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE SCHEMA ev_fleet;

CREATE TABLE ev_shared.vehicle_battery_installation (
    installation_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    vehicle_id varchar(64) NOT NULL REFERENCES ev_shared.vehicle,
    battery_id varchar(64) NOT NULL REFERENCES ev_shared.battery,
    valid_from timestamptz NOT NULL CHECK (isfinite(valid_from)),
    valid_until timestamptz,
    recorded_by uuid NOT NULL REFERENCES ev_shared.app_user,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    opened_reference varchar(120),
    closed_by uuid REFERENCES ev_shared.app_user,
    closed_at timestamptz,
    closed_reference varchar(120),
    UNIQUE (installation_id, vehicle_id, battery_id),
    CHECK (valid_until IS NULL OR (isfinite(valid_until) AND valid_until > valid_from)),
    CHECK ((valid_until IS NULL AND closed_by IS NULL AND closed_at IS NULL) OR
           (valid_until IS NOT NULL AND closed_by IS NOT NULL AND closed_at IS NOT NULL)),
    EXCLUDE USING gist (vehicle_id WITH =, tstzrange(valid_from, valid_until, '[)') WITH &&),
    EXCLUDE USING gist (battery_id WITH =, tstzrange(valid_from, valid_until, '[)') WITH &&)
);

CREATE TABLE ev_fleet.vehicle_operation (
    vehicle_id varchar(64) PRIMARY KEY REFERENCES ev_shared.vehicle,
    allowed_profile_id uuid NOT NULL REFERENCES ev_battery.battery_profile,
    operating_state text NOT NULL CHECK (operating_state IN ('READY','RESTRICTED','MAINTENANCE')),
    consumption_kwh_per_km numeric(7,4) NOT NULL CHECK (consumption_kwh_per_km > 0 AND consumption_kwh_per_km <= 10)
);

CREATE TABLE ev_fleet.charging_point (
    charging_point_id varchar(64) PRIMARY KEY,
    display_name varchar(200) NOT NULL,
    latitude double precision NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude double precision NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    effective_power_kw numeric(9,3) NOT NULL CHECK (effective_power_kw > 0 AND effective_power_kw <= 1000),
    is_active boolean NOT NULL DEFAULT true
);

CREATE TABLE ev_fleet.pack_snapshot (
    snapshot_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    installation_id uuid NOT NULL REFERENCES ev_shared.vehicle_battery_installation,
    measured_at timestamptz NOT NULL CHECK (isfinite(measured_at)),
    source text NOT NULL CHECK (source IN ('DEMO_PACK','VERIFIED_PACK')),
    soc_fraction numeric(8,6) NOT NULL CHECK (soc_fraction BETWEEN 0 AND 1),
    full_kwh numeric(11,4) CHECK (full_kwh > 0 AND full_kwh <= 100000),
    nominal_kwh numeric(11,4) CHECK (nominal_kwh > 0 AND nominal_kwh <= 100000),
    soh_fraction numeric(8,6) CHECK (soh_fraction > 0 AND soh_fraction <= 1),
    reserve_fraction numeric(8,6) NOT NULL CHECK (reserve_fraction BETWEEN 0 AND 1),
    charge_ceiling_fraction numeric(8,6) NOT NULL DEFAULT 1 CHECK (charge_ceiling_fraction > 0 AND charge_ceiling_fraction <= 1),
    CHECK (full_kwh IS NOT NULL OR (nominal_kwh IS NOT NULL AND soh_fraction IS NOT NULL)),
    CHECK (reserve_fraction <= charge_ceiling_fraction),
    UNIQUE (installation_id, measured_at),
    UNIQUE (snapshot_id, installation_id)
);

CREATE TABLE ev_fleet.work_shift (
    shift_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    vehicle_id varchar(64) NOT NULL REFERENCES ev_shared.vehicle,
    driver_id uuid NOT NULL REFERENCES ev_shared.app_user,
    starts_at timestamptz NOT NULL CHECK (isfinite(starts_at)),
    ends_at timestamptz NOT NULL CHECK (isfinite(ends_at) AND ends_at > starts_at),
    is_active boolean NOT NULL DEFAULT true,
    created_by uuid NOT NULL REFERENCES ev_shared.app_user,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    demo_key varchar(64) UNIQUE,
    UNIQUE (shift_id, vehicle_id, driver_id),
    EXCLUDE USING gist (vehicle_id WITH =, tstzrange(starts_at, ends_at, '[)') WITH &&) WHERE (is_active),
    EXCLUDE USING gist (driver_id WITH =, tstzrange(starts_at, ends_at, '[)') WITH &&) WHERE (is_active)
);

CREATE TABLE ev_fleet.task (
    task_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    title varchar(160) NOT NULL CHECK (btrim(title) <> ''),
    starts_at timestamptz NOT NULL CHECK (isfinite(starts_at)),
    ends_at timestamptz NOT NULL CHECK (isfinite(ends_at) AND ends_at > starts_at),
    pickup_service_min smallint NOT NULL CHECK (pickup_service_min BETWEEN 0 AND 240),
    delivery_service_min smallint NOT NULL CHECK (delivery_service_min BETWEEN 0 AND 240),
    status text NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT','ASSIGNED')),
    created_by uuid NOT NULL REFERENCES ev_shared.app_user,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX fleet_task_owner ON ev_fleet.task(created_by, created_at DESC);

CREATE TABLE ev_fleet.route_plan (
    plan_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id uuid NOT NULL REFERENCES ev_fleet.task,
    version integer NOT NULL CHECK (version > 0),
    provider text NOT NULL CHECK (provider IN ('mock','google')),
    created_by uuid NOT NULL REFERENCES ev_shared.app_user,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (task_id, version),
    UNIQUE (plan_id, task_id, provider)
);

CREATE TABLE ev_fleet.route_stop (
    plan_id uuid NOT NULL REFERENCES ev_fleet.route_plan,
    ordinal smallint NOT NULL CHECK (ordinal BETWEEN 0 AND 2),
    kind text NOT NULL CHECK (kind IN ('PICKUP','CHARGE','DELIVERY')),
    place_id varchar(256),
    charging_point_id varchar(64) REFERENCES ev_fleet.charging_point,
    PRIMARY KEY (plan_id, ordinal),
    UNIQUE (plan_id, kind),
    CHECK ((kind = 'CHARGE' AND ordinal = 1 AND place_id IS NULL AND charging_point_id IS NOT NULL)
        OR (kind = 'PICKUP' AND ordinal = 0 AND place_id IS NOT NULL AND charging_point_id IS NULL)
        OR (kind = 'DELIVERY' AND ordinal IN (1, 2) AND place_id IS NOT NULL AND charging_point_id IS NULL))
);
CREATE INDEX fleet_route_stop_charger ON ev_fleet.route_stop(charging_point_id) WHERE charging_point_id IS NOT NULL;

CREATE TABLE ev_fleet.assignment (
    assignment_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id uuid NOT NULL UNIQUE REFERENCES ev_fleet.task,
    plan_id uuid NOT NULL,
    route_provider text NOT NULL CHECK (route_provider = 'mock'),
    shift_id uuid NOT NULL,
    installation_id uuid NOT NULL,
    vehicle_id varchar(64) NOT NULL REFERENCES ev_shared.vehicle,
    battery_id varchar(64) NOT NULL REFERENCES ev_shared.battery,
    driver_id uuid NOT NULL REFERENCES ev_shared.app_user,
    starts_at timestamptz NOT NULL CHECK (isfinite(starts_at)),
    ends_at timestamptz NOT NULL CHECK (isfinite(ends_at) AND ends_at > starts_at),
    schedule jsonb NOT NULL CHECK (jsonb_typeof(schedule) = 'object'),
    energy_snapshot_id uuid NOT NULL,
    assessment_prediction_id uuid NOT NULL,
    assessment_event_time timestamptz NOT NULL,
    assessment_is_replay boolean NOT NULL,
    confirmed_by uuid NOT NULL REFERENCES ev_shared.app_user,
    confirmed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    FOREIGN KEY (plan_id, task_id, route_provider) REFERENCES ev_fleet.route_plan(plan_id, task_id, provider),
    FOREIGN KEY (shift_id, vehicle_id, driver_id) REFERENCES ev_fleet.work_shift(shift_id, vehicle_id, driver_id),
    FOREIGN KEY (installation_id, vehicle_id, battery_id)
        REFERENCES ev_shared.vehicle_battery_installation(installation_id, vehicle_id, battery_id),
    FOREIGN KEY (energy_snapshot_id, installation_id) REFERENCES ev_fleet.pack_snapshot(snapshot_id, installation_id),
    EXCLUDE USING gist (vehicle_id WITH =, tstzrange(starts_at, ends_at, '[)') WITH &&),
    EXCLUDE USING gist (driver_id WITH =, tstzrange(starts_at, ends_at, '[)') WITH &&)
);
CREATE INDEX fleet_assignment_shift ON ev_fleet.assignment(shift_id);
CREATE INDEX fleet_assignment_installation ON ev_fleet.assignment(installation_id);
