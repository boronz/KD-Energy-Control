from __future__ import annotations

from datetime import datetime, timedelta

from hems.config import DEFAULT_CONFIG
from hems.core.device_registry import DeviceRegistry, DeviceRole
from hems.core.domain import (
    AssetConfig,
    AssetKind,
    AssetLimits,
    Capability,
    Plan,
    PlanSlot,
)
from hems.core.plan_validation import validate_plan
from hems.core.timeutil import UTC


def _complex_config():
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.battery.enabled = True
    config.battery.asset_id = "battery_a"
    config.battery.min_soc_pct = 10.0
    config.battery.max_soc_pct = 100.0
    config.ev.enabled = True
    config.ev.asset_id = "ev_a"
    config.heat_pump.enabled = True
    config.heat_pump.asset_id = "heat_pump"
    config.assets = [
        AssetConfig(
            id="battery_a",
            name="Accu A",
            kind=AssetKind.BATTERY,
            adapter="deye",
            capabilities=[Capability.SET_POWER],
            limits=AssetLimits(max_charge_w=3000.0, max_discharge_w=3000.0),
        ),
        AssetConfig(
            id="battery_b",
            name="Accu B",
            kind=AssetKind.BATTERY,
            adapter="marstek",
            capabilities=[Capability.SET_POWER],
            limits=AssetLimits(max_charge_w=2000.0, max_discharge_w=2000.0),
        ),
        AssetConfig(
            id="ev_a",
            name="Auto A",
            kind=AssetKind.EV_CHARGER,
            adapter="raedian",
            capabilities=[Capability.SET_CURRENT, Capability.SET_PHASE_MODE],
        ),
        AssetConfig(
            id="ev_b",
            name="Auto B",
            kind=AssetKind.EV_CHARGER,
            adapter="alfen",
            capabilities=[Capability.SET_CURRENT, Capability.SET_PHASE_MODE],
        ),
        AssetConfig(
            id="pv_a",
            name="PV A",
            kind=AssetKind.PV_INVERTER,
            adapter="solis",
            capabilities=[Capability.MEASURE_POWER, Capability.CURTAIL],
        ),
        AssetConfig(
            id="pv_b",
            name="PV B",
            kind=AssetKind.PV_INVERTER,
            adapter="deye",
            capabilities=[Capability.MEASURE_POWER],
        ),
        AssetConfig(
            id="heat_pump",
            name="Warmtepomp",
            kind=AssetKind.HEAT_PUMP,
            adapter="sg_ready",
            capabilities=[Capability.SET_ON_OFF, Capability.SG_READY],
            limits=AssetLimits(max_power_w=3000.0),
        ),
    ]
    return config


def _plan(config, **overrides) -> Plan:
    now = datetime.now(UTC)
    values = {
        "battery_charge_w": 4000.0,
        "battery_discharge_w": 0.0,
        "soc_pct": 55.0,
        "ev_current_a": 10.0,
        "hp_power_w": 1200.0,
        "hp_on": True,
        "grid_import_w": 1000.0,
    }
    values.update(overrides)
    start = now
    end = now + timedelta(minutes=15)
    slot = PlanSlot(start=start, end=end, **values)
    return Plan(
        plan_id="test-plan",
        horizon_start=start,
        horizon_end=end,
        slots=[slot],
    )


def test_complex_home_plan_validates_and_registry_has_all_roles() -> None:
    config = _complex_config()
    registry = DeviceRegistry(config)
    assert len(registry.by_role(DeviceRole.BATTERY)) == 2
    assert len(registry.by_role(DeviceRole.EV_CHARGER)) == 2
    assert len(registry.by_role(DeviceRole.PV_INVERTER)) == 2
    assert registry.primary(DeviceRole.BATTERY).asset_id == "battery_a"
    assert validate_plan(_plan(config), config, registry) == []


def test_plan_validation_rejects_aggregate_and_contract_violations() -> None:
    config = _complex_config()
    issues = validate_plan(
        _plan(config, battery_charge_w=6000.0, ev_current_a=3.0),
        config,
    )
    assert any("boven contract" in issue for issue in issues)
    assert any("onder minimum" in issue for issue in issues)


def test_plan_validation_rejects_soc_and_heat_pump_violations() -> None:
    config = _complex_config()
    issues = validate_plan(
        _plan(config, soc_pct=5.0, hp_power_w=5000.0),
        config,
    )
    assert any("SoC" in issue for issue in issues)
    assert any("warmtepomp" in issue for issue in issues)


def test_plan_validation_max_soc_override_suppresses_calibration_warning() -> None:
    config = _complex_config()
    config.battery.max_soc_pct = 90.0
    # Boven de normale max: wel een melding.
    assert any("boven maximum" in issue for issue in validate_plan(_plan(config, soc_pct=100.0), config))
    # Tijdens kalibratie is 100 % het effectieve plafond: geen melding.
    assert not any(
        "boven maximum" in issue
        for issue in validate_plan(_plan(config, soc_pct=100.0), config, battery_max_soc_pct=100.0)
    )
