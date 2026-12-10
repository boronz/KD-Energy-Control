"""Zigbee2MQTT-plugin voor slimme stekkers, schakelaars en energiemeters."""

from __future__ import annotations

import asyncio
import contextlib
import time
from typing import Any
from zoneinfo import ZoneInfo

from ...adapters.base import Adapter
from ...config import HemsConfig
from ...core.domain import AssetConfig, AssetKind, AssetLimits, Capability, CommandAction
from ...core.timeutil import DEFAULT_TZ
from ..contract import DeviceCategory, DevicePlugin, PluginCommandContract, PluginManifest
from .adapter import Zigbee2MqttAdapter
from .mapping import parse_payload, state_topic, switch_on

ROLE_OPTIONS = [
    {"id": "plug", "label": "Slimme stekker (meten + schakelen)"},
    {"id": "switch", "label": "Schakelaar (schakelen)"},
    {"id": "meter", "label": "Energiemeter (alleen meten)"},
]


class Zigbee2MqttPlugin(DevicePlugin):
    manifest = PluginManifest(
        id="zigbee2mqtt",
        name="Zigbee2MQTT",
        vendor="Zigbee2MQTT",
        version="1.0.0",
        description=(
            "Slimme stekkers, schakelaars en energiemeters via Zigbee2MQTT. "
            "Leest state/power/energy en kan schakelaars aan- en uitzetten."
        ),
        kinds=(AssetKind.SMART_PLUG,),
        categories=(DeviceCategory.SMART_PLUG,),
        models=[{"id": "zigbee2mqtt", "label": "Zigbee2MQTT-apparaat"}],
        transports=[{"id": "mqtt", "label": "MQTT-broker", "default_port": 1883}],
        capabilities=(
            Capability.MEASURE_POWER,
            Capability.MEASURE_ENERGY,
            Capability.SET_ON_OFF,
        ),
        commands=(PluginCommandContract(action=CommandAction.SET_ON_OFF),),
        discovery=False,
        setup={"skip_model": True},
        docs_url="https://github.com/boronz/KD-Energy-Control/blob/main/docs/PLUGINS.md",
        option_schema={
            "host": {"type": "string", "label": "MQTT-host", "required": True},
            "port": {"type": "integer", "label": "MQTT-poort", "default": 1883},
            "username": {"type": "string", "label": "MQTT-gebruiker"},
            "password": {"type": "string", "label": "MQTT-wachtwoord", "secret": True},
            "tls": {"type": "boolean", "label": "TLS", "default": False},
            "tls_insecure": {"type": "boolean", "label": "TLS niet valideren", "default": False},
            "base_topic": {"type": "string", "label": "Zigbee2MQTT-basis-topic", "default": "zigbee2mqtt"},
            "friendly_name": {"type": "string", "label": "Zigbee2MQTT friendly name", "required": True},
            "role": {"type": "string", "label": "Rol", "enum": ["plug", "switch", "meter"], "default": "plug"},
            "state_field": {"type": "string", "label": "State-veld", "default": "state"},
            "power_field": {"type": "string", "label": "Vermogensveld", "default": "power"},
            "energy_field": {"type": "string", "label": "Energieveld", "default": "energy"},
        },
    )

    async def preview(self, options: dict[str, Any]) -> dict[str, Any]:
        return await asyncio.to_thread(self._preview_sync, options)

    def _preview_sync(self, options: dict[str, Any]) -> dict[str, Any]:
        host = str(options.get("host") or "").strip()
        friendly = str(options.get("friendly_name") or "").strip()
        if not host or not friendly:
            return {"ok": False, "message": "Vul de MQTT-host en de Zigbee2MQTT-naam in"}
        base = str(options.get("base_topic") or "zigbee2mqtt").strip().rstrip("/")
        topic = str(options.get("state_topic") or state_topic(base, friendly))
        try:
            import paho.mqtt.client as mqtt
        except ImportError:
            return {"ok": False, "message": "paho-mqtt is niet geïnstalleerd"}
        received: dict[str, Any] = {}
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"kden-z2m-preview-{int(time.time())}")
        if options.get("username"):
            client.username_pw_set(str(options.get("username")), str(options.get("password") or "") or None)
        if options.get("tls"):
            client.tls_set()
            if options.get("tls_insecure"):
                client.tls_insecure_set(True)

        def on_connect(c: Any, userdata: Any, flags: Any, reason_code: Any, properties: Any = None) -> None:
            c.subscribe([(topic, 1), (f"{base}/bridge/state", 1)])

        def on_message(c: Any, userdata: Any, message: Any) -> None:
            if str(message.topic) == topic:
                received.update(parse_payload(message.payload))

        client.on_connect = on_connect
        client.on_message = on_message
        try:
            client.connect(host, int(float(options.get("port") or 1883)), keepalive=10)
            client.loop_start()
            deadline = time.monotonic() + 4.0
            while time.monotonic() < deadline and not received:
                time.sleep(0.1)
            if not received:
                return {"ok": False, "message": f"Geen state ontvangen op {topic}. Controleer de friendly name."}
            values = {
                "state": received.get(str(options.get("state_field") or "state")),
                "power_w": _number(received, str(options.get("power_field") or "power")),
                "energy_kwh": _number(received, str(options.get("energy_field") or "energy")),
                "voltage_v": _number(received, "voltage"),
                "current_a": _number(received, "current"),
                "linkquality": received.get("linkquality"),
            }
            switch = switch_on(received, str(options.get("state_field") or "state"))
            return {
                "ok": True,
                "model": friendly,
                "values": values,
                "switch_on": switch,
                "message": f"{friendly} · state {values['state']} · {values['power_w'] or 0:.0f} W",
            }
        except Exception as exc:
            return {"ok": False, "message": f"Zigbee2MQTT-preview mislukt: {exc}"}
        finally:
            with contextlib.suppress(Exception):
                client.disconnect()
                client.loop_stop()

    def default_assets(self, device: Any) -> list[AssetConfig]:
        options = dict(getattr(device, "metadata", {}) or {})
        friendly = str(options.get("friendly_name") or getattr(device, "name", "") or "").strip()
        return [
            AssetConfig(
                id="plug",
                name=friendly or "Zigbee2MQTT stekker",
                kind=AssetKind.SMART_PLUG,
                adapter="zigbee2mqtt",
                capabilities=[
                    Capability.MEASURE_POWER,
                    Capability.MEASURE_ENERGY,
                    Capability.SET_ON_OFF,
                ],
                limits=AssetLimits(phases=1, max_current_a=16.0, max_power_w=3680.0),
                brand="Zigbee2MQTT",
                model="",
                options={
                    "friendly_name": friendly,
                    "state_field": options.get("state_field") or "state",
                    "power_field": options.get("power_field") or "power",
                    "energy_field": options.get("energy_field") or "energy",
                    "voltage_field": options.get("voltage_field") or "voltage",
                    "current_field": options.get("current_field") or "current",
                },
            )
        ]

    def configure_config(self, config: HemsConfig, options: dict[str, Any], adapter_id: str) -> None:
        role = str(options.get("role") or "plug")
        own_assets = [asset for asset in config.assets if asset.adapter == adapter_id]
        for asset in own_assets:
            caps = set(asset.capabilities)
            caps.update({Capability.MEASURE_POWER, Capability.MEASURE_ENERGY})
            if role == "meter":
                caps.discard(Capability.SET_ON_OFF)
            else:
                caps.add(Capability.SET_ON_OFF)
            asset.capabilities = sorted(caps, key=lambda item: item.value)
            asset.kind = AssetKind.SMART_PLUG
            asset.options.update(
                {
                    "friendly_name": str(options.get("friendly_name") or asset.options.get("friendly_name") or ""),
                    "state_field": str(options.get("state_field") or "state"),
                    "power_field": str(options.get("power_field") or "power"),
                    "energy_field": str(options.get("energy_field") or "energy"),
                    "voltage_field": str(options.get("voltage_field") or "voltage"),
                    "current_field": str(options.get("current_field") or "current"),
                }
            )
            if role == "meter":
                asset.name = asset.name or str(options.get("friendly_name") or "Zigbee2MQTT meter")

    def build_adapter(
        self,
        adapter_config: Any,
        assets: list[AssetConfig],
        tz: ZoneInfo = DEFAULT_TZ,
    ) -> Adapter:
        return Zigbee2MqttAdapter(adapter_config, assets, tz)


def _number(data: dict[str, Any], key: str) -> float | None:
    try:
        value = data.get(key)
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


PLUGIN = Zigbee2MqttPlugin()
