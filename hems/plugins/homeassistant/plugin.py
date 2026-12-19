"""Universele Home Assistant-plugin met één verbinding en meerdere assets."""

from __future__ import annotations

from typing import Any
from zoneinfo import ZoneInfo

from ...adapters.base import Adapter
from ...adapters.homeassistant import HomeAssistantAdapter
from ...config import HemsConfig
from ...core.domain import AssetConfig, AssetKind, AssetLimits, Capability
from ...core.timeutil import DEFAULT_TZ
from ..contract import DeviceCategory, DevicePlugin, PluginManifest
from ..ha_bridge.discovery import HADiscoveryError, discover_device, list_devices, normalize_url
from ..ha_bridge.mapping import map_heat_pump, summary_values

POWER_HINTS = ("power", "vermogen", "watt", "stroom")
ENERGY_HINTS = ("energy", "energie", "kwh", "verbruik")
IMPORT_HINTS = ("import", "inkoop", "consumed", "verbruik")
EXPORT_HINTS = ("export", "teruglever", "returned", "delivered")
SOC_HINTS = ("soc", "battery", "accu", "laadniveau")

KIND_CAPABILITIES: dict[AssetKind, list[Capability]] = {
    AssetKind.SMART_PLUG: [Capability.MEASURE_POWER, Capability.MEASURE_ENERGY, Capability.SET_ON_OFF],
    AssetKind.GRID_METER: [Capability.MEASURE_POWER, Capability.MEASURE_ENERGY],
    AssetKind.EV_CHARGER: [Capability.MEASURE_POWER, Capability.READ_SOC, Capability.SET_ON_OFF],
    AssetKind.HEAT_PUMP: [Capability.MEASURE_POWER, Capability.MEASURE_ENERGY, Capability.READ_TEMPERATURE],
}


class HomeAssistantPlugin(DevicePlugin):
    manifest = PluginManifest(
        id="homeassistant",
        name="Home Assistant (universeel)",
        vendor="Home Assistant",
        version="0.1.0",
        description=(
            "Eén HA-verbinding voor meerdere assets. Elke asset heeft een eigen "
            "entitymapping; fase 2 van de HA-consolidatie."
        ),
        kinds=tuple(KIND_CAPABILITIES),
        categories=(
            DeviceCategory.SMART_PLUG,
            DeviceCategory.HEAT_PUMP,
            DeviceCategory.EV_CHARGER,
            DeviceCategory.GRID_METER,
        ),
        models=[{"id": "homeassistant", "label": "Home Assistant-apparaat"}],
        transports=[{"id": "ha", "label": "Home Assistant REST", "default_port": 8123}],
        capabilities=(
            Capability.MEASURE_POWER,
            Capability.MEASURE_ENERGY,
            Capability.READ_SOC,
            Capability.SET_ON_OFF,
        ),
        discovery=False,
        setup={
            "skip_model": True,
            "mode": "discover",
            "fields": [
                {"key": "url", "type": "text", "label": "Home Assistant-URL", "required": True},
                {"key": "token", "type": "password", "label": "Langlevend token", "required": True},
            ],
            "action": {"id": "discover", "label": "Apparaten ophalen"},
            "selection": {"source": "devices", "key": "device_id", "label": "Kies het apparaat"},
        },
    )

    async def preview(self, options: dict[str, Any]) -> dict[str, Any]:
        url = normalize_url(str(options.get("url") or ""))
        token = str(options.get("token") or "").strip()
        if not url or not token:
            return {"ok": False, "message": "Home Assistant-URL en token ontbreken"}
        try:
            if not options.get("device_id"):
                devices = await list_devices(url, token)
                return {"ok": True, "mode": "discover", "devices": devices, "message": "Kies een apparaat"}
            info = await discover_device(url, token, str(options["device_id"]))
        except HADiscoveryError as exc:
            return {"ok": False, "message": str(exc)}
        kind = _kind_for(options.get("asset_kind"), info.get("entities") or [])
        entities = _mapping_for(kind, info.get("entities") or [])
        values = {}
        hp_mapping, _ = map_heat_pump(info.get("entities") or [])
        if kind is AssetKind.HEAT_PUMP:
            values = summary_values(info.get("entities") or [], hp_mapping)
            entities = hp_mapping
        return {
            "ok": True,
            "mode": "mapped",
            "device_id": info.get("selection"),
            "model": info.get("name") or "",
            "values": values,
            "mapping": entities,
            "choices": info.get("entities") or [],
            "asset_kind": kind.value,
            "has_switch": bool(entities.get("plug_switch") or entities.get("hp_on") or entities.get("ev_switch")),
            "message": f"{info.get('name') or 'Apparaat'} · kies de velden",
            "options": {
                "url": url,
                "device_id": info.get("selection"),
                "device_name": info.get("name"),
                "manufacturer": info.get("manufacturer"),
                "model": info.get("model"),
                "asset_kind": kind.value,
                "entities": entities,
            },
        }

    def default_assets(self, device: Any) -> list[AssetConfig]:
        metadata = dict(getattr(device, "metadata", {}) or {})
        if metadata.get("assets"):
            return [_asset_from_mapping(item, index) for index, item in enumerate(metadata["assets"], start=1)]
        kind = _kind_for(metadata.get("asset_kind"), [])
        entities = dict(metadata.get("entities") or {})
        return [_asset_from_mapping({"kind": kind.value, "name": metadata.get("device_name") or "Home Assistant", "entities": entities}, 1)]

    def configure_config(self, config: HemsConfig, options: dict[str, Any], adapter_id: str) -> None:
        """Propagate an edited HA mapping to the asset of this adapter.

        The wizard sends the chosen entities in ``options["entities"]``. The
        adapter reads the mapping from each asset (not from the adapter
        options), so a manual correction in ``Wijzig setup`` must be copied to
        the asset before it can take effect. Adapters with more than one asset
        are left alone: the mapping UI is only offered when the mapping is
        unambiguous.
        """

        entities = dict(options.get("entities") or {})
        if not entities:
            return
        own = [asset for asset in config.assets if asset.adapter == adapter_id]
        if len(own) != 1:
            return
        asset = own[0]
        asset.options["entities"] = {str(key): str(value) for key, value in entities.items() if value is not None}
        if "services" in options:
            asset.options["services"] = dict(options.get("services") or {})
        if asset.kind is AssetKind.SMART_PLUG:
            caps = set(asset.capabilities)
            for capability, key in (
                (Capability.MEASURE_POWER, "plug_power"),
                (Capability.MEASURE_ENERGY, "plug_energy"),
                (Capability.SET_ON_OFF, "plug_switch"),
            ):
                if entities.get(key):
                    caps.add(capability)
                else:
                    caps.discard(capability)
            asset.capabilities = sorted(caps, key=lambda item: item.value)

    def build_adapter(self, adapter_config: Any, assets: list[AssetConfig], tz: ZoneInfo = DEFAULT_TZ) -> Adapter:
        return HomeAssistantAdapter(adapter_config.id, adapter_config, assets, tz)


