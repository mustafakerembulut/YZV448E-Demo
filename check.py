"""Runs every step of the demo by itself and reports what works. Takes about 30 seconds.

Use it on the laptop you will present from. Stop run_demo.py first.

    python check.py
"""
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import paho.mqtt.client as mqtt

import config
import run_demo

HERE = Path(__file__).parent
latest, news, failures = {}, threading.Condition(), 0


def on_connect(client, userdata, flags, reason_code, properties):
    client.subscribe([("factory/#", 1), ("ml/#", 1)])


def on_message(client, userdata, msg):
    with news:
        latest[msg.topic] = msg.payload.decode()
        news.notify_all()


def topic(pump, leaf):
    return config.PUMP_TOPIC.format(pump=pump, leaf=leaf)


def get(name):
    """Latest JSON message on a topic, or an empty dict."""
    return json.loads(latest.get(name, "{}"))


def step(text, condition, timeout=10, expect=True):
    """Wait until the condition is true. With expect=False, check that it stays false."""
    global failures
    start = time.perf_counter()
    with news:
        happened = news.wait_for(condition, timeout)
    passed = happened == expect
    failures += not passed
    print(f"{'PASS' if passed else 'FAIL'}  {text:<60}{time.perf_counter() - start:6.2f} s", flush=True)


def main():
    stop, ready = threading.Event(), threading.Event()
    demo = threading.Thread(target=run_demo.main, kwargs={"stop": stop, "ready": ready, "browser": False})
    demo.start()
    while not ready.wait(0.2):
        if not demo.is_alive():
            sys.exit("The demo could not start. If it is already running, stop it first with Ctrl+C.")
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="check")
    client.on_connect = on_connect
    client.on_message = on_message
    try:
        client.connect(config.HOST, config.PORT)
        client.loop_start()
        run_steps(client)
    finally:
        client.disconnect()
        stop.set()
        demo.join(20)


def run_steps(client):
    def command(pump, text):
        client.publish(topic(pump, "cmd"), text, qos=1)

    def alert(pump):
        return get(topic(pump, "alert")).get("state")

    step("all three pumps are online and publishing",
         lambda: all(latest.get(topic(p, "status")) == "online" and topic(p, "telemetry") in latest
                     for p in config.PUMPS), 20)
    step("the model service runs v1 and publishes predictions",
         lambda: get(config.MODEL_STATUS).get("version") == "v1" and topic("pump-01", "prediction") in latest)

    command("pump-01", "overheat")
    step("pump-01 overheats: v1 raises an alert", lambda: alert("pump-01") == "anomaly")
    command("pump-01", "none")
    step("pump-01 is repaired: the alert clears", lambda: alert("pump-01") == "normal")

    command("pump-02", "bearing")
    step("pump-02 has a worn bearing: v1 misses it, as expected",
         lambda: alert("pump-02") == "anomaly", 6, expect=False)
    client.publish(config.MODEL, "not a model", qos=1)
    step("a broken model is rejected, v1 keeps running",
         lambda: get(config.MODEL_STATUS).get("version") != "v1", 2, expect=False)
    subprocess.run([sys.executable, "train.py", "v2"], cwd=HERE, stdout=subprocess.DEVNULL, check=True)
    step("v2 is deployed without a restart", lambda: get(config.MODEL_STATUS).get("version") == "v2")
    step("v2 catches the worn bearing on pump-02", lambda: alert("pump-02") == "anomaly")

    client.publish(config.MODEL_CMD, "restart", qos=1)
    step("the model service crashes: its last will says offline",
         lambda: get(config.MODEL_STATUS).get("state") == "offline")
    step("it restarts and gets v2 back from the broker",
         lambda: get(config.MODEL_STATUS).get("version") == "v2")

    command("pump-03", "power_off")
    step("pump-03 loses power: its last will says offline",
         lambda: latest.get(topic("pump-03", "status")) == "offline")
    step("pump-03 comes back online by itself",
         lambda: latest.get(topic("pump-03", "status")) == "online", 20)


if __name__ == "__main__":
    main()
    print(f"\n{failures} step(s) failed." if failures else "\nEverything works. You are ready to present.")
    sys.exit(1 if failures else 0)
