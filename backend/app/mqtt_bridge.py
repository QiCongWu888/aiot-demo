"""Optional MQTT bridge (paho-mqtt 2.x).

Disabled by default. When enabled it subscribes to
``aiot/{tenant}/+/telemetry`` and publishes commands to
``aiot/{tenant}/{device}/cmd``. The HTTP simulator covers the same flow without
a broker, so the demo works on a laptop with no Docker.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Callable

from .config import get_settings

log = logging.getLogger("mqtt")

TelemetryHandler = Callable[[str, dict[str, Any]], None]


class MqttBridge:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.client = None
        self.started = False
        self._handler: TelemetryHandler | None = None

    def start(self, handler: TelemetryHandler) -> bool:
        if not self.settings.mqtt_enabled:
            log.info("MQTT disabled (set MQTT_ENABLED=true to enable)")
            return False
        try:
            import paho.mqtt.client as mqtt
        except ImportError:
            log.warning("paho-mqtt is not installed; MQTT bridge disabled")
            return False

        self._handler = handler
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="aiot-backend")
        client.reconnect_delay_set(min_delay=1, max_delay=30)

        def on_connect(client, userdata, flags, reason_code, properties=None):
            if reason_code == 0:
                topic = f"aiot/{self.settings.mqtt_tenant}/+/telemetry"
                client.subscribe(topic, qos=1)
                log.info("MQTT connected, subscribed %s", topic)
            else:
                log.warning("MQTT connect failed: %s", reason_code)

        def on_message(client, userdata, message):
            try:
                parts = message.topic.split("/")
                if len(parts) != 4 or parts[3] != "telemetry":
                    return
                device_id = parts[2]
                payload = json.loads(message.payload.decode("utf-8"))
                if self._handler:
                    self._handler(device_id, payload)
            except Exception:  # noqa: BLE001 - never kill the network loop
                log.exception("bad MQTT message on %s", message.topic)

        client.on_connect = on_connect
        client.on_message = on_message
        try:
            client.connect_async(self.settings.mqtt_host, self.settings.mqtt_port, keepalive=30)
            client.loop_start()
        except Exception:  # noqa: BLE001
            log.exception("MQTT bridge failed to start")
            return False
        self.client = client
        self.started = True
        return True

    def publish_command(self, device_id: str, command: dict[str, Any]) -> bool:
        if not self.started or self.client is None:
            return False
        topic = f"aiot/{self.settings.mqtt_tenant}/{device_id}/cmd"
        payload = json.dumps(command, ensure_ascii=False)
        info = self.client.publish(topic, payload, qos=1, retain=False)
        return info.rc == 0

    def stop(self) -> None:
        if self.client is not None:
            self.client.loop_stop()
            self.client.disconnect()
            self.started = False


bridge = MqttBridge()
