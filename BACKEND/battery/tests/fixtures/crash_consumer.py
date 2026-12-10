import os
import sys
from time import monotonic

from confluent_kafka import TopicPartition

from ev_battery.config import cfg
from ev_battery.db import connect
from ev_battery.workers.consumer import Contexts,kafka_consumer,persist_batch

partition,offset=int(sys.argv[1]),int(sys.argv[2])
client=kafka_consumer(sys.argv[3])
client.unsubscribe()
client.assign([TopicPartition(cfg.topic,partition,offset)])
end=monotonic()+12
with connect(autocommit=True) as conn:
    while monotonic()<end:
        msg=client.poll(.5)
        if msg is not None and not msg.error():
            if msg.partition()!=partition or msg.offset()!=offset:
                sys.exit(48)
            persist_batch(conn,[msg],Contexts(),after_db=lambda:os._exit(47))
sys.exit(49)

