"""Shared settings: where the broker is and what the topics are called."""
import json
import os
from pathlib import Path

# run_demo.py writes this file only when a standard port is already taken.
PORTS_FILE = Path(__file__).with_name(".ports.json")
_ports = json.loads(PORTS_FILE.read_text()) if PORTS_FILE.exists() else {}

HOST = os.getenv("MQTT_HOST", "127.0.0.1")
PORT = int(os.getenv("MQTT_PORT", _ports.get("mqtt", 1883)))        # 1883 is the standard MQTT port
WS_PORT = int(os.getenv("MQTT_WS_PORT", _ports.get("ws", 9001)))    # MQTT over WebSocket, for the browser
RATE_HZ = float(os.getenv("RATE_HZ", "2"))                          # readings per second, per pump

PUMPS = ["pump-01", "pump-02", "pump-03"]
SENSORS = ["current_a", "temperature_c", "vibration_mm_s"]

# One topic per pump and purpose, for example factory/line1/pump-01/telemetry
PUMP_TOPIC = "factory/line1/{pump}/{leaf}"           # leaf: telemetry, status, cmd, prediction, alert
ALL_TELEMETRY = "factory/+/+/telemetry"              # + matches exactly one level

MODEL = "ml/pump-anomaly/model"                      # retained: the model in production
MODEL_STATUS = "ml/pump-anomaly/status"              # retained: which version the service runs
MODEL_CMD = "ml/pump-anomaly/cmd"
