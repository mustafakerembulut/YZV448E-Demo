"""Starts the whole demo: broker, three pumps, model service and dashboard.

    python run_demo.py                 the dashboard opens in your browser
    python run_demo.py --no-browser    do not open a browser window

Press Ctrl+C to stop everything.
"""
import functools
import http.server
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import config

HERE = Path(__file__).parent
RESTART_AFTER = {"sensor.py": 8, "inference.py": 2}      # seconds a crashed part stays down


def is_open(port):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((config.HOST, port)) == 0


def free_port():
    with socket.socket() as s:
        s.bind((config.HOST, 0))
        return s.getsockname()[1]


def start(*command):
    return subprocess.Popen([sys.executable, *command], cwd=HERE, env={**os.environ, "PYTHONUNBUFFERED": "1"})


def start_broker():
    """Use a broker that is already running, or start the built-in one."""
    taken = [is_open(config.PORT), is_open(config.WS_PORT)]
    if all(taken):
        print(f"Using the broker that already runs on {config.HOST}:{config.PORT}")
        return None
    if any(taken):                       # for example a Mosquitto service without WebSockets
        config.PORT, config.WS_PORT = free_port(), free_port()
        config.PORTS_FILE.write_text(json.dumps({"mqtt": config.PORT, "ws": config.WS_PORT}))
        print("A standard port is taken by another program, so this demo uses its own.")
    broker = start("broker.py")
    for _ in range(150):
        if is_open(config.PORT) and is_open(config.WS_PORT):
            print(f"Broker ready on {config.HOST}:{config.PORT}", flush=True)
            return broker
        time.sleep(0.1)
    broker.terminate()
    sys.exit("The broker did not start. Did you run: pip install -r requirements.txt ?")


def serve_dashboard():
    """Serve the dashboard folder on port 8000, or on any free port if 8000 is taken."""
    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass                         # keep the terminal readable

    port = free_port() if is_open(8000) else 8000
    handler = functools.partial(Handler, directory=str(HERE / "dashboard"))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{port}/?ws={config.WS_PORT}"


def supervise(services, stop):
    """Restart any part that crashes, the way systemd or Kubernetes would."""
    down_since = {}
    while not stop.wait(0.2):
        for command, process in list(services.items()):
            if process.poll() is None:
                continue
            if command not in down_since:
                down_since[command] = time.time()
                print(f"[supervisor] {' '.join(command)} went down", flush=True)
            elif time.time() - down_since[command] > RESTART_AFTER[command[0]]:
                services[command] = start(*command)
                del down_since[command]
                print(f"[supervisor] {' '.join(command)} started again", flush=True)


def main(stop=None, ready=None, browser=True):
    try:
        lock = socket.create_server(("127.0.0.1", 47883))    # held until this program ends
    except OSError:
        sys.exit("The demo is already running in another terminal. Stop it there first with Ctrl+C.")
    if config.PORTS_FILE.exists():       # left behind by a run that was killed
        config.PORTS_FILE.unlink()
        config.PORT, config.WS_PORT = 1883, 9001
    broker, services = start_broker(), {}
    try:
        print("Training and publishing model v1", flush=True)
        subprocess.run([sys.executable, "train.py", "v1", "--no-wait"], cwd=HERE, check=True,
                       stdout=subprocess.DEVNULL)
        services[("inference.py",)] = start("inference.py")
        for pump in config.PUMPS:
            services[("sensor.py", pump)] = start("sensor.py", pump)
        url = serve_dashboard()
        print(f"Dashboard ready on {url}\nPress Ctrl+C to stop everything\n", flush=True)
        if browser:
            webbrowser.open(url)
        if ready:
            ready.set()
        supervise(services, stop or threading.Event())
    except KeyboardInterrupt:
        print("\nStopping")
    finally:
        for process in services.values():
            process.terminate()
        for process in services.values():
            process.wait(5)
        if broker:
            broker.terminate()
            broker.wait(5)
        config.PORTS_FILE.unlink(missing_ok=True)
        lock.close()


if __name__ == "__main__":
    for name in ("SIGTERM", "SIGHUP"):   # a closed terminal window also stops everything cleanly
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: sys.exit())
    main(browser="--no-browser" not in sys.argv)
