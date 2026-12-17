"""Checks that a broker sends retained messages only to clients that subscribed to them.

We ran this on aMQTT as published, on our fixed version in broker.py, and on Mosquitto.

    python tools/retained_check.py          tests aMQTT with and without our fix
    python tools/retained_check.py 1883     tests the broker on that port
"""
import asyncio
import logging
import sys
import threading
import time
from pathlib import Path

import paho.mqtt.client as mqtt

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from run_demo import free_port, is_open  # noqa: E402


def check(port):
    """Client B asks only for b/#. Return the topics it receives that it did not ask for."""
    received = []

    def client(name, topic):
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=name)
        c.on_connect = lambda c, *_: c.subscribe(topic, qos=1)
        c.on_message = lambda c, u, msg: received.append(msg.topic) if name == "B" else None
        c.connect("127.0.0.1", port)
        c.loop_start()
        time.sleep(0.5)
        return c

    a = client("A", "a/#")
    for i in range(3):
        a.publish(f"a/{i}", "only for A", qos=1, retain=True).wait_for_publish(2)
    b = client("B", "b/#")
    for c in (a, b):
        c.disconnect()
        c.loop_stop()
    return sorted(set(received))


def run_broker(broker_class, port):
    """Start a broker in a background thread and wait until it accepts connections."""
    async def main():
        await broker_class({
            "listeners": {"default": {"type": "tcp", "bind": f"127.0.0.1:{port}"}},
            "plugins": {"amqtt.plugins.authentication.AnonymousAuthPlugin": {"allow_anonymous": True}},
        }).start()
        await asyncio.Event().wait()

    threading.Thread(target=asyncio.run, args=(main(),), daemon=True).start()
    while not is_open(port):
        time.sleep(0.1)


def report(name, topics):
    print(f"{name:<28}" + (f"WRONG: B also received {', '.join(topics)}" if topics else "OK: B received nothing extra"))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        report(f"Broker on port {sys.argv[1]}", check(int(sys.argv[1])))
    else:
        from amqtt.broker import Broker

        from broker import DemoBroker
        logging.disable(logging.CRITICAL)
        for name, broker_class in (("aMQTT as published", Broker), ("aMQTT with our fix", DemoBroker)):
            port = free_port()
            run_broker(broker_class, port)
            report(name, check(port))
