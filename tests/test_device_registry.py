from __future__ import annotations

from hems.config import DEFAULT_CONFIG, AdapterConfig
from hems.core.device_registry import DeviceRegistry, DeviceRole
from hems.core.domain import AssetConfig, AssetKind, Capability


def test_registry_maps_roles_primary_and_battery_modes() -> None:
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.assets = [
        AssetConfig(
            id="battery",
            name="Hoofdaccu",
            kind=AssetKind.BATTERY,
            adapter="deye_1",
            capabilities=[Capability.SET_POWER, Capability.READ_SOC],
        ),
        AssetConfig(
            id="battery_2",
            name="Tweede accu",
            kind=AssetKind.BATTERY,
            adapter="deye_1",
            capabilities=[Capability.SET_POWER],
        ),
        AssetConfig(
            id="ev",
            name="Laadpaal",
            kind=AssetKind.EV_CHARGER,
            adapter="raedian_1",
            capabilities=[Capability.SET_CURRENT, Capability.SET_PHASE_MODE],
        ),
        AssetConfig(
            id="pv",
            name="PV",
            kind=AssetKind.PV_INVERTER,
            adapter="pv_1",
            capabilities=[Capability.CURTAIL],
        ),
    ]
    config.adapters = [AdapterConfig(id="deye_1", type="deye", enabled=True)]
    config.battery.asset_id = "battery"
    config.ev.asset_id = "ev"
    registry = DeviceRegistry(config)

    primary = registry.primary(DeviceRole.BATTERY)
    assert primary is not None
    assert primary.asset_id == "battery"
    assert len(registry.by_role(DeviceRole.BATTERY)) == 2

    ev = registry.get("ev")
    assert ev is not None
    assert ev.role is DeviceRole.EV_CHARGER
    assert [contract.action.value for contract in ev.contracts] == ["set_current", "set_phase_mode"]

    battery = registry.get("battery")
    assert battery is not None
    battery_power = next(contract for contract in battery.contracts if contract.action.value == "set_power")
    assert battery_power.modes
    assert "hold" in battery_power.modes


def test_registry_marks_read_only_device_without_contracts() -> None:
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.assets = [
        AssetConfig(
            id="heat_pump",
            name="Warmtepomp",
            kind=AssetKind.HEAT_PUMP,
            adapter="weheat",
            capabilities=[Capability.MEASURE_POWER, Capability.READ_TEMPERATURE],
        )
    ]
    config.adapters = []
    registry = DeviceRegistry(config)
    descriptor = registry.get("heat_pump")
    assert descriptor is not None
    assert descriptor.role is DeviceRole.HEAT_PUMP
    assert descriptor.contracts == ()
    assert descriptor.writable is False