def _kind_for(value: Any, entities: list[dict[str, Any]]) -> AssetKind:
    try:
        return AssetKind(str(value))
    except ValueError:
        pass
    if any(str(entity.get("entity_id", "")).startswith("switch.") for entity in entities):
        return AssetKind.SMART_PLUG
    return AssetKind.SMART_PLUG


def _mapping_for(kind: AssetKind, entities: list[dict[str, Any]]) -> dict[str, str]:
    power = _pick_measurement(entities, _is_power, POWER_HINTS)
    energy = _pick_measurement(entities, _is_energy, ENERGY_HINTS)
    switch = _pick_switch(entities)
    if kind is AssetKind.SMART_PLUG:
        return {"plug_power": power, "plug_energy": energy, "plug_switch": switch}
    if kind is AssetKind.EV_CHARGER:
        return {
            "ev_power": power,
            "ev_soc": _pick_measurement(entities, _is_soc, SOC_HINTS),
            "ev_connected": switch,
            "ev_switch": switch,
        }
    if kind is AssetKind.GRID_METER:
        return {
            "power": power,
            "import_energy": _pick_measurement(entities, _is_energy, IMPORT_HINTS) or energy,
            "export_energy": _pick_measurement(entities, _is_energy, EXPORT_HINTS, fallback=False),
        }
    return {}


def _is_power(entity: dict[str, Any]) -> bool:
    return entity.get("device_class") == "power" or str(entity.get("unit") or "").lower() in {"w", "kw"}


def _is_energy(entity: dict[str, Any]) -> bool:
    return entity.get("device_class") == "energy" or str(entity.get("unit") or "").lower() in {"wh", "kwh"}


def _is_soc(entity: dict[str, Any]) -> bool:
    return entity.get("device_class") == "battery" or str(entity.get("unit") or "").lower() == "%"


def _pick_measurement(
    entities: list[dict[str, Any]],
    predicate: Any,
    hints: tuple[str, ...],
    *,
    fallback: bool = True,
) -> str:
    """Kies een meting op eenheid/device_class en Nederlandse of Engelse naam.

    De oude mapping eiste dat de friendly name letterlijk ``power`` of
    ``energy`` bevatte. Daardoor bleven Nederlandse namen zoals
    ``Quooker vermogen`` en ``Quooker energie`` ongemapt. Nu wordt eerst op
    hints gematcht en pas daarna op de eerste kandidaat met het juiste type.
    """

    candidates = [entity for entity in entities if predicate(entity)]
    if not candidates:
        return ""
    for hint in hints:
        for entity in candidates:
            label = f"{entity.get('name') or ''} {entity.get('entity_id') or ''}".lower()
            if hint in label:
                return str(entity.get("entity_id") or "")
    if not fallback:
        return ""
    return str(candidates[0].get("entity_id") or "")


def _pick_switch(entities: list[dict[str, Any]]) -> str:
    for entity in entities:
        if str(entity.get("entity_id") or "").split(".", 1)[0] in {"switch", "light", "input_boolean", "fan"}:
            return str(entity.get("entity_id") or "")
    return ""


def asset_from_mapping(item: dict[str, Any], index: int = 1) -> AssetConfig:
    """Maak één asset uit een HA-mapping; ook bruikbaar voor de asset-API."""
    return _asset_from_mapping(item, index)


def _asset_from_mapping(item: dict[str, Any], index: int) -> AssetConfig:
    kind = AssetKind(str(item.get("kind") or AssetKind.SMART_PLUG.value))
    name = str(item.get("name") or f"Home Assistant {index}")
    return AssetConfig(
        id=f"ha_{index}",
        name=name,
        kind=kind,
        adapter="homeassistant",
        capabilities=KIND_CAPABILITIES.get(kind, []),
        limits=AssetLimits(phases=1, max_power_w=3680.0),
        brand="Home Assistant",
        options={"entities": dict(item.get("entities") or {}), "services": dict(item.get("services") or {})},
    )


PLUGIN = HomeAssistantPlugin()

__all__ = ["PLUGIN", "asset_from_mapping"]
