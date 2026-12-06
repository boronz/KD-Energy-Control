"""Home Assistant-entiteitplugin voor slimme stekkers en meters.

In tegenstelling tot de directe Zigbee2MQTT-plugin praat deze plugin met Home
Assistant zelf. De wizard haalt de integraties/apparaten op en laat de gebruiker
de entiteiten voor vermogen, energie en schakelaar kiezen.
"""

from __future__ import annotations

from typing import Any
from zoneinfo import ZoneInfo

from ...adapters.base import Adapter
from ...adapters.ha_bridge import HABridgeAdapter
from ...config import HemsConfig
from ...core.domain import AssetConfig, AssetKind, AssetLimits, Capability
from ...core.timeutil import DEFAULT_TZ
from ..contract import DeviceCategory, DevicePlugin, PluginManifest
from ..ha_bridge.discovery import HADiscoveryError, discover_device, list_devices, normalize_url

POWER_HINTS = ("power", "vermogen", "watt", "current_power")
ENERGY_HINTS = ("energy", "energie", "kwh", "verbruik")
SWITCH_DOMAINS = {"switch", "light", "input_boolean", "fan"}


def _is_power(entity: dict[str, Any]) -> bool:
    return entity.get("device_class") == "power" or str(entity.get("unit") or "").lower() == "w"


def _is_energy(entity: dict[str, Any]) -> bool:
    return entity.get("device_class") == "energy" or str(entity.get("unit") or "").lower() in {"kwh", "wh"}


def _is_switch(entity: dict[str, Any]) -> bool:
    return str(entity.get("entity_id") or "").split(".", 1)[0] in SWITCH_DOMAINS


def _pick(entities: list[dict[str, Any]], predicate: Any, hints: tuple[str, ...]) -> str:
    candidates = [entity for entity in entities if predicate(entity)]
    if not candidates:
        return ""
    lowered = [(entity, str(entity.get("name") or "").lower()) for entity in candidates]
    for hint in hints:
        for entity, name in lowered:
            if hint in name:
                return str(entity.get("entity_id") or "")
    return str(candidates[0].get("entity_id") or "")


def suggest_mapping(entities: list[dict[str, Any]]) -> dict[str, str]:
    return {
        "plug_power": _pick(entities, _is_power, POWER_HINTS),
        "plug_energy": _pick(entities, _is_energy, ENERGY_HINTS),
        "plug_switch": _pick(entities, _is_switch, ("switch", "relay", "stekker", "plug")),
    }


def services_for(mapping: dict[str, str]) -> dict[str, dict[str, str]]:
    switch = mapping.get("plug_switch", "")
    if not switch:
        return {}
    domain = switch.split(".", 1)[0]
    return {
        "plug_turn_on": {"domain": domain, "service": "turn_on", "entity_id": switch},
        "plug_turn_off": {"domain": domain, "service": "turn_off", "entity_id": switch},
    }


