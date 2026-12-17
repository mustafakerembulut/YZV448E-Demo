"""One pump: publishes its readings, obeys commands, and leaves a last will.

    python sensor.py pump-01
"""
import json
import os
import sys
import time

import paho.mqtt.client as mqtt

import config
from simulator import FAULTS, Pump

name = sys.argv[1]
pump = Pump(name)
TELEMETRY, STATUS, CMD = (config.PUMP_TOPIC.format(pump=name, leaf=leaf)
                          for leaf in ("telemetry", "status", "cmd"))


def on_connect(client, userdata, flags, reason_code, properties):
    # Subscribe here, not after connect(): this also runs after every reconnect.
    client.subscribe(CMD, qos=1)
    client.publish(STATUS, "online", qos=1, retain=True)


def on_message(client, userdata, msg):
    command = msg.payload.decode()
    if command == "power_off":
        os._exit(1)                      # die without saying goodbye: the broker sends our last will
    if command in FAULTS:
        pump.fault = command


client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=name)
client.will_set(STATUS, "offline", qos=1, retain=True)
client.on_connect = on_connect
client.on_message = on_message
client.connect(config.HOST, config.PORT, keepalive=10)
client.loop_start()

try:
    while True:
        reading = {"ts": round(time.time(), 3), **pump.read()}
        client.publish(TELEMETRY, json.dumps(reading), qos=0)   # a lost reading is fine, the next is coming
        time.sleep(1 / config.RATE_HZ)
except KeyboardInterrupt:
    # A clean goodbye cancels the last will, so say "offline" ourselves.
    client.publish(STATUS, "offline", qos=1, retain=True).wait_for_publish(1)
    client.disconnect()
