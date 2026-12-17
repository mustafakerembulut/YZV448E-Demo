"""Trains a model on recorded telemetry and deploys it by publishing it over MQTT.

    python train.py v2              train, test and deploy the load-aware model
    python train.py v1              go back to fixed limits
    python train.py v2 --dry-run    train and test only
"""
import csv
import json
import sys
import threading
import time
from pathlib import Path

import numpy as np
import paho.mqtt.client as mqtt
from sklearn.linear_model import LinearRegression

import config
from models import load_model, score
from simulator import LOAD_RANGE, Pump

DATA = Path(__file__).parent / "data" / "telemetry.csv"


def train_limits(data):
    """v1: the normal range of each sensor is its mean plus or minus 3 standard deviations."""
    limits = {}
    for i, sensor in enumerate(config.SENSORS):
        mean, spread = data[:, i].mean(), 3 * data[:, i].std()
        limits[sensor] = [round(float(mean - spread), 2), round(float(mean + spread), 2)]
    return {"version": "v1", "kind": "limits", "limits": limits}


def train_load_aware(data):
    """v2: learn what temperature and vibration should be at a given motor current."""
    current, predicts = data[:, [0]], {}
    for i, sensor in enumerate(config.SENSORS[1:], start=1):
        line = LinearRegression().fit(current, data[:, i])
        error = data[:, i] - line.predict(current)
        predicts[sensor] = {"slope": round(float(line.coef_[0]), 3),
                            "intercept": round(float(line.intercept_), 3),
                            "margin": round(float(4 * error.std()), 3)}
    return {"version": "v2", "kind": "load-aware", "from": "current_a", "predicts": predicts}


def flagged(model, fault, readings=1000):
    """Share of readings the model flags, over all three pumps, with a given fault."""
    hits = 0
    for seed, name in enumerate(LOAD_RANGE):
        pump = Pump(name, seed=100 + seed)
        pump.fault = fault
        for _ in range(20):
            pump.read()                  # let the fault build up first
        hits += sum(score(model, pump.read())[0] > 1 for _ in range(readings))
    return hits / (readings * len(LOAD_RANGE))


def deploy(model, wait=True):
    """Publish the model as a retained message, then wait until the service says it runs it."""
    payload = json.dumps(model)
    load_model(payload)                  # never ship a model the service would reject
    running = threading.Event()

    def on_connect(client, userdata, flags, reason_code, properties):
        client.subscribe(config.MODEL_STATUS, qos=1)

    def on_message(client, userdata, msg):
        if json.loads(msg.payload).get("version") == model["version"]:
            running.set()

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="trainer")
    client.on_connect = on_connect
    client.on_message = on_message
    try:
        client.connect(config.HOST, config.PORT)
    except OSError:
        sys.exit("\nNo broker to deploy to. Start the demo first: python run_demo.py")
    client.loop_start()
    start = time.perf_counter()
    client.publish(config.MODEL, payload, qos=1, retain=True).wait_for_publish(5)
    print(f"\nPublished {model['version']} to {config.MODEL} ({len(payload)} bytes, retained)")
    if not wait:
        pass
    elif running.wait(5):
        print(f"The model service confirmed {model['version']} after {1000 * (time.perf_counter() - start):.0f} ms")
    else:
        print("No model service answered. It will get this model as soon as it connects.")
    client.disconnect()


if __name__ == "__main__":
    wanted = sys.argv[1] if len(sys.argv) > 1 else ""
    if wanted not in ("v1", "v2"):
        sys.exit(__doc__)
    with open(DATA, encoding="utf-8") as file:
        data = np.array([[float(row[s]) for s in config.SENSORS] for row in csv.DictReader(file)])
    v1, v2 = train_limits(data), train_load_aware(data)

    print(f"Trained on {len(data)} normal readings from {config.ALL_TELEMETRY}\n")
    print(f"{'Share of readings flagged':<27}{'v1 fixed limits':>17}{'v2 load-aware':>15}")
    for label, fault in (("Overheating pump", "overheat"), ("Worn bearing", "bearing"),
                         ("Healthy pump (false alarm)", "none")):
        print(f"{label:<27}{flagged(v1, fault):>17.1%}{flagged(v2, fault):>15.1%}")

    if "--dry-run" not in sys.argv:
        deploy(v1 if wanted == "v1" else v2, wait="--no-wait" not in sys.argv)