class HomeAssistantEntityPlugin(DevicePlugin):
    manifest = PluginManifest(
        id="ha_entity",
        name="Home Assistant entiteit",
        vendor="Home Assistant",
        version="1.0.0",
        description=(
            "Kies een Home Assistant-apparaat en map zelf het vermogen, de "
            "energiemeting en de schakelaar. Werkt met Zigbee2MQTT, Shelly, "
            "Tasmota en andere HA-integraties."
        ),
        kinds=(AssetKind.SMART_PLUG,),
        categories=(DeviceCategory.SMART_PLUG,),
        models=[{"id": "ha_entity", "label": "Home Assistant-apparaat"}],
        transports=[{"id": "ha", "label": "Home Assistant REST", "default_port": 8123}],
        capabilities=(
            Capability.MEASURE_POWER,
            Capability.MEASURE_ENERGY,
            Capability.SET_ON_OFF,
        ),
        discovery=False,
        setup={
            "skip_model": True,
            "mode": "discover",
            "fields": [
                {
                    "key": "url",
                    "type": "text",
                    "label": "Home Assistant-URL",
                    "required": True,
                    "placeholder": "http://homeassistant.local:8123",
                },
                {
                    "key": "token",
                    "type": "password",
                    "label": "Langlevend toegangstoken",
                    "required": True,
                },
            ],
            "action": {"id": "discover", "label": "Apparaten ophalen"},
            "selection": {"source": "devices", "key": "device_id", "label": "Kies het apparaat"},
        },
    )

    async def preview(self, options: dict[str, Any]) -> dict[str, Any]:
        url = normalize_url(str(options.get("url") or ""))
        token = str(options.get("token") or "").strip()
        if not url or not token:
            return {"ok": False, "message": "Vul de Home Assistant-URL en het token in"}
        try:
            if not options.get("device_id"):
                devices = await list_devices(url, token)
                return {
                    "ok": True,
                    "mode": "discover",
                    "devices": devices,
                    "message": "Kies het apparaat waarvan je de stekker wilt koppelen",
                }
            info = await discover_device(url, token, str(options["device_id"]))
        except HADiscoveryError as exc:
            return {"ok": False, "message": str(exc)}
        entities = list(info.get("entities") or [])
        mapping = suggest_mapping(entities)
        values: dict[str, Any] = {}
        for entity in entities:
            if entity.get("entity_id") == mapping["plug_power"]:
                values["power_w"] = _float(entity.get("state"))
            elif entity.get("entity_id") == mapping["plug_energy"]:
                values["energy_kwh"] = _float(entity.get("state"))
            elif entity.get("entity_id") == mapping["plug_switch"]:
                values["switch_state"] = entity.get("state")
        return {
            "ok": True,
            "mode": "mapped",
            "device_id": info.get("selection"),
            "model": info.get("name") or "",
            "values": values,
            "mapping": mapping,
            "choices": entities,
            "has_switch": bool(mapping["plug_switch"]),
            "has_energy": bool(mapping["plug_energy"]),
            "message": (
                f"{info.get('name') or 'Apparaat'} · "
                f"{len(entities)} entiteiten · kies hieronder de juiste velden"
            ),
            "options": {
                "url": url,
                "device_id": info.get("selection"),
                "integration": info.get("platform"),
                "device_name": info.get("name"),
                "manufacturer": info.get("manufacturer"),
                "model": info.get("model"),
                "entities": mapping,
                "services": services_for(mapping),
            },
        }

    def default_assets(self, device: Any) -> list[AssetConfig]:
        options = dict(getattr(device, "metadata", {}) or {})
        entities = dict(options.get("entities") or {})
        name = str(options.get("device_name") or "Home Assistant stekker")
        return [
            AssetConfig(
                id="plug",
                name=name,
                kind=AssetKind.SMART_PLUG,
                adapter="ha_entity",
                capabilities=[
                    Capability.MEASURE_POWER,
                    Capability.MEASURE_ENERGY,
                    Capability.SET_ON_OFF,
                ],
                limits=AssetLimits(phases=1, max_current_a=16.0, max_power_w=3680.0),
                brand=str(options.get("manufacturer") or "Home Assistant"),
                model=str(options.get("model") or ""),
                options={"entities": entities, "services": dict(options.get("services") or {})},
            )
        ]

    def configure_config(self, config: HemsConfig, options: dict[str, Any], adapter_id: str) -> None:
        entities = dict(options.get("entities") or {})
        has_switch = bool(entities.get("plug_switch"))
        own = [asset for asset in config.assets if asset.adapter == adapter_id]
        has_power = bool(entities.get("plug_power"))
        has_energy = bool(entities.get("plug_energy"))
        for asset in own:
            caps = set(asset.capabilities)
            caps.discard(Capability.MEASURE_POWER)
            caps.discard(Capability.MEASURE_ENERGY)
            if has_power:
                caps.add(Capability.MEASURE_POWER)
            if has_energy:
                caps.add(Capability.MEASURE_ENERGY)
            if has_switch:
                caps.add(Capability.SET_ON_OFF)
            else:
                caps.discard(Capability.SET_ON_OFF)
            asset.capabilities = sorted(caps, key=lambda item: item.value)
            asset.kind = AssetKind.SMART_PLUG
            asset.options["entities"] = entities
            asset.options["services"] = dict(options.get("services") or {})
            if options.get("device_name"):
                asset.name = str(options["device_name"])

    def build_adapter(
        self,
        adapter_config: Any,
        assets: list[AssetConfig],
        tz: ZoneInfo = DEFAULT_TZ,
    ) -> Adapter:
        return HABridgeAdapter(adapter_config.id, adapter_config, assets, tz)


def _float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


PLUGIN = HomeAssistantEntityPlugin()
