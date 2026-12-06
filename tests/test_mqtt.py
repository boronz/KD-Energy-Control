from __future__ import annotations

import pytest
from pydantic import ValidationError

from hems.config import MqttConfig
from hems.runtime.mqtt import MqttExporter, _slug


def test_mqtt_config_validates_port_and_interval() -> None:
    with pytest.raises(ValidationError):
        MqttConfig(port=0)
    with pytest.raises(ValidationError):
        MqttConfig(port=70000)
    assert MqttConfig(interval_s=1).interval_s == 2
    assert MqttConfig(interval_s=1000).interval_s == 300
    assert MqttConfig(topic_prefix="/kden/").topic_prefix == "kden"


def test_mqtt_discovery_contains_energy_dashboard_sensor() -> None:
    exporter = MqttExporter(MqttConfig(), lambda: {}, asset_id="laadpaal 1")
    specs = exporter._entity_specs()
    assert specs["energy_total"]["device_class"] == "energy"
    assert specs["energy_total"]["state_class"] == "total_increasing"
    assert specs["energy_total"]["unit_of_measurement"] == "kWh"
    assert exporter.node_id == "kden_ev_laadpaal_1"
    assert exporter.state_topic == "kden/ev/laadpaal_1/state"
    assert _slug("Laadpaal 1") == "laadpaal_1"


def test_mqtt_status_is_disabled_by_default() -> None:
    exporter = MqttExporter(MqttConfig(), lambda: {})
    assert exporter.status()["enabled"] is False
    assert exporter.status()["connected"] is False
