"""Zigbee2MQTT-adapter voor slimme stekkers, schakelaars en meters."""

from __future__ import annotations

import asyncio
import contextlib
import json
import threading
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from ...adapters.base import Adapter, AdapterSnapshot
from ...core.domain import (
    AssetState,
    Capability,
    CommandAction,
    CommandResult,
    ControlCommand,
    DeviceHealth,
)
from ...core.timeutil import DEFAULT_TZ, UTC
from .mapping import availability_topic, parse_payload, state_topic, switch_on

READ_TIMEOUT_S = 5.0


class Zigbee2MqttAdapter(Adapter):
    type = "zigbee2mqtt"
    meter_priority = 30

    def __init__(self, adapter_config: Any, assets: list[Any], tz: ZoneInfo = DEFAULT_TZ) -> None:
        super().__init__(adapter_config.id, adapter_config, assets, tz)
        opts = self.options
        self.host = str(opts.get("host") or "").strip()
        self.port = self._option_int(opts, "port", 1883)
        self.username = str(opts.get("username") or "")
        self.password = str(opts.get("password") or "")
        self.tls = self._option_bool(opts, "tls", False)
        self.tls_insecure = self._option_bool(opts, "tls_insecure", False)
        self.base_topic = str(opts.get("base_topic") or "zigbee2mqtt").strip().rstrip("/")
        self.friendly_name = str(opts.get("friendly_name") or "").strip()
        asset_options = dict(assets[0].options) if assets else {}
        self.friendly_name = self.friendly_name or str(asset_options.get("friendly_name") or "").strip()
        self.state_topic = str(opts.get("state_topic") or asset_options.get("state_topic") or state_topic(self.base_topic, self.friendly_name))
        self.state_field = str(asset_options.get("state_field") or opts.get("state_field") or "state")
        self.power_field = str(asset_options.get("power_field") or opts.get("power_field") or "power")
        self.energy_field = str(asset_options.get("energy_field") or opts.get("energy_field") or "energy")
        self.voltage_field = str(asset_options.get("voltage_field") or opts.get("voltage_field") or "voltage")
        self.current_field = str(asset_options.get("current_field") or opts.get("current_field") or "current")
        self.stale_after_s = max(30.0, self._option_float(opts, "stale_after_s", 300.0))
        self._client: Any = None
        self._connected = False
        self._available = True
        self._values: dict[str, Any] = {}
        self._last_message: datetime | None = None
        self._lock = threading.Lock()

    async def start(self) -> None:
        if not self.host or not self.friendly_name:
            self._set_health(DeviceHealth.OFFLINE, "Zigbee2MQTT host of friendly name ontbreekt")
            self._warning("Zigbee2MQTT: host en friendly name zijn verplicht")
            return
        try:
            import paho.mqtt.client as mqtt
        except ImportError:  # pragma: no cover
            self._set_health(DeviceHealth.OFFLINE, "paho-mqtt is niet geïnstalleerd")
            return
        client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"kden-z2m-{self.adapter_id.replace(' ', '_')}",
        )
        if self.username:
            client.username_pw_set(self.username, self.password or None)
        if self.tls:
            client.tls_set()
            if self.tls_insecure:
                client.tls_insecure_set(True)
        client.reconnect_delay_set(min_delay=1, max_delay=30)
        client.on_connect = self._on_connect
        client.on_message = self._on_message
        client.on_disconnect = self._on_disconnect
        try:
            client.connect_async(self.host, self.port, keepalive=30)
            client.loop_start()
        except Exception as exc:
            self._set_health(DeviceHealth.OFFLINE, f"MQTT starten mislukt: {exc}")
            self._warning(f"Zigbee2MQTT {self.adapter_id}: {exc}")
            return
        self._client = client
        self._set_health(DeviceHealth.UNKNOWN, "wacht op Zigbee2MQTT-status")

    async def stop(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            with contextlib.suppress(Exception):
                client.disconnect()
                client.loop_stop()
        self._connected = False
        self._set_health(DeviceHealth.OFFLINE, "gestopt")

    def _on_connect(self, client: Any, userdata: Any, flags: Any, reason_code: Any, properties: Any = None) -> None:
        self._connected = True
        with contextlib.suppress(Exception):
            client.subscribe([(self.state_topic, 1), (availability_topic(self.base_topic, self.friendly_name), 1), (f"{self.base_topic}/bridge/state", 1)])

    def _on_disconnect(self, *args: Any) -> None:
        self._connected = False

    def _on_message(self, client: Any, userdata: Any, message: Any) -> None:
        topic = str(message.topic)
        if topic == f"{self.base_topic}/bridge/state":
            online = str(message.payload.decode("utf-8", errors="replace")).strip().lower() == "online"
            self._available = online
            return
        if topic == availability_topic(self.base_topic, self.friendly_name):
            self._available = str(message.payload.decode("utf-8", errors="replace")).strip().lower() == "online"
            return
        if topic != self.state_topic:
            return
        payload = parse_payload(message.payload)
        if not payload:
            return
        with self._lock:
            self._values = payload
            self._last_message = datetime.now(UTC)
        self._set_health(DeviceHealth.ONLINE, "Zigbee2MQTT online")

    async def read(self) -> AdapterSnapshot:
        now = datetime.now(UTC)
        with self._lock:
            values = dict(self._values)
            last_message = self._last_message
        online = self._connected and last_message is not None and (now - last_message).total_seconds() <= self.stale_after_s
        if not self._available:
            online = False
        warnings: list[str] = []
        if not online:
            warnings.append("Zigbee2MQTT-status is verouderd of offline")
        states: list[AssetState] = []
        power = _number(values, self.power_field)
        energy = _number(values, self.energy_field)
        switch = switch_on(values, self.state_field)
        for asset in self.assets:
            states.append(
                self._state(
                    asset,
                    power_w=max(0.0, power or 0.0),
                    energy_kwh=energy,
                    current_a=_number(values, self.current_field),
                    phases=1,
                    online=online,
                    health=DeviceHealth.ONLINE if online else DeviceHealth.OFFLINE,
                    detail="Zigbee2MQTT" if online else "Zigbee2MQTT offline",
                    extra={
                        "values": values,
                        "switch_on": switch,
                        "friendly_name": self.friendly_name,
                        "state_topic": self.state_topic,
                    },
                )
            )
        return self._snapshot(states, None, warnings)

    async def apply(self, command: ControlCommand) -> CommandResult:
        try:
            if self.safe_mode:
                return self._failure(command, "Veilige modus: Zigbee2MQTT-schakelacties zijn geblokkeerd")
            if command.action is not CommandAction.SET_ON_OFF:
                return self._failure(command, f"Zigbee2MQTT ondersteunt {command.action.value!r} niet")
            asset = self.asset(command.asset_id)
            if asset is None or Capability.SET_ON_OFF not in self.capabilities(command.asset_id):
                return self._failure(command, "Dit Zigbee2MQTT-apparaat is niet schakelbaar")
            if not self._connected or self._client is None:
                return self._failure(command, "Zigbee2MQTT is niet verbonden")
            desired = "ON" if float(command.value or 0.0) >= 0.5 else "OFF"
            payload = json.dumps({self.state_field: desired})
            result = self._client.publish(self.state_topic, payload, qos=1, retain=False)
            if getattr(result, "rc", 0) != 0:
                return self._failure(command, "MQTT-publicatie van schakelcommando mislukt")
            for _ in range(20):
                await asyncio.sleep(0.25)
                with self._lock:
                    current = switch_on(self._values, self.state_field)
                if current == (desired == "ON"):
                    return self._result(command, ok=True, applied=True, message=f"Zigbee2MQTT {desired}")
            return self._failure(command, "Zigbee2MQTT bevestigde de schakelactie niet binnen 5 seconden")
        except Exception as exc:
            return self._failure(command, f"Zigbee2MQTT schakelen mislukt: {exc}")

    def capabilities(self, asset_id: str) -> set[Capability]:
        caps = super().capabilities(asset_id)
        if not self._connected:
            caps.discard(Capability.SET_ON_OFF)
        return caps

    def diagnostics(self) -> dict[str, Any]:
        base = super().diagnostics()
        with self._lock:
            values = dict(self._values)
        base.update(
            {
                "connected": self._connected,
                "available": self._available,
                "friendly_name": self.friendly_name,
                "state_topic": self.state_topic,
                "values": values,
            }
        )
        return base


def _number(values: dict[str, Any], key: str) -> float | None:
    try:
        value = values.get(key)
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


__all__ = ["Zigbee2MqttAdapter"]
