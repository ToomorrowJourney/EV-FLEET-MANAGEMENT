from datetime import datetime
import time

from confluent_kafka import Producer, TopicPartition
from confluent_kafka.admin import AdminClient, NewTopic
from confluent_kafka.error import KafkaException, KafkaError

from ..config import cfg, canonical, utcnow


def kafka_config():
    return {"bootstrap.servers": cfg.kafka, "socket.timeout.ms": 6000, "log.connection.close": False}


def ensure_topic():
    admin = AdminClient(kafka_config())
    pending = admin.create_topics([NewTopic(cfg.topic, num_partitions=cfg.partitions, replication_factor=1)],
                                  operation_timeout=8, request_timeout=12)
    try:
        pending[cfg.topic].result()
    except KafkaException as exc:
        if exc.args[0].code() != KafkaError.TOPIC_ALREADY_EXISTS:
            raise
    return admin.list_topics(cfg.topic, timeout=4).topics[cfg.topic].partitions


class Sender:
    def __init__(self):
        self.sender = Producer({**kafka_config(), "enable.idempotence": True, "acks": "all",
                                "linger.ms": 2, "delivery.timeout.ms": 12000})
        self.acked = []
        self.errors = []

    def send(self, ordinal: int, event: dict):
        sent_at = utcnow()
        body = {**event, "sent_at": sent_at}
        key = canonical([event["vehicle_id"], event["battery_id"]]).encode("utf-8")

        def acknowledged(err, msg):
            if err is None:
                self.acked.append((ordinal, event["event_id"], msg.partition(), msg.offset(), sent_at))
            else:
                self.errors.append(str(err))

        value = canonical(body).encode("utf-8")
        while True:
            try:
                self.sender.produce(cfg.topic, key=key, value=value, on_delivery=acknowledged)
                break
            except BufferError:
                self.sender.poll(0.05)
        self.sender.poll(0)

    def drained(self):
        if self.sender.flush(14):
            raise TimeoutError("Kafka delivery confirmation timed out")
        records = self.acked
        self.acked = []
        return records


def ack_batch(conn, run_id, entries):
    if not entries:
        return
    with conn.cursor() as cursor:
        cursor.executemany("""INSERT INTO broker_ack(run_id,ordinal,event_id,partition_id,broker_offset,sent_at)
                             VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT(run_id,ordinal) DO NOTHING""",
                           [(run_id, *entry) for entry in entries])

