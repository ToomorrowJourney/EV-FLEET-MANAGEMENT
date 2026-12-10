"""Set-based persistence for consecutive normal observations."""
from ..db import j,rows


def persist_normal_batch(conn, candidates):
    """Insert new normal measurements when there is no active alert for the pair.

    A row already stored at another offset returns to the ordinary flow so the
    consumer can compare hashes. Rows in open episodes return to that flow as
    well so each normal observation advances the episode in Kafka order.
    """
    if len(candidates)<2:
        return set()
    return {record["batch_index"] for record in rows(conn, """
    WITH batch AS MATERIALIZED (
      SELECT * FROM jsonb_to_recordset(%s) AS source(
         batch_index integer, run_id uuid,event_id text,source_id uuid,profile_id uuid,vehicle_id text,battery_id text,
         event_time timestamptz,source_time_s double precision,payload_sha256 text,raw_payload jsonb,
         voltage_v double precision,temperature_c double precision,current_a double precision,soc_fraction double precision,
         quality_flags jsonb,normalization_version text,model_version_id uuid,input_snapshot jsonb,model_votes jsonb,
         inference_ms numeric,topic text,partition_id integer,broker_offset bigint)
      WHERE NOT EXISTS (
        SELECT 1 FROM episode_state s WHERE s.run_id=source.run_id AND s.vehicle_id=source.vehicle_id
          AND s.battery_id=source.battery_id AND s.open_alert_id IS NOT NULL
      )
    ), registered AS (
      INSERT INTO event_registry(run_id,event_id,source_id,profile_id,vehicle_id,battery_id,event_time,source_time_s,
                                  ingested_at,payload_sha256,raw_payload,processing_status,processed_at)
      SELECT run_id,event_id,source_id,profile_id,vehicle_id,battery_id,event_time,source_time_s,transaction_timestamp(),
             payload_sha256,raw_payload,'PROCESSED',GREATEST(transaction_timestamp(),clock_timestamp())
      FROM batch ORDER BY run_id,event_id ON CONFLICT(run_id,event_id) DO NOTHING RETURNING run_id,event_id
    ), accepted AS MATERIALIZED (
      SELECT b.* FROM batch b JOIN registered r USING(run_id,event_id)
    ), measured AS (
      INSERT INTO telemetry(event_time,run_id,event_id,profile_id,vehicle_id,battery_id,voltage_v,temperature_c,
                            current_a,soc_fraction,quality_flags,normalization_version)
      SELECT event_time,run_id,event_id,profile_id,vehicle_id,battery_id,voltage_v,temperature_c,current_a,
             soc_fraction,quality_flags,normalization_version FROM accepted RETURNING run_id,event_id
    ), assessed AS (
      INSERT INTO prediction(run_id,event_id,profile_id,vehicle_id,battery_id,model_version_id,input_snapshot,
                             processing_status,predicted_label,model_votes,inference_ms,evaluated_at)
      SELECT a.run_id,a.event_id,a.profile_id,a.vehicle_id,a.battery_id,a.model_version_id,a.input_snapshot,
             'SUCCESS','NORMAL',a.model_votes,a.inference_ms,clock_timestamp()
      FROM accepted a JOIN measured USING(run_id,event_id) RETURNING run_id,event_id
    ), observed AS (
      INSERT INTO broker_observation(topic,partition_id,broker_offset,run_id,event_id,outcome)
      SELECT a.topic,a.partition_id,a.broker_offset,a.run_id,a.event_id,'PROCESSED'
      FROM accepted a JOIN assessed USING(run_id,event_id) ON CONFLICT DO NOTHING
    ), advanced AS (
      INSERT INTO episode_state(run_id,vehicle_id,battery_id,last_event_time)
      SELECT run_id,vehicle_id,battery_id,max(event_time)
      FROM accepted GROUP BY run_id,vehicle_id,battery_id ORDER BY run_id,vehicle_id,battery_id
      ON CONFLICT(run_id,vehicle_id,battery_id) DO UPDATE SET
          last_event_time=excluded.last_event_time,anomalous_ids='{}',normal_streak=0
      WHERE episode_state.open_alert_id IS NULL AND (episode_state.last_event_time IS NULL OR
                                                   episode_state.last_event_time<=excluded.last_event_time)
    )
    SELECT batch_index FROM accepted
    """,(j(candidates),))}

