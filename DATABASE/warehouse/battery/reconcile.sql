-- Run after installing a single verified snapshot into DuckDB.
SELECT date_key,count(*) AS samples FROM warehouse.fact_telemetry GROUP BY date_key ORDER BY date_key;
SELECT hour_utc,run_id,vehicle_id,samples,assessed,anomalous,anomalous_fraction FROM mart.vehicle_hourly ORDER BY hour_utc,vehicle_id;
SELECT created_day_utc,destination,deliveries,attempts,retries,acked,rejected FROM mart.delivery_daily;
SELECT dataset_version_id,total_rows,valid_rows,invalid_rows,error_codes FROM mart.dataset_quality;
SELECT model_version_id,hour_utc,completed,failed,anomalous_fraction,inference_p95_ms FROM mart.model_hourly;

