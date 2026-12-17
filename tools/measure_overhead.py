"""Counts the bytes it takes to deliver one pump reading: MQTT against HTTP.

A small proxy sits between client and server and counts every byte both ways
(application bytes, without TCP/IP headers). Each client keeps one connection
open for all messages and sends no optional headers, which is the best case for HTTP.

    python run_demo.py                  in one terminal
    python tools/measure_overhead.py    in another
"""
import http.client
import http.server
import json
import socket
import sys
import threading
import time
from pathlib import Path

import paho.mqtt.client as mqtt

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402

MESSAGES = 500
READING = json.dumps({"ts": 1766000000.123, "current_a": 6.42, "temperature_c": 44.1,
                      "vibration_mm_s": 1.98}).encode()


class CountingProxy:
    """Forwards one connection to the target and counts the bytes in both directions."""

    def __init__(self, target_port):
        self.bytes = 0
        self.target_port = target_port
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        client, _ = self.listener.accept()
        server = socket.create_connection((config.HOST, self.target_port))
        for source, sink in ((client, server), (server, client)):
            threading.Thread(target=self.forward, args=(source, sink), daemon=True).start()

    def forward(self, source, sink):
        while data := source.recv(65536):
            self.bytes += len(data)
            sink.sendall(data)


def measure_mqtt(qos):
    proxy = CountingProxy(config.PORT)
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"bench-{qos}")
    client.connect("127.0.0.1", proxy.port, keepalive=600)
    client.loop_start()
    while not client.is_connected():
        time.sleep(0.01)
    time.sleep(0.3)
    before = proxy.bytes                 # leave out the connection setup
    topic = "testing/line1/pump-01/telemetry"    # same length as the real topic
    for _ in range(MESSAGES):
        client.publish(topic, READING, qos=qos).wait_for_publish()
    time.sleep(0.5)
    used = proxy.bytes - before
    client.disconnect()
    return used / MESSAGES


def measure_http():
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"    # keep the connection open

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer((config.HOST, 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    proxy = CountingProxy(server.server_port)
    client = http.client.HTTPConnection("127.0.0.1", proxy.port)
    for _ in range(MESSAGES):
        client.request("POST", "/factory/line1/pump-01/telemetry", READING, {"Content-Type": "application/json"})
        client.getresponse().read()
    return proxy.bytes / MESSAGES


if __name__ == "__main__":
    try:
        socket.create_connection((config.HOST, config.PORT), 1).close()
    except OSError:
        sys.exit("No broker found. Start the demo first: python run_demo.py")
    print(f"Payload: {len(READING)} bytes, {MESSAGES} messages each\n")
    print(f"{'':<24}{'per reading':>12}{'added':>10}")
    for label, total in (("MQTT, QoS 0", measure_mqtt(0)), ("MQTT, QoS 1", measure_mqtt(1)),
                         ("HTTP/1.1 POST", measure_http())):
        print(f"{label:<24}{total:>8.0f} B  {total - len(READING):>6.0f} B")
