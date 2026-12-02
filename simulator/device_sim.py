"""Simulate an ESP32-S3 device without hardware.

HTTP mode (default) needs only the backend; MQTT mode needs a broker and
paho-mqtt. Examples:

    python simulator/device_sim.py --transport http --once
    python simulator/device_sim.py --transport http --interval 2
    python simulator/device_sim.py --transport mqtt --interval 2
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
import urllib.error
import urllib.request

DEFAULT_URL = "http://127.0.0.1:8000"
DEFAULT_DEVICE = "dev-001"
DEFAULT_KEY = "dev-secret-001"


def post_json(url: str, payload: dict, headers: dict[str, str]) -> dict:
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=body, headers={**headers, "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def get_json(url: str, headers: dict[str, str]) -> list:
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def http_once(args) -> int:
    headers = {"X-Device-Id": args.device, "X-Device-Key": args.key}
    temp = args.temp if args.temp is not None else round(random.uniform(22, 34), 1)
    payload = {
        "ts": int(time.time()),
        "seq": random.randint(1, 9999),
        "temp": temp,
        "hum": round(random.uniform(40, 85), 1),
        "rssi": -58,
        "fw": "1.0.0",
    }
    try:
        result = post_json(f"{args.url}/api/v1/telemetry", payload, headers)
    except urllib.error.URLError as exc:
        print(f"[sim] backend unreachable: {exc}", file=sys.stderr)
        return 2
    print(f"[sim] telemetry -> {result}")
    commands = get_json(f"{args.url}/api/v1/devices/{args.device}/commands?after_id=0", headers)
    print(f"[sim] pending commands: {len(commands)}")
    for command in commands[-3:]:
        print(f"[sim]   {command['id']}: {command['action']}={command['value']} ({command['status']})")
    return 0


def http_loop(args) -> int:
    seq = 0
    while True:
        seq += 1
        headers = {"X-Device-Id": args.device, "X-Device-Key": args.key}
        temp = round(random.uniform(22, 34), 1)
        payload = {
            "ts": int(time.time()), "seq": seq, "temp": temp,
            "hum": round(random.uniform(40, 85), 1), "rssi": -58, "fw": "1.0.0",
        }
        try:
            result = post_json(f"{args.url}/api/v1/telemetry", payload, headers)
            print(f"[sim] seq={seq} temp={temp} alert={result.get('alert')} cmd={result.get('command_id')}")
        except urllib.error.URLError as exc:
            print(f"[sim] retry: {exc}", file=sys.stderr)
        time.sleep(args.interval)


def mqtt_loop(args) -> int:
    try:
        import paho.mqtt.client as mqtt
    except ImportError:
        print("[sim] paho-mqtt not installed", file=sys.stderr)
        return 2

    tenant = args.tenant
    telemetry_topic = f"aiot/{tenant}/{args.device}/telemetry"
    command_topic = f"aiot/{tenant}/{args.device}/cmd"

    def on_connect(client, userdata, flags, reason_code, properties=None):
        print(f"[sim] mqtt connected ({reason_code}), subscribing {command_topic}")
        client.subscribe(command_topic, qos=1)

    def on_message(client, userdata, message):
        print(f"[sim] command received: {message.payload.decode('utf-8')}")

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"sim-{args.device}")
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(args.host, args.port, keepalive=30)
    client.loop_start()
    seq = 0
    try:
        while True:
            seq += 1
            payload = {
                "ts": int(time.time()), "seq": seq, "temp": round(random.uniform(22, 34), 1),
                "hum": round(random.uniform(40, 85), 1), "rssi": -58, "fw": "1.0.0",
            }
            client.publish(telemetry_topic, json.dumps(payload), qos=1)
            print(f"[sim] published {telemetry_topic} seq={seq}")
            time.sleep(args.interval)
    finally:
        client.loop_stop()
        client.disconnect()


def main() -> int:
    parser = argparse.ArgumentParser(description="ESP32-S3 device simulator")
    parser.add_argument("--transport", choices=["http", "mqtt"], default="http")
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--tenant", default="demo")
    parser.add_argument("--device", default=DEFAULT_DEVICE)
    parser.add_argument("--key", default=DEFAULT_KEY)
    parser.add_argument("--interval", type=float, default=3.0)
    parser.add_argument("--temp", type=float, default=None, help="force a temperature for --once")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()

    if args.transport == "mqtt":
        return mqtt_loop(args)
    return http_once(args) if args.once else http_loop(args)


if __name__ == "__main__":
    raise SystemExit(main())
