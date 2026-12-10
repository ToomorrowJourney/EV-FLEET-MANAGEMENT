CREATE SCHEMA IF NOT EXISTS warehouse;
CREATE SCHEMA IF NOT EXISTS mart;

CREATE OR REPLACE VIEW warehouse.dim_date AS
SELECT utc_day, strftime(utc_day,'%Y%m%d')::INTEGER AS date_key,
       year(utc_day) AS year, month(utc_day) AS month, day(utc_day) AS day
FROM (
    SELECT event_time::DATE AS utc_day FROM silver.fact_event
    UNION SELECT created_at::DATE FROM silver.fact_delivery
    UNION SELECT checked_at::DATE FROM silver.fact_data_quality
    UNION SELECT opened_at::DATE FROM silver.fact_alert
) d WHERE utc_day IS NOT NULL;

CREATE OR REPLACE VIEW warehouse.dim_run AS SELECT * FROM silver.dim_run;
CREATE OR REPLACE VIEW warehouse.dim_model AS SELECT * FROM silver.dim_model;
CREATE OR REPLACE VIEW warehouse.dim_policy AS SELECT * FROM silver.dim_policy;
CREATE OR REPLACE VIEW warehouse.dim_vehicle AS SELECT * FROM silver.dim_vehicle;
CREATE OR REPLACE VIEW warehouse.dim_battery_profile AS SELECT * FROM silver.dim_battery_profile;
CREATE OR REPLACE VIEW warehouse.dim_source_version AS SELECT * FROM silver.dim_source_version;
CREATE OR REPLACE VIEW warehouse.fact_telemetry AS
SELECT *,strftime(event_time,'%Y%m%d')::INTEGER AS date_key FROM silver.fact_telemetry;
CREATE OR REPLACE VIEW warehouse.fact_assessment AS
SELECT *,strftime(event_time,'%Y%m%d')::INTEGER AS date_key FROM silver.fact_assessment;
CREATE OR REPLACE VIEW warehouse.fact_alert AS
SELECT *,strftime(opened_at,'%Y%m%d')::INTEGER AS date_key FROM silver.fact_alert;
CREATE OR REPLACE VIEW warehouse.bridge_alert_evidence AS SELECT * FROM silver.bridge_alert_evidence;
CREATE OR REPLACE VIEW warehouse.fact_delivery AS
SELECT *,strftime(created_at,'%Y%m%d')::INTEGER AS date_key FROM silver.fact_delivery;
CREATE OR REPLACE VIEW warehouse.fact_delivery_attempt AS SELECT * FROM silver.fact_delivery_attempt;
CREATE OR REPLACE VIEW warehouse.fact_data_quality AS
SELECT *,strftime(checked_at,'%Y%m%d')::INTEGER AS date_key FROM silver.fact_data_quality;

CREATE OR REPLACE VIEW warehouse.current_assessment AS
SELECT a.* FROM warehouse.fact_assessment a JOIN warehouse.dim_run r USING(run_id,model_version_id)
QUALIFY row_number() OVER (PARTITION BY a.run_id,a.event_id ORDER BY a.attempt_no DESC,a.prediction_id DESC)=1;

CREATE OR REPLACE VIEW mart.vehicle_hourly AS
SELECT date_trunc('hour',t.event_time) AS hour_utc,t.run_id,t.vehicle_id,t.battery_id,t.profile_id,
       t.source_type,t.is_replay,count(*) AS samples,
       count_if(p.processing_status='SUCCESS') AS assessed,
       count_if(p.processing_status='FAILED') AS failed,
       count_if(p.processing_status='SKIPPED') AS skipped,
       count_if(p.prediction_id IS NULL) AS assessment_missing,
       count_if(p.predicted_label='ANOMALOUS') AS anomalous,
       count_if(p.predicted_label='ANOMALOUS')::DOUBLE/nullif(count_if(p.processing_status='SUCCESS'),0) AS anomalous_fraction,
       min(t.voltage_v) AS voltage_min, max(t.voltage_v) AS voltage_max, avg(t.voltage_v) AS voltage_avg,
       min(t.temperature_c) AS temperature_min, max(t.temperature_c) AS temperature_max, avg(t.temperature_c) AS temperature_avg
FROM warehouse.fact_telemetry t LEFT JOIN warehouse.current_assessment p USING(run_id,event_id)
GROUP BY ALL;

CREATE OR REPLACE VIEW mart.delivery_daily AS
WITH attempts AS (
  SELECT delivery_id,count(*) AS attempts FROM warehouse.fact_delivery_attempt GROUP BY delivery_id
)
SELECT d.created_at::DATE AS created_day_utc,d.destination,d.source_type,d.is_replay,
       count(DISTINCT d.alert_id) AS alert_episodes,count(*) AS deliveries,
       count_if(d.status='ACKNOWLEDGED') AS acked,count_if(d.status='REJECTED') AS rejected,
       count_if(d.status='DEAD_LETTER') AS dead_letter,count_if(d.status IN ('PENDING','SENDING','RETRY')) AS pending,
       sum(coalesce(a.attempts,0)) AS attempts,sum(greatest(coalesce(a.attempts,0)-1,0)) AS retries,
       median(epoch(d.acknowledged_at-d.created_at)*1000) FILTER(WHERE d.status='ACKNOWLEDGED') AS median_ack_ms
FROM warehouse.fact_delivery d LEFT JOIN attempts a USING(delivery_id)
GROUP BY ALL;

CREATE OR REPLACE VIEW mart.dataset_quality AS
SELECT *,invalid_rows::DOUBLE/nullif(total_rows,0) AS invalid_fraction, details::JSON->'codes' AS error_codes
FROM warehouse.fact_data_quality
QUALIFY row_number() OVER (PARTITION BY dataset_version_id ORDER BY checked_at DESC,report_id DESC)=1;

CREATE OR REPLACE VIEW mart.model_hourly AS
SELECT date_trunc('hour',event_time) AS hour_utc,model_version_id,policy_version_id,source_type,is_replay,
       count(*) AS assessments,count_if(processing_status='SUCCESS') AS completed,
       count_if(processing_status='FAILED') AS failed,count_if(processing_status='SKIPPED') AS skipped,
       count_if(predicted_label='ANOMALOUS') AS anomalous,
       count_if(predicted_label='ANOMALOUS')::DOUBLE/nullif(count_if(processing_status='SUCCESS'),0) AS anomalous_fraction,
       quantile_cont(inference_ms,0.95) FILTER(WHERE processing_status='SUCCESS') AS inference_p95_ms
FROM warehouse.current_assessment GROUP BY ALL;

