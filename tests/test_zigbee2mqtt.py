from __future__ import annotations

from types import SimpleNamespace

from hems.config import AdapterConfig
from hems.core.domain import AssetConfig, AssetKind, Capability
from hems.plugins.zigbee2mqtt.adapter import Zigbee2MqttAdapter
from hems.plugins.zigbee2mqtt.mapping import parse_payload, switch_on
from hems.plugins.zigbee2mqtt.plugin import PLUGIN


def test_zigbee_payload_mapping() -> None:
    data = parse_payload(b'{"state":"ON","power":42.5,"energy":12.3,"voltage":231,"current":0.2}')
    assert switch_on(data) is True
    assert data["power"] == 42.5
    assert data["energy"] == 12.3


def test_zigbee_default_asset() -> None:
    device = SimpleNamespace(metadata={"friendly_name": "wasmachine_plug"}, name="")
    assets = PLUGIN.default_assets(device)
    assert len(assets) == 1
    assert assets[0].kind is AssetKind.SMART_PLUG
    assert Capability.SET_ON_OFF in assets[0].capabilities
    assert assets[0].options["friendly_name"] == "wasmachine_plug"


def test_zigbee_adapter_switch_capability() -> None:
    config = AdapterConfig(
        id="zigbee_plug",
        type="zigbee2mqtt",
        options={"host": "core-mosquitto", "friendly_name": "wasmachine_plug"},
    )
    asset = AssetConfig(
        id="plug",
        name="Wasmachine",
        kind=AssetKind.SMART_PLUG,
        adapter="zigbee_plug",
        capabilities=[Capability.MEASURE_POWER, Capability.MEASURE_ENERGY, Capability.SET_ON_OFF],
        options={"friendly_name": "wasmachine_plug"},
    )
    adapter = Zigbee2MqttAdapter(config, [asset])
    assert adapter.asset("plug") is not None
    assert adapter.state_topic == "zigbee2mqtt/wasmachine_plug"
