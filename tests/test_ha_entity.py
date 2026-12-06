from __future__ import annotations

from hems.plugins.ha_entity.plugin import PLUGIN, services_for, suggest_mapping


def test_suggest_ha_entity_mapping() -> None:
    entities = [
        {"entity_id": "sensor.wasmachine_power", "name": "Wasmachine vermogen", "device_class": "power", "unit": "W", "state": "12.5"},
        {"entity_id": "sensor.wasmachine_energy", "name": "Wasmachine energie", "device_class": "energy", "unit": "kWh", "state": "3.4"},
        {"entity_id": "switch.wasmachine", "name": "Wasmachine schakelaar", "device_class": "", "unit": "", "state": "on"},
        {"entity_id": "sensor.wasmachine_rssi", "name": "RSSI", "device_class": "signal_strength", "unit": "dBm", "state": "-60"},
    ]
    mapping = suggest_mapping(entities)
    assert mapping == {
        "plug_power": "sensor.wasmachine_power",
        "plug_energy": "sensor.wasmachine_energy",
        "plug_switch": "switch.wasmachine",
    }
    services = services_for(mapping)
    assert services["plug_turn_on"] == {"domain": "switch", "service": "turn_on", "entity_id": "switch.wasmachine"}
    assert services["plug_turn_off"]["service"] == "turn_off"


def test_ha_entity_default_asset() -> None:
    device = type("Device", (), {"metadata": {"device_name": "Wasmachine", "entities": {"plug_power": "sensor.power"}}})()
    assets = PLUGIN.default_assets(device)
    assert assets[0].name == "Wasmachine"
    assert assets[0].options["entities"]["plug_power"] == "sensor.power"
