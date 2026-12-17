"""Saves telemetry to a CSV file. This is how data/telemetry.csv, the training data, was made.

It subscribes to the same topic as the model service, so the model is trained on
exactly the kind of message it will see in production.

    python recorder.py 6000
"""
import csv
import json
import sys
import threading
from pathlib import Path

import paho.mqtt.client as mqtt

import config

FILE = Path(__file__).parent / "data" / "telemetry.csv"
wanted = int(sys.argv[1]) if len(sys.argv) > 1 else 6000
rows, done = [], threading.Event()


def on_connect(client, userdata, flags, reason_code, properties):
    client.subscribe(config.ALL_TELEMETRY, qos=0)


def on_message(client, userdata, msg):
    reading = json.loads(msg.payload)
    rows.append([msg.topic.split("/")[2]] + [reading[s] for s in config.SENSORS])
    if len(rows) >= wanted:
        done.set()


client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="recorder")
client.on_connect = on_connect
client.on_message = on_message
client.connect(config.HOST, config.PORT)
client.loop_start()
done.wait()
client.disconnect()

with open(FILE, "w", newline="", encoding="utf-8") as file:
    writer = csv.writer(file)
    writer.writerow(["pump"] + config.SENSORS)
    writer.writerows(rows[:wanted])
print(f"Saved {wanted} readings to {FILE}")
