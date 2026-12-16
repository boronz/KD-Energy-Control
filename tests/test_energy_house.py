"""Tests voor de Energiehuis-payload (actueel, dagtotalen en paneelindeling)."""

from __future__ import annotations

from datetime import datetime

from hems.config import DEFAULT_CONFIG, HemsConfig
from hems.core.domain import (
    AssetConfig,
    AssetKind,
    AssetState,
    BatteryState,
    EvState,
    HouseState,
    MeterReading,
    ThermalState,
)
from hems.core.energy_house import appliance_layout, build_energy_house
from hems.core.timeutil import UTC


def _config_with_appliances(*names: str) -> HemsConfig:
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.heat_pump.enabled = True
    for name in names:
        config.assets.append(
            AssetConfig(
                id=name.lower().replace(" ", "_"),
                name=name,
                kind=AssetKind.SMART_PLUG,
                adapter="homeassistant",
            )
        )
    return config


def _per_asset_state(asset_id: str, power_w: float | None) -> AssetState:
    return AssetState(
        asset_id=asset_id,
        kind=AssetKind.SMART_PLUG,
        power_w=power_w or 0.0,
        extra={"plug_power_w": power_w},
    )


def _house(*, include_heat_pump: bool = True) -> HouseState:
    return HouseState(
        now=datetime(2026, 12, 16, 14, 32, tzinfo=UTC),
        meter=MeterReading(power_import_w=0.0, power_export_w=1230.0),
        pv_power_w=5460.0,
        baseload_w=1350.0,
        battery=BatteryState(power_w=1430.0, soc_pct=82.0),
        ev=EvState(power_w=600.0),
        thermal=ThermalState(power_w=850.0) if include_heat_pump else None,
        assets=[
            _per_asset_state("quooker", 500.0),
            _per_asset_state("oven", 200.0),
        ],
    )


def _intervals() -> list[dict[str, object]]:
    return [
        {
            "interval_start": "2026-12-16T14:00:00+00:00",
            "interval_end": "2026-12-16T14:15:00+00:00",
            "grid_import_kwh": 0.2,
            "grid_export_kwh": 0.5,
            "solar_kwh": 1.8,
            "battery_charge_kwh": 0.4,
            "battery_discharge_kwh": 0.3,
            "ev_kwh": 0.5,
            "heat_pump_kwh": 0.4,
        },
        {
            "interval_start": "2026-12-16T14:15:00+00:00",
            "interval_end": "2026-12-16T14:30:00+00:00",
            "grid_import_kwh": 0.3,
            "grid_export_kwh": 0.5,
            "solar_kwh": 2.2,
            "battery_charge_kwh": 0.4,
            "battery_discharge_kwh": 0.3,
            "ev_kwh": 0.5,
            "heat_pump_kwh": 0.4,
        },
    ]


def _allocations() -> list[dict[str, object]]:
    return [
        {"asset_id": "quooker", "total_kwh": 0.6},
        {"asset_id": "oven", "total_kwh": 0.4},
    ]


def test_current_flows_and_day_totals() -> None:
    payload = build_energy_house(
        _house(),
        _config_with_appliances("Quooker", "Oven"),
        intervals=_intervals(),
        allocations=_allocations(),
    )
    current = payload["current"]
    assert current["solar_w"] == 5460.0
    assert current["grid_w"] == -1230.0
    assert current["grid_import_w"] == 0.0
    assert current["grid_export_w"] == 1230.0
    assert current["battery_w"] == 1430.0
    assert current["battery_charge_w"] == 1430.0
    assert current["battery_discharge_w"] == 0.0
    assert current["battery_soc_pct"] == 82.0
    assert current["ev_w"] == 600.0
    assert current["heat_pump_w"] == 850.0
    assert current["appliance_w"] == 700.0
    assert current["home_w"] == 2800.0
    assert payload["today"]["home_kwh"] == 3.3
    assert payload["today"]["grid_import_kwh"] == 0.5
    assert payload["today"]["grid_export_kwh"] == 1.0
    assert payload["today"]["solar_kwh"] == 4.0
    assert payload["today"]["until"] == "2026-12-16T14:30:00+00:00"
    assert payload["overige"]["power_w"] == 650.0
    assert payload["overige"]["today_kwh"] == 0.5
    assert payload["overige"]["estimated"] is False
    assert payload["configured"] == {
        "solar": True,
        "grid": True,
        "battery": True,
        "ev": True,
        "heat_pump": True,
        "appliances": True,
        "any": True,
    }
    appliances = payload["appliances"]
    assert [(item["name"], item["power_w"], item["today_kwh"]) for item in appliances] == [
        ("Quooker", 500.0, 0.6),
        ("Oven", 200.0, 0.4),
    ]
    assert payload["layout"] == {
        "columns": 2,
        "rows": 3,
        "panel": 3,
        "visible": 2,
        "hidden": 0,
    }


