-- TUY CHON: chi chay khi server da CAI TimescaleDB tuong thich voi PostgreSQL.
-- Tai khoan can quyen tao extension. Khong chay file nay neu chi dung PostgreSQL thuan.
-- Chuyen bang rong truoc khi nap du lieu. Khong co co che cai extension qua file SQL nay.
BEGIN;
CREATE EXTENSION IF NOT EXISTS timescaledb;
SELECT create_hypertable(
    'ev_battery.telemetry',
    by_range('event_time', INTERVAL '1 day'),
    if_not_exists => true,
    migrate_data => false
);
COMMIT;
