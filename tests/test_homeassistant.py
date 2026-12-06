from __future__ import annotations

import asyncio
import time
from datetime import datetime
from types import SimpleNamespace

from hems.adapters.homeassistant import HomeAssistantAdapter
from hems.config import AdapterConfig
from hems.core.domain import AssetConfig, AssetKind, Capability, DeviceHealth
from hems.core.timeutil import UTC
from hems.plugins.homeassistant.plugin import PLUGIN


def _plug() -> AssetConfig:
    return AssetConfig(
        id="plug",
        name="Wasmachine",
        kind=AssetKind.SMART_PLUG,
        adapter="homeassistant",
        capabilities=[Capability.MEASURE_POWER, Capability.MEASURE_ENERGY, Capability.SET_ON_OFF],
        options={
            "entities": {
                "plug_power": "sensor.wasmachine_power",
                "plug_energy": "sensor.wasmachine_energy",
                "plug_switch": "switch.wasmachine",
            }
        },
    )


def test_homeassistant_adapter_builds_multiple_asset_states() -> None:
    config = AdapterConfig(id="ha", type="homeassistant", options={"url": "http://ha", "token": "x"})
    heat_pump = AssetConfig(
        id="hp",
        name="Warmtepomp",
        kind=AssetKind.HEAT_PUMP,
        adapter="homeassistant",
        options={"entities": {"hp_power": "sensor.hp_power", "hp_on": "switch.hp"}},
    )
    adapter = HomeAssistantAdapter("ha", config, [_plug(), heat_pump])
    adapter._cache = {
        "sensor.wasmachine_power": {"state": "42.5"},
        "sensor.wasmachine_energy": {"state": "12.3"},
        "switch.wasmachine": {"state": "on"},
        "sensor.hp_power": {"state": "800"},
        "switch.hp": {"state": "off"},
    }
    adapter._cache_ts = time.monotonic()
    adapter._last_ok = datetime.now(UTC)
    adapter._set_health(DeviceHealth.ONLINE, "online")
    snapshot = asyncio.run(adapter.read())
    states = {state.asset_id: state for state in snapshot.states}
    assert states["plug"].power_w == 42.5
    assert states["plug"].energy_kwh == 12.3
    assert states["plug"].extra["switch_on"] is True
    assert states["hp"].power_w == 800.0
    assert states["hp"].extra["on"] is False


def test_homeassistant_plugin_builds_assets_from_metadata() -> None:
    device = SimpleNamespace(metadata={
        "asset_kind": "smart_plug",
        "entities": {"plug_power": "sensor.power"},
        "assets": [
            {"kind": "smart_plug", "name": "Plug 1", "entities": {"plug_power": "sensor.p1"}},
            {"kind": "grid_meter", "name": "Meter", "entities": {"power": "sensor.meter"}},
        ],
    })
    assets = PLUGIN.default_assets(device)
    assert [asset.kind for asset in assets] == [AssetKind.SMART_PLUG, AssetKind.GRID_METER]
    assert assets[0].options["entities"]["plug_power"] == "sensor.p1"


def test_legacy_ha_entity_adapter_is_migrated() -> None:
    from hems.config import DEFAULT_CONFIG, HemsConfig

    data = DEFAULT_CONFIG.model_dump(mode="json")
    data["home_assistant"] = {"url": "", "token": "", "verify_tls": True}
    data["adapters"] = [
        {
            "id": "ha_old",
            "type": "ha_entity",
            "enabled": True,
            "options": {
                "url": "http://ha.local:8123",
                "token": "secret",
                "entities": {
                    "plug_power": "sensor.power",
                    "plug_energy": "sensor.energy",
                    "plug_switch": "switch.plug",
                },
            },
        }
    ]
    data["assets"] = [
        {
            "id": "plug",
            "name": "Oude stekker",
            "kind": "smart_plug",
            "adapter": "ha_old",
            "capabilities": ["measure_power", "measure_energy", "set_on_off"],
        }
    ]
    config = HemsConfig.model_validate(data)
    assert config.home_assistant.url == "http://ha.local:8123"
    assert config.home_assistant.token == "secret"
    assert config.adapters[0].type == "homeassistant"
    assert config.assets[0].adapter == "ha_old"
    assert config.assets[0].options["entities"]["plug_switch"] == "switch.plug"