def test_missing_measurement_is_not_faked_and_marks_overige_estimated() -> None:
    config = _config_with_appliances("Quooker")
    house = _house()
    house.assets = [_per_asset_state("quooker", None)]
    payload = build_energy_house(
        house,
        config,
        intervals=_intervals(),
        allocations=[],
    )
    appliance = payload["appliances"][0]
    assert appliance["power_available"] is False
    assert appliance["power_w"] is None
    assert appliance["today_kwh_available"] is False
    assert appliance["today_kwh"] is None
    assert payload["current"]["appliance_w"] == 0.0
    assert payload["overige"]["power_w"] == 1350.0
    assert payload["overige"]["estimated"] is True
    assert payload["overige"]["today_kwh"] is not None


def test_unconfigured_assets_are_hidden_and_not_subtracted() -> None:
    config = _config_with_appliances()
    config.assets = [
        asset
        for asset in config.assets
        if asset.kind not in (AssetKind.BATTERY, AssetKind.HEAT_PUMP)
    ]
    config.heat_pump.enabled = False
    house = _house(include_heat_pump=False)
    house.battery = None
    payload = build_energy_house(house, config, intervals=_intervals())
    assert payload["configured"]["battery"] is False
    assert payload["configured"]["heat_pump"] is False
    assert payload["current"]["battery_w"] is None
    assert payload["current"]["heat_pump_w"] is None
    assert payload["current"]["home_w"] == 1950.0
    assert payload["overige"]["power_w"] == 1350.0


def test_measured_heat_pump_is_shown_when_control_flag_is_off() -> None:
    config = _config_with_appliances("Quooker", "Oven")
    config.heat_pump.enabled = False
    payload = build_energy_house(_house(), config)
    assert payload["configured"]["heat_pump"] is True
    assert payload["current"]["heat_pump_w"] == 850.0
    assert payload["current"]["home_w"] == 2800.0
    assert payload["overige"]["power_w"] == 650.0


def test_no_day_data_marks_totals_unavailable() -> None:
    payload = build_energy_house(
        _house(),
        _config_with_appliances("Quooker", "Oven"),
        allocations=_allocations(),
    )
    assert payload["today"]["until"] is None
    assert payload["today"]["home_kwh"] == 0.0
    assert payload["overige"]["today_kwh"] is None
    assert payload["overige"]["today_kwh_available"] is False
    assert all(item["today_kwh"] is None for item in payload["appliances"])


def test_running_quarter_is_excluded_from_day_totals_and_cutoff() -> None:
    intervals = [
        *_intervals(),
        {
            "interval_start": "2026-12-16T14:30:00+00:00",
            "interval_end": "2026-12-16T14:45:00+00:00",
            "grid_import_kwh": 9.0,
            "grid_export_kwh": 0.0,
            "solar_kwh": 0.0,
            "battery_charge_kwh": 0.0,
            "battery_discharge_kwh": 0.0,
            "ev_kwh": 0.0,
            "heat_pump_kwh": 0.0,
        }
    ]
    payload = build_energy_house(
        _house(),
        _config_with_appliances("Quooker", "Oven"),
        intervals=intervals,
        allocations=_allocations(),
        as_of=datetime(2026, 12, 16, 14, 35, tzinfo=UTC),
    )
    assert payload["today"]["until"] == "2026-12-16T14:30:00+00:00"
    assert payload["today"]["grid_import_kwh"] == 0.5
    assert payload["today"]["home_kwh"] == 3.3


def test_appliance_energy_without_power_measurement_uses_ledger() -> None:
    config = _config_with_appliances("Oven")
    house = _house()
    house.assets = [_per_asset_state("oven", None)]
    payload = build_energy_house(
        house,
        config,
        intervals=_intervals(),
        allocations=[{"asset_id": "oven", "total_kwh": 0.8}],
    )
    appliance = payload["appliances"][0]
    assert appliance["power_available"] is False
    assert appliance["today_kwh_available"] is True
    assert appliance["today_kwh"] == 0.8


def test_appliance_layout_staffel() -> None:
    assert appliance_layout(0)["rows"] == 3
    assert appliance_layout(6)["rows"] == 3
    assert appliance_layout(7)["rows"] == 4
    assert appliance_layout(8)["rows"] == 4
    assert appliance_layout(9)["rows"] == 5
    assert appliance_layout(10)["rows"] == 5
    overflow = appliance_layout(12)
    assert overflow["rows"] == 5
    assert overflow["visible"] == 10
    assert overflow["hidden"] == 2


def test_more_than_ten_appliances_are_summarized() -> None:
    names = [f"Apparaat {index}" for index in range(1, 12)]
    config = _config_with_appliances(*names)
    house = _house()
    house.assets = [_per_asset_state(name.lower().replace(" ", "_"), 10.0) for name in names]
    payload = build_energy_house(house, config)
    assert len(payload["appliances"]) == 11
    assert payload["layout"]["visible"] == 10
    assert payload["layout"]["hidden"] == 1
