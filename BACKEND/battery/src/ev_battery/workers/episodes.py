from uuid import uuid4

from ..db import j, one


def episode(conn, event, run, prediction, label, config):
    group = (run["run_id"], event["vehicle_id"], event["battery_id"])
    if label == "NORMAL":
        no_open_alert = one(conn, """INSERT INTO episode_state(run_id,vehicle_id,battery_id,last_event_time)
                            VALUES (%s,%s,%s,%s)
                            ON CONFLICT(run_id,vehicle_id,battery_id) DO UPDATE
                            SET last_event_time=excluded.last_event_time,anomalous_ids='{}',normal_streak=0
                            WHERE episode_state.open_alert_id IS NULL AND (episode_state.last_event_time IS NULL
                                  OR episode_state.last_event_time<=excluded.last_event_time) RETURNING 1""",
                            (*group,event["event_time"]))
        if no_open_alert:
            return
    conn.execute("""INSERT INTO episode_state(run_id,vehicle_id,battery_id)
                    VALUES (%s,%s,%s) ON CONFLICT DO NOTHING""", group)
    state = one(conn, """SELECT * FROM episode_state WHERE run_id=%s AND vehicle_id=%s AND battery_id=%s
                        FOR UPDATE""", group)
    previous = state["last_event_time"]
    event_at = event["event_time"]
    if previous and previous > event_at:
        return
    alert_id = state["open_alert_id"]
    recent, normal = state["anomalous_ids"], state["normal_streak"]
    details = (run["run_id"], run["profile_id"], event["vehicle_id"], event["battery_id"])
    at = prediction["evaluated_at"] if prediction else None
    if label == "ANOMALOUS":
        normal = 0
        pred_id = prediction["prediction_id"]
        if alert_id:
            conn.execute("UPDATE alert SET last_seen_at=GREATEST(last_seen_at,%s) WHERE alert_id=%s", (at, alert_id))
            link_evidence(conn, alert_id, [pred_id], details)
        else:
            recent.append(pred_id)
            if len(recent) >= config["consecutive_anomalous"]:
                alert_id = one(conn, """INSERT INTO alert(run_id,profile_id,vehicle_id,battery_id,policy_version_id,
                               alert_code,severity,opened_at,last_seen_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                               RETURNING alert_id""",
                               (*details, run["policy_version_id"], config["alert_code"], config["severity"], at, at))["alert_id"]
                link_evidence(conn, alert_id, recent, details)
                delivery = uuid4()
                payload = {key: event[key] for key in ("run_id", "vehicle_id", "battery_id", "profile_id", "event_time",
                                                       "source_type", "is_replay")}
                payload.update(schema_version="1", delivery_id=delivery, alert_id=alert_id, prediction_id=pred_id,
                               predicted_label=label, severity=config["severity"], opened_at=at, evaluated_at=at,
                               model_version_id=run["model_version_id"], policy_version_id=run["policy_version_id"],
                               evidence={"event_id": event["event_id"], "source_sample_id": event["source_sample_id"]})
                conn.execute("""INSERT INTO delivery_outbox(delivery_id,alert_id,destination,payload)
                                VALUES (%s,%s,%s,%s)""", (delivery, alert_id, config["destination"], j(payload)))
                recent = []
    else:
        recent = []
        normal = normal + 1 if alert_id and label == "NORMAL" else 0
        if alert_id and normal >= config["consecutive_normal_to_resolve"]:
            conn.execute("""UPDATE alert SET technical_status='RESOLVED',resolved_at=GREATEST(last_seen_at,%s)
                            WHERE alert_id=%s""", (at, alert_id))
            alert_id, normal = None, 0
    conn.execute("""UPDATE episode_state SET anomalous_ids=%s,normal_streak=%s,open_alert_id=%s,last_event_time=%s
                    WHERE run_id=%s AND vehicle_id=%s AND battery_id=%s""", (recent, normal, alert_id, event_at, *group))


def link_evidence(conn, alert_id, prediction_ids, context):
    with conn.cursor() as cursor:
        cursor.executemany("""INSERT INTO alert_evidence(alert_id,prediction_id,run_id,profile_id,vehicle_id,battery_id)
                              VALUES (%s,%s,%s,%s,%s,%s)""",
                           [(alert_id, pred_id, *context) for pred_id in prediction_ids])

