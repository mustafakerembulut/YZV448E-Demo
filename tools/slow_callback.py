"""Shows why slow inference must not run inside on_message.

A service with a 5-second keep-alive spends 12 seconds in its callback (time.sleep stands in
for a big model). It cannot answer the broker during that time, so the broker gives up on it
and publishes its last will, although the service is still working.

    python run_demo.py               in one terminal
    python tools/slow_callback.py    in another, takes 15 seconds
"""
import sys
import time
from pathlib import Path

import paho.mqtt.client as mqtt

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402

start = time.time()


def say(text):
    print(f"{time.time() - start:5.1f} s  {text}", flush=True)


def slow_model(client, userdata, msg):
    say("service: prediction starts inside on_message")
    time.sleep(12)
    say("service: prediction finished")


service = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="slow-service")
service.will_set("test/slow-service/status", "offline", qos=1)
service.on_connect = lambda client, *_: client.subscribe("test/slow-service/input")
service.on_message = slow_model
service.connect(config.HOST, config.PORT, keepalive=5)
service.loop_start()

watcher = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="watcher")
watcher.on_connect = lambda client, *_: client.subscribe("test/slow-service/status", qos=1)
watcher.on_message = lambda client, userdata, msg: say(f"broker:  the service is {msg.payload.decode()} (last will)")
watcher.connect(config.HOST, config.PORT)
watcher.loop_start()

time.sleep(1)
watcher.publish("test/slow-service/input", "reading")
time.sleep(14)
