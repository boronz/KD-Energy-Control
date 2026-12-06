"""MQTT-export met Home Assistant Discovery.

De export is opzettelijk losgekoppeld van de adapters: de runtime levert een
kleine, read-only payload en deze module publiceert die. Home Assistant maakt
de entiteiten automatisch aan via retained discovery-topics.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any

from ..config import MqttConfig
from ..core.timeutil import UTC

logger = logging.getLogger(__name__)


def _slug(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", value.strip()).strip("_").lower()
    return cleaned or "ev"


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


class MqttExporter:
    """Publiceert EV-sensoren naar Home Assistant via MQTT Discovery."""

    def __init__(
        self,
        config: MqttConfig,
        payload_fn: Callable[[], dict[str, Any]],
        *,
        asset_id: str = "ev_charger",
        asset_name: str = "EV-laadpaal",
        version: str = "",
    ) -> None:
        self.config = config
        self.payload_fn = payload_fn
        self.asset_id = asset_id
        self.asset_name = asset_name
        self.version = version
        self._client: Any = None
        self._task: asyncio.Task[None] | None = None
        self._stop = asyncio.Event()
        self._connected = False
        self._last_publish: datetime | None = None
        self._last_error = ""
        self._published_discovery = False

    @property
    def node_id(self) -> str:
        return f"kden_ev_{_slug(self.asset_id)}"

    @property
    def state_topic(self) -> str:
        return f"{self.config.topic_prefix}/ev/{_slug(self.asset_id)}/state"

    @property
    def status_topic(self) -> str:
        return f"{self.config.topic_prefix}/status"

    def status(self) -> dict[str, Any]:
        return {
            "enabled": self.config.enabled,
            "connected": self._connected,
            "broker": f"{self.config.host}:{self.config.port}" if self.config.host else "",
            "last_publish": self._last_publish.isoformat() if self._last_publish else None,
            "last_error": self._last_error,
        }

    # ------------------------------------------------------------------
    # Levenscyclus
    # ------------------------------------------------------------------
    async def start(self) -> None:
        if not self.config.enabled or not self.config.host:
            return
        if self._task is not None and not self._task.done():
            return
        try:
            import paho.mqtt.client as mqtt
        except ImportError:  # pragma: no cover
            self._last_error = "paho-mqtt is niet geïnstalleerd"
            logger.warning(self._last_error)
            return
        client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"kden-{_slug(self.config.device_name)}-{_slug(self.asset_id)}",
        )
        if self.config.username:
            client.username_pw_set(self.config.username, self.config.password or None)
        if self.config.tls:
            client.tls_set()
            if self.config.tls_insecure:
                client.tls_insecure_set(True)
        client.reconnect_delay_set(min_delay=1, max_delay=30)
        client.will_set(self.status_topic, "offline", qos=1, retain=True)
        try:
            client.connect_async(self.config.host, self.config.port, keepalive=30)
            client.loop_start()
        except Exception as exc:
            self._last_error = f"MQTT starten mislukt: {exc}"
            logger.warning(self._last_error)
            return
        self._client = client
        self._stop.clear()
        self._published_discovery = False
        self._task = asyncio.create_task(self._loop(), name="hems-mqtt")
        self._last_error = ""

    async def stop(self) -> None:
        self._stop.set()
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await asyncio.gather(task, return_exceptions=True)
        client, self._client = self._client, None
        if client is not None:
            with contextlib.suppress(Exception):
                if self._connected:
                    client.publish(self.status_topic, "offline", qos=1, retain=True)
                client.disconnect()
                client.loop_stop()
        self._connected = False

    async def apply_config(self, config: MqttConfig) -> None:
        if config == self.config:
            return
        self.config = config
        await self.stop()
        if config.enabled:
            await self.start()

    async def _loop(self) -> None:
        while not self._stop.is_set():
            client = self._client
            connected = bool(client is not None and client.is_connected())
            self._connected = connected
            if not connected:
                self._published_discovery = False
                await asyncio.sleep(1.0)
                continue
            if not self._published_discovery:
                self._publish_status("online")
                self._publish_discovery()
                self._published_discovery = True
            try:
                payload = self.payload_fn()
                if client.publish(self.state_topic, _json(payload), qos=1, retain=True).rc != 0:
                    self._last_error = "MQTT-publicatie geweigerd"
                else:
                    self._last_error = ""
                    self._last_publish = datetime.now(UTC)
            except Exception as exc:
                self._last_error = f"MQTT-payload mislukt: {exc}"
                logger.warning(self._last_error, exc_info=True)
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stop.wait(), timeout=max(2, self.config.interval_s))

    def _publish_status(self, payload: str) -> None:
        client = self._client
        if client is not None:
            client.publish(self.status_topic, payload, qos=1, retain=True)

    def _publish_discovery(self) -> None:
        client = self._client
        if client is None:
            return
        node = self.node_id
        device = {
            "identifiers": [node],
            "name": self.asset_name,
            "manufacturer": "KD Energy Control",
            "model": "HEMS EV-export",
            "sw_version": self.version,
        }
        availability = {
            "availability_topic": self.status_topic,
            "payload_available": "online",
            "payload_not_available": "offline",
        }
        for object_id, spec in self._entity_specs().items():
            config = {
                "name": spec["name"],
                "unique_id": f"{node}_{object_id}",
                "object_id": f"{node}_{object_id}",
                "state_topic": self.state_topic,
                "value_template": spec["value_template"],
                **availability,
                "device": device,
            }
            for key in ("device_class", "unit_of_measurement", "state_class", "icon", "entity_category", "expire_after", "payload_on", "payload_off"):
                if spec.get(key) is not None:
                    config[key] = spec[key]
            topic = f"{self.config.discovery_prefix}/{'binary_sensor' if spec.get('binary') else 'sensor'}/{node}/{object_id}/config"
            client.publish(topic, _json(config), qos=1, retain=True)

    @staticmethod
    def _entity_specs() -> dict[str, dict[str, Any]]:
        return {
            "power": {
                "name": "EV-laadvermogen",
                "value_template": "{{ value_json.power_w | float(0) | round(0) }}",
                "device_class": "power",
                "unit_of_measurement": "W",
                "state_class": "measurement",
                "icon": "mdi:ev-station",
                "expire_after": 120,
            },
            "energy_total": {
                "name": "EV-energie totaal",
                "value_template": "{{ value_json.energy_total_kwh | float(0) | round(3) }}",
                "device_class": "energy",
                "unit_of_measurement": "kWh",
                "state_class": "total_increasing",
                "icon": "mdi:counter",
            },
            "energy_today": {
                "name": "EV-energie vandaag",
                "value_template": "{{ value_json.energy_today_kwh | float(0) | round(3) }}",
                "device_class": "energy",
                "unit_of_measurement": "kWh",
                "state_class": "total_increasing",
                "icon": "mdi:calendar-today",
            },
            "session_energy": {
                "name": "EV-sessie-energie",
                "value_template": "{{ value_json.session_energy_kwh | float(0) | round(3) }}",
                "device_class": "energy",
                "unit_of_measurement": "kWh",
                "state_class": "measurement",
                "icon": "mdi:battery-charging",
            },
            "session_cost": {
                "name": "EV-sessiekosten",
                "value_template": "{{ value_json.session_cost_eur | float(0) | round(2) }}",
                "device_class": "monetary",
                "unit_of_measurement": "EUR",
                "state_class": "measurement",
                "icon": "mdi:currency-eur",
            },
            "soc": {
                "name": "EV-SOC",
                "value_template": "{{ value_json.soc_pct | float(0) | round(0) }}",
                "device_class": "battery",
                "unit_of_measurement": "%",
                "state_class": "measurement",
                "icon": "mdi:battery",
                "expire_after": 900,
            },
            "charging": {
                "name": "EV laadt",
                "value_template": "{{ 'ON' if value_json.charging else 'OFF' }}",
                "device_class": "power",
                "payload_on": "ON",
                "payload_off": "OFF",
                "binary": True,
                "icon": "mdi:ev-plug-ccs2",
                "expire_after": 120,
            },
            "status": {
                "name": "EV-status",
                "value_template": "{{ value_json.status }}",
                "icon": "mdi:information-outline",
                "entity_category": "diagnostic",
            },
        }

    @staticmethod
    async def test_connection(config: MqttConfig) -> dict[str, Any]:
        """Test synchroon in een thread; nooit vanuit de event-loop blokkeren."""
        return await asyncio.to_thread(_test_connection_sync, config)


def _test_connection_sync(config: MqttConfig) -> dict[str, Any]:
    try:
        import paho.mqtt.client as mqtt
    except ImportError:
        return {"ok": False, "message": "paho-mqtt is niet geïnstalleerd"}
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"kden-test-{int(time.time())}")
    if config.username:
        client.username_pw_set(config.username, config.password or None)
    if config.tls:
        client.tls_set()
        if config.tls_insecure:
            client.tls_insecure_set(True)
    try:
        client.connect(config.host, config.port, keepalive=10)
        client.loop_start()
        for _ in range(20):
            if client.is_connected():
                client.publish(
                    f"{config.topic_prefix}/test",
                    _json({"ok": True, "source": "kd-energy-control"}),
                    qos=0,
                    retain=False,
                )
                return {"ok": True, "message": f"Verbonden met {config.host}:{config.port}"}
            time.sleep(0.1)
        return {"ok": False, "message": "MQTT-broker bereikbaar, maar verbinding kwam niet tot stand"}
    except Exception as exc:
        return {"ok": False, "message": f"MQTT-verbinding mislukt: {exc}"}
    finally:
        with contextlib.suppress(Exception):
            client.disconnect()
            client.loop_stop()


__all__ = ["MqttExporter"]
