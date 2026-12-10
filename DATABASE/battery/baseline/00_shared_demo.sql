-- EV Battery v1.0 - PostgreSQL 16+.

BEGIN;
CREATE SCHEMA ev_shared;

CREATE TABLE ev_shared.app_user (
    user_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    username varchar(100) NOT NULL UNIQUE CHECK (btrim(username) <> ''),
    display_name varchar(200) NOT NULL,
    role_code varchar(20) NOT NULL CHECK (role_code IN ('ADMIN','DRIVER','MANAGER','TECHNICIAN')),
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE ev_shared.vehicle (
    vehicle_id varchar(64) PRIMARY KEY CHECK (btrim(vehicle_id) <> ''),
    display_name varchar(200) NOT NULL,
    status varchar(20) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','INACTIVE')),
    created_at timestamptz NOT NULL DEFAULT now()
);

-- profile_id FK duoc them o script 01 sau khi tao battery_profile.
CREATE TABLE ev_shared.battery (
    battery_id varchar(64) PRIMARY KEY CHECK (btrim(battery_id) <> ''),
    display_name varchar(200) NOT NULL,
    profile_id uuid NOT NULL,
    status varchar(20) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','INACTIVE')),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (battery_id, profile_id)
);
COMMENT ON TABLE ev_shared.app_user IS 'Tham chieu/demo. Xac thuc va phan quyen thuc hien o FastAPI; khong luu mat khau o day.';
COMMENT ON TABLE ev_shared.vehicle IS 'Tham chieu master xe do phan he doi xe quan ly.';
COMMENT ON TABLE ev_shared.battery IS 'Tham chieu master pin. Khong thay the lich su lap pin/phan cong tai xe.';
COMMIT;
