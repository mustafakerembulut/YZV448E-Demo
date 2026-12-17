"""The model service: reads telemetry, publishes predictions, swaps models while it runs.

There is no model file on this machine. The current model is a retained message on
the broker, so a new or restarted service receives it the moment it subscribes.
"""
import json
import os
import time
from collections import defaultdict, deque

import paho.mqtt.client as mqtt

import config
from models import load_model, score

ALERT_AFTER = 3          # this many readings in a row must agree before an alert starts or ends

model = None
recent = defaultdict(lambda: deque(maxlen=ALERT_AFTER))
alerting = {}


def log(text):
    print(f"[model service] {text}", flush=True)


def report_status():
    status = {"state": "online", "version": model["version"], "since": round(time.time(), 3)}
    client.publish(config.MODEL_STATUS, json.dumps(status), qos=1, retain=True)


def on_connect(client, userdata, flags, reason_code, properties):
    client.subscribe([(config.MODEL, 1), (config.MODEL_CMD, 1), (config.ALL_TELEMETRY, 0)])
    if model:
        report_status()                  # after a lost connection, replace our last will


def on_model(client, userdata, msg):
    """Check the new model first, then swap it in. A broken one never replaces a working one."""
    global model
    try:
        new = load_model(msg.payload)
    except ValueError as error:
        log(f"rejected a bad model, keeping {model['version'] if model else 'none'} ({error})")
        return
    if new == model:
        return                           # QoS 1 may deliver the same message twice
    old, model = model, new
    log(f"running {model['version']} ({model['kind']}, {len(msg.payload)} bytes)"
        + (f", replaced {old['version']} without a restart" if old else ", received on subscribe"))
    report_status()


def on_telemetry(client, userdata, msg):
    if model is None:
        return
    pump = msg.topic.split("/")[2]
    try:
        reading = json.loads(msg.payload)
        value, reason = score(model, reading)
    except (ValueError, KeyError, TypeError):
        return                           # one bad message must not stop the service
    anomaly = value > 1
    prediction = {"ts": reading.get("ts"), "score": round(value, 2), "anomaly": anomaly,
                  "model": model["version"]}
    client.publish(config.PUMP_TOPIC.format(pump=pump, leaf="prediction"), json.dumps(prediction), qos=0)

    # Alert only when several readings agree, and only when the state changes.
    recent[pump].append(anomaly)
    agreed = len(recent[pump]) == ALERT_AFTER and len(set(recent[pump])) == 1
    if agreed and anomaly != alerting.get(pump):
        alerting[pump] = anomaly
        alert = {"state": "anomaly" if anomaly else "normal", "model": model["version"]}
        if anomaly:
            alert["reason"] = reason
            log(f"ALERT {pump}: {reason}")
        client.publish(config.PUMP_TOPIC.format(pump=pump, leaf="alert"), json.dumps(alert), qos=1, retain=True)


def on_command(client, userdata, msg):
    if msg.payload == b"restart":
        log("stopped (restart requested)")
        os._exit(1)


client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="model-service")
client.will_set(config.MODEL_STATUS, json.dumps({"state": "offline"}), qos=1, retain=True)
client.on_connect = on_connect
client.message_callback_add(config.MODEL, on_model)
client.message_callback_add(config.MODEL_CMD, on_command)
client.message_callback_add(config.ALL_TELEMETRY, on_telemetry)

if __name__ == "__main__":
    client.connect(config.HOST, config.PORT, keepalive=10)
    try:
        client.loop_forever()
    except KeyboardInterrupt:
        client.publish(config.MODEL_STATUS, json.dumps({"state": "offline"}), qos=1, retain=True)
        client.disconnect()
