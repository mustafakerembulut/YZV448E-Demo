# MQTT + ML: predictive maintenance on three pumps

Three simulated water pumps publish sensor readings over MQTT. A model service scores every
reading and raises alerts. A new model is deployed to the running service by publishing it as an
MQTT message, with no restart.

![The dashboard after model v2 catches a worn bearing](docs/4-v2-catches-it.png)

## Run it

You need Python 3.10 or newer. The broker is included. After the install, everything works offline.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python run_demo.py
```

The dashboard opens in your browser. Press Ctrl+C in the terminal to stop everything.

`python check.py` runs every step below by itself in about 30 seconds and prints PASS or FAIL for
each one. Stop `run_demo.py` first.

## Walkthrough

1. **Watch the traffic.** Each dot on the dashboard is one real MQTT message. The pumps, the model
   service and the dashboard do not know about each other. They only know the broker.
2. **Press Overheat on pump-01.** Model v1 checks each sensor against a fixed range. The temperature
   leaves its range, so v1 raises an alert. Press Repair.
3. **Press Wear out bearing on pump-02.** Vibration jumps, but this pump runs at a light load, so the
   value is still inside the range that v1 accepts. v1 misses the fault.
4. **Deploy v2.** In a second terminal (activate the same environment first):
   ```bash
   python train.py v2
   ```
   v2 predicts what temperature and vibration should be at the current load. The service swaps to it
   while running and flags pump-02 within two seconds.
5. **Press Cut power on pump-03.** The process dies without saying goodbye. The broker publishes its
   last will, so everyone learns that it is offline. It comes back after 8 seconds.

More to try: press **Crash service** (it comes back and gets v2 from the broker), roll back with
`python train.py v1`, or add a pump with `python sensor.py pump-04`. The model service scores the
new pump at once, because it subscribes with a wildcard.

## How it fits together

```mermaid
flowchart LR
    P["3 pumps<br>sensor.py"] -->|readings| B(["MQTT broker"])
    B -->|readings| M["Model service<br>inference.py"]
    M -->|predictions, alerts| B
    B -->|everything| D["Dashboard<br>in the browser"]
    D -->|commands| B
    B -->|commands| P
    T["train.py"] -->|new model| B
    B -->|new model| M
```

| Topic | Who publishes | QoS | Retained |
|---|---|---|---|
| `factory/line1/<pump>/telemetry` | pump | 0: the next reading is half a second away | no |
| `factory/line1/<pump>/status` | pump, or the broker through the last will | 1 | yes |
| `factory/line1/<pump>/cmd` | dashboard | 1 | no |
| `factory/line1/<pump>/prediction` | model service | 0 | no |
| `factory/line1/<pump>/alert` | model service, only on a change | 1 | yes |
| `ml/pump-anomaly/model` | `train.py` | 1 | yes: this is the model in production |
| `ml/pump-anomaly/status` | model service, or its last will | 1 | yes |

| File | What it does |
|---|---|
| `sensor.py` | One pump: publishes readings, obeys commands, sets a last will |
| `inference.py` | The model service: scores readings, swaps models while it runs |
| `train.py` | Trains and tests v1 and v2, deploys one of them over MQTT |
| `models.py` | The two models as JSON, with checks before a model is accepted |
| `recorder.py` | Saves telemetry to `data/telemetry.csv`, the training data |
| `simulator.py` | The simulated pump, the only fake part |
| `broker.py` | The built-in broker (aMQTT) |
| `dashboard/` | One HTML page that connects to the broker over WebSocket |
| `run_demo.py`, `check.py` | Start everything, test everything |
| `tools/` | Small experiments behind the numbers and lessons below |

## The two models

Both are trained on 6,000 healthy readings that `recorder.py` saved from the live topic. `train.py`
then tests them on 3,000 new simulated readings per row:

| Share of readings flagged | v1 fixed limits | v2 load-aware |
|---|---|---|
| Overheating pump | 100.0% | 100.0% |
| Worn bearing | 21.4% | 100.0% |
| Healthy pump (false alarm) | 0.0% | 0.0% |

v1 is the mean plus or minus 3 standard deviations per sensor. v2 is a linear regression from motor
current to temperature and vibration, with an alarm at 4 standard deviations of its error. The data is
simulated and clean, so real pumps would not give numbers this good.

## How light is MQTT?

`tools/measure_overhead.py` counts every byte on the connection for one 88-byte reading:

| | Total | Added to the reading |
|---|---|---|
| MQTT, QoS 0 | 123 B | 35 B, of which 31 B is the topic name |
| MQTT, QoS 1 | 129 B | 41 B |
| HTTP/1.1 POST | 341 B | 253 B |

This is the best case for HTTP: one open connection and no optional headers. TCP/IP headers are not counted.

## What we learned

- **Keep slow work out of `on_message`.** It blocks the client, including its keep-alive. With a
  12-second prediction and a 5-second keep-alive, the broker declared our service offline in less than
  10 seconds, while it was still working. Use a queue and a worker thread.
  See it yourself: `python tools/slow_callback.py`
- **QoS 1 can deliver twice.** Handlers must cope with that. `inference.py` ignores a model it already runs.
- **Send models as data, never as pickle.** Unpickling runs code chosen by the sender. Here a model is
  JSON, it is checked before the swap, and a broken one never replaces a working one.
- **Test with the broker you will deploy.** aMQTT 0.12.2 sent retained messages to clients that had not
  subscribed to them. Mosquitto did not. `broker.py` contains our fix.
  See it yourself: `python tools/retained_check.py`
- **A clean disconnect cancels the last will.** On Ctrl+C, `sensor.py` publishes "offline" itself.
- **MQTT keeps no history.** The broker stores one retained message per topic. Training data needs a
  recorder, a database or Kafka.

## Use Mosquitto instead

If a broker already listens on ports 1883 (MQTT) and 9001 (WebSocket), `run_demo.py` uses it:

```bash
docker compose -f broker/docker-compose.yml up -d      # or: mosquitto -c broker/mosquitto.conf
python run_demo.py
```

## Before using this for real

- Encrypt with TLS (port 8883) and give every client its own login or certificate.
- Set permissions per topic. Only the trainer may publish to `ml/pump-anomaly/model`.
- For large models, publish the version, a download link and a checksum instead of the weights.
- If one model service is too slow, start several and let them share the topic with the filter
  `$share/models/factory/+/+/telemetry` (a shared subscription, supported by Mosquitto but not by aMQTT).

## If something goes wrong

- **The dashboard says "Not connected":** `run_demo.py` is not running, or it was started again. Use the
  address it prints.
- **A port is taken:** the demo picks free ports by itself and tells `train.py` about them.
- **"The demo is already running":** stop the other one with Ctrl+C.

The dashboard bundles [MQTT.js](https://github.com/mqttjs/MQTT.js) (MIT) and
[IBM Plex](https://github.com/IBM/plex) (OFL). Their licenses are in `dashboard/vendor/`.
