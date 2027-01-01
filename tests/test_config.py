from __future__ import annotations

import json
from pathlib import Path

import pytest

from hems.config import (
    APP_DEFAULT_CONFIG,
    DEFAULT_CONFIG,
    HemsConfig,
    apply_ha_options,
    capacity_tariff_for,
    config_from_dict,
    load_config,
    normalize_homewizard_config,
    strip_simulated_devices,
    tax_table_for,
)
from hems.core.domain import AssetConfig, AssetKind, AssetLimits


def test_only_tasks_is_still_a_feature_flag() -> None:
    assert DEFAULT_CONFIG.features.tasks is True
    assert set(DEFAULT_CONFIG.features.model_dump()) == {"tasks"}


def test_deye_self_consumption_ack_roundtrip() -> None:
    config = DEFAULT_CONFIG.model_copy(deep=True)
    assert config.battery.deye_self_consumption_ack is False
    config.battery.deye_self_consumption_ack = True
    loaded = HemsConfig.model_validate(config.model_dump(mode="json"))
    assert loaded.battery.deye_self_consumption_ack is True


def test_battery_calibration_and_temperature_defaults() -> None:
    config = DEFAULT_CONFIG.model_copy(deep=True)
    battery = config.battery
    assert battery.calibration_enabled is True
    assert battery.calibration_interval_days == 30
    assert battery.calibration_day == -1
    assert battery.temp_charge_block_low_c == 0.0
    assert battery.temp_warn_high_c == 45.0
    battery.calibration_day = 2
    battery.temp_charge_block_high_c = 55.0
    loaded = HemsConfig.model_validate(config.model_dump(mode="json"))
    assert loaded.battery.calibration_day == 2
    assert loaded.battery.temp_charge_block_high_c == 55.0


def test_calibration_day_migration_from_164() -> None:
    data = DEFAULT_CONFIG.model_dump(mode="json")
    data["battery"]["calibration_mode"] = "manual"
    data["battery"]["calibration_day_of_week"] = 2
    data["battery"].pop("calibration_day", None)
    config = HemsConfig.model_validate(data)
    assert config.battery.calibration_day == 2

    data2 = DEFAULT_CONFIG.model_dump(mode="json")
    data2["battery"]["calibration_mode"] = "auto"
    data2["battery"]["calibration_day_of_week"] = 6
    data2["battery"].pop("calibration_day", None)
    config2 = HemsConfig.model_validate(data2)
    assert config2.battery.calibration_day == -1

    # Deep-merge (config_from_dict): een handmatige dag wint van de standaard.
    data3 = DEFAULT_CONFIG.model_dump(mode="json")
    data3["battery"]["calibration_mode"] = "manual"
    data3["battery"]["calibration_day_of_week"] = 4
    config3 = HemsConfig.model_validate(data3)
    assert config3.battery.calibration_day == 4


def test_tax_tables_and_capacity_tariffs() -> None:
    assert tax_table_for(2026).energy_tax_electricity_incl_vat == pytest.approx(0.1108)
    assert tax_table_for(2027).energy_tax_electricity_incl_vat == pytest.approx(0.1065)
    assert tax_table_for(2030).year == 2027
    assert capacity_tariff_for("liander", 2027).light_connection_eur_year_excl_vat == pytest.approx(382.52)
    assert capacity_tariff_for("onbekend", 2027) is None


def test_ha_options_override_and_disable_simulator(tmp_path: Path) -> None:
    options = {
        "demo": False,
        "strategy": "comfort",
        "tax_year": 2027,
        "grid_operator": "enexis",
        "fuse_a": 35,
        "battery_capacity_kwh": 15.5,
        "ev_departure_time": "06:15",
        "pv_kwp": 6.5,
        "dry_run": True,
    }
    path = tmp_path / "options.json"
    path.write_text(json.dumps(options), encoding="utf-8")
    config = apply_ha_options(DEFAULT_CONFIG, path)
    assert config.optimizer.strategy.value == "cost_minimization"  # strategie is UI-beheerd
    assert config.tariffs.tax_year is None  # tariefkeuzes lopen via de wizard
    assert config.grid.operator == "enexis"
    assert config.grid.fuse_a == 35
    assert config.battery.capacity_kwh == pytest.approx(15.5)
    assert config.ev.departure_time == "06:15"
    assert config.optimizer.dry_run is True
    simulator = next(adapter for adapter in config.adapters if adapter.type == "simulator")
    assert simulator.enabled is False


def test_config_rejects_unknown_adapter_reference() -> None:
    data = DEFAULT_CONFIG.model_dump(mode="json")
    data["assets"].append(
        AssetConfig(
            id="wees",
            name="Wees",
            kind=AssetKind.SMART_PLUG,
            adapter="bestaat-niet",
            limits=AssetLimits(),
        ).model_dump(mode="json")
    )
    with pytest.raises(ValueError):
        config_from_dict(data)


def test_config_roundtrip() -> None:
    data = DEFAULT_CONFIG.model_dump(mode="json")
    config = config_from_dict(data)
    assert config.site.name == DEFAULT_CONFIG.site.name
    assert len(config.adapters) == len(DEFAULT_CONFIG.adapters)


def test_manual_source_forces_fixed_contract() -> None:
    data = DEFAULT_CONFIG.model_dump(mode="json")
    data["tariffs"]["price_source"] = "manual"
    data["tariffs"]["contract_type"] = "dynamic_quarter"
    config = config_from_dict(data)
    assert config.tariffs.contract_type.value == "fixed"
    assert config.tariffs.price_source.value == "manual"


def test_legacy_energy_sources_are_migrated_and_require_setup() -> None:
    data = DEFAULT_CONFIG.model_dump(mode="json")
    data["tariffs"]["price_source"] = "energyzero"
    data["tariffs"]["price_api_url"] = "https://example.invalid"
    data["tariffs"]["entsoe_token"] = "oud"
    config = config_from_dict(data)
    assert config.tariffs.price_source.value == "epexprijzen"
    assert config.setup_completed is False
    dumped = config.tariffs.model_dump()
    assert "price_api_url" not in dumped
    assert "entsoe_token" not in dumped


def test_legacy_ere_compensation_is_migrated_to_compensation_section() -> None:
    data = DEFAULT_CONFIG.model_dump(mode="json")
    data.pop("compensation", None)
    data["ere"].update(
        {
            "enabled": True,
            "compensation_mode": "dynamic",
            "rate_eur_kwh": 0.05,
            "dynamic_vat_pct": 21.0,
            "dynamic_surcharge_eur_kwh": 0.1,
            "dynamic_interval": "quarter",
            "backup_rate_eur_kwh": 0.2,
            "require_mid_meter": False,
            "year": 2026,
        }
    )
    config = config_from_dict(data)
    compensation = config.compensation
    assert compensation.enabled is True
    assert compensation.mode == "dynamic"
    assert compensation.rate_eur_kwh == pytest.approx(0.05)
    assert compensation.dynamic_surcharge_pct == pytest.approx(21.0)
    assert compensation.dynamic_surcharge_eur_kwh == pytest.approx(0.1)
    assert compensation.dynamic_interval == "quarter"
    assert compensation.backup_rate_eur_kwh == pytest.approx(0.2)
    assert compensation.require_mid_meter is False
    dumped_ere = config.ere.model_dump()
    for obsolete in (
        "enabled",
        "compensation_mode",
        "rate_eur_kwh",
        "dynamic_surcharge_pct",
        "dynamic_vat_pct",
        "require_mid_meter",
        "year",
    ):
        assert obsolete not in dumped_ere


def test_production_default_has_no_simulated_devices() -> None:
    assert APP_DEFAULT_CONFIG.assets == []
    assert not any(adapter.type == "simulator" for adapter in APP_DEFAULT_CONFIG.adapters)
    assert APP_DEFAULT_CONFIG.battery.enabled is False
    assert APP_DEFAULT_CONFIG.ev.enabled is False


def test_strip_simulated_devices_removes_demo_assets(tmp_path: Path) -> None:
    stripped = strip_simulated_devices(DEFAULT_CONFIG)
    assert not any(adapter.type == "simulator" for adapter in stripped.adapters)
    assert stripped.assets == []
    assert all(asset.adapter != "sim" for asset in stripped.assets)
    assert stripped.battery.enabled is False
    assert stripped.ev.enabled is False


def test_load_config_first_start_is_empty(tmp_path: Path) -> None:
    config = load_config(tmp_path / "bestaat-niet.json")
    assert config.assets == []
    assert not any(adapter.type == "simulator" for adapter in config.adapters)


def test_load_config_upgrade_strips_simulator(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text(json.dumps(DEFAULT_CONFIG.model_dump(mode="json")), encoding="utf-8")
    config = load_config(path)
    assert not any(adapter.type == "simulator" for adapter in config.adapters)
    assert config.assets == []
    assert config.battery.enabled is False
    assert config.ev.enabled is False


def test_homewizard_tls_hostname_is_normalized() -> None:
    data = APP_DEFAULT_CONFIG.model_dump(mode="json")
    data["adapters"].append(
        {
            "id": "hw",
            "type": "homewizard_p1",
            "enabled": True,
            "options": {
                "host": "192.0.2.10",
                "serial": "5C2FAF49137A",
                "product_type": "HWE-P1",
                "tls_hostname": "appliance/HWE-P1/5C2FAF49137A",
            },
        }
    )
    config = normalize_homewizard_config(config_from_dict(data))
    adapter = next(item for item in config.adapters if item.id == "hw")
    assert adapter.options["product_type"] == "p1dongle"
    assert adapter.options["tls_hostname"] == "appliance/p1dongle/5c2faf49137a"


def test_load_config_removes_disabled_placeholders(tmp_path: Path) -> None:
    data = APP_DEFAULT_CONFIG.model_dump(mode="json")
    data["adapters"] = [
        {"id": "dsmr", "type": "dsmr_p1", "enabled": False, "options": {}},
        {"id": "modbus", "type": "modbus", "enabled": False, "options": {}},
    ]
    path = tmp_path / "config.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    config = load_config(path)
    assert config.adapters == []
    assert config.assets == []


def test_removed_planner_strategy_falls_back_to_cost() -> None:
    data = DEFAULT_CONFIG.model_dump(mode="json")
    data["optimizer"]["strategy"] = "comfort"
    config = config_from_dict(data)
    assert config.optimizer.strategy.value == "cost_minimization"


def test_removed_planner_strategy_is_logged(caplog) -> None:
    data = DEFAULT_CONFIG.model_dump(mode="json")
    data["optimizer"]["strategy"] = "comfort"
    with caplog.at_level("INFO", logger="hems.config"):
        config_from_dict(data)
    assert any(
        "comfort" in record.getMessage() and "cost_minimization" in record.getMessage()
        for record in caplog.records
    )


def test_old_self_consumption_modes_merge_into_self_consumption() -> None:
    for legacy in ("max_self_consumption", "self_sufficiency"):
        data = DEFAULT_CONFIG.model_dump(mode="json")
        data["optimizer"]["strategy"] = legacy
        config = config_from_dict(data)
        assert config.optimizer.strategy.value == "self_consumption", legacy


def test_unknown_planner_strategy_falls_back_to_cost() -> None:
    data = DEFAULT_CONFIG.model_dump(mode="json")
    data["optimizer"]["strategy"] = "iets-anders"
    config = config_from_dict(data)
    assert config.optimizer.strategy.value == "cost_minimization"


def test_supported_planner_strategies_are_kept() -> None:
    for value in ("cost_minimization", "self_consumption", "off"):
        data = DEFAULT_CONFIG.model_dump(mode="json")
        data["optimizer"]["strategy"] = value
        config = config_from_dict(data)
        assert config.optimizer.strategy.value == value


def test_load_config_migrates_legacy_strategy(tmp_path: Path) -> None:
    data = DEFAULT_CONFIG.model_dump(mode="json")
    data["optimizer"]["strategy"] = "battery_health"
    path = tmp_path / "config.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    config = load_config(path)
    assert config.optimizer.strategy.value == "cost_minimization"


def test_load_config_accepts_a_utf8_bom(tmp_path: Path) -> None:
    """Een Windows-editor zet soms een BOM; de configuratie mag niet verdwijnen."""
    data = DEFAULT_CONFIG.model_dump(mode="json")
    data["site"]["name"] = "BOM-woning"
    data["optimizer"]["strategy"] = "comfort"
    path = tmp_path / "config.json"
    path.write_text(json.dumps(data), encoding="utf-8-sig")
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")

    config = load_config(path)

    assert config.site.name == "BOM-woning"
    assert config.optimizer.strategy.value == "cost_minimization"



def test_ev_config_creates_default_vehicle_schedule() -> None:
    from hems.config import EvConfig

    cfg = EvConfig(vehicle="Tesla", battery_capacity_kwh=75, target_soc_pct=70, departure_time="06:45")
    assert len(cfg.vehicles) == 1
    assert cfg.active_profile.name == "Tesla"
    assert cfg.active_profile.capacity_kwh == 75
    assert cfg.active_profile.schedule["mon"] == "06:45"
    assert cfg.active_profile.schedule["sun"] == "06:45"


def test_legacy_horizon_option_is_ignored() -> None:
    data = DEFAULT_CONFIG.model_dump(mode="json")
    data["optimizer"]["horizon_h"] = 72
    config = config_from_dict(data)
    assert "horizon_h" not in config.optimizer.model_dump()


def test_retired_peak_penalty_is_removed() -> None:
    """Oude configuraties met de piekboete blijven laden; de waarde vervalt."""
    data = DEFAULT_CONFIG.model_dump(mode="json")
    data["optimizer"]["peak_penalty_eur_kw"] = 0.1
    config = config_from_dict(data)
    assert "peak_penalty_eur_kw" not in config.optimizer.model_dump()
    # Directe validatie (zonder loader) valt ook niet over het oude veld.
    validated = HemsConfig.model_validate(data)
    assert "peak_penalty_eur_kw" not in validated.optimizer.model_dump()


def test_load_config_removes_ocpp_adapter_and_asset(tmp_path: Path) -> None:
    data = APP_DEFAULT_CONFIG.model_dump(mode="json")
    data["adapters"] = [
        {"id": "ocpp", "type": "ocpp", "enabled": True, "options": {"port": 9000}}
    ]
    data["assets"] = [
        {
            "id": "ev_ocpp",
            "name": "OCPP-lader",
            "kind": "ev_charger",
            "adapter": "ocpp",
            "capabilities": ["set_current"],
        }
    ]
    data["ev"]["enabled"] = True
    path = tmp_path / "config.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    config = load_config(path)
    assert config.adapters == []
    assert config.assets == []
    assert config.ev.enabled is False


def test_multiple_enabled_ev_assets_are_rejected_for_now() -> None:
    import pytest

    from hems.core.domain import AssetConfig, AssetKind

    data = DEFAULT_CONFIG.model_dump(mode="json")
    data["assets"] = [
        AssetConfig(id="ev_a", name="Auto A", kind=AssetKind.EV_CHARGER, adapter="ev").model_dump(mode="json"),
        AssetConfig(id="ev_b", name="Auto B", kind=AssetKind.EV_CHARGER, adapter="ev").model_dump(mode="json"),
    ]
    with pytest.raises(ValueError, match="Meerdere EV-laadpunten"):
        HemsConfig.model_validate(data)


def test_deprecated_external_mode_migrates_to_fast() -> None:
    data = DEFAULT_CONFIG.model_dump(mode="json")
    data["ev"]["mode"] = "external"
    data["ev"]["price_hold_enabled"] = True
    data["ev"]["auto_phases"] = True
    config = HemsConfig.model_validate(data)
    assert config.ev.mode == "fast"


def test_tasks_feature_flag_default_on() -> None:
    assert DEFAULT_CONFIG.features.tasks is True
    assert DEFAULT_CONFIG.tasks.items == []


def test_tasks_config_roundtrip(tmp_path: Path) -> None:
    from hems.config import save_config
    from hems.core.tasks import Task, TaskCard, TaskKind

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.features.tasks = True
    config.tasks.interval_s = 10.0
    config.tasks.items = [
        Task(
            id="test_taak",
            name="Testtaak",
            kind=TaskKind.POLICY,
            conditions=[TaskCard(id="c1", type="price_is_above", args={"ct": 22})],
            actions=[TaskCard(id="a1", type="ev_pause")],
        )
    ]
    path = tmp_path / "config.json"
    save_config(config, path)
    loaded = load_config(path)
    assert loaded.features.tasks is True
    assert loaded.tasks.interval_s == 10.0
    assert len(loaded.tasks.items) == 1
    assert loaded.tasks.items[0].id == "test_taak"


def test_tasks_config_rejects_invalid_values() -> None:
    data = DEFAULT_CONFIG.model_dump(mode="json")
    data["tasks"]["interval_s"] = 0.0
    with pytest.raises(ValueError, match="taken-interval"):
        HemsConfig.model_validate(data)
    data = DEFAULT_CONFIG.model_dump(mode="json")
    data["tasks"]["max_tasks"] = 0
    with pytest.raises(ValueError, match="max_tasks"):
        HemsConfig.model_validate(data)


def test_full_power_fields_from_main_are_supported(tmp_path: Path) -> None:
    """Configuraties met de full-power-velden van main blijven bruikbaar."""
    data = DEFAULT_CONFIG.model_dump(mode="json")
    data["optimizer"]["prefer_full_power"] = True
    data["optimizer"]["full_power_penalty_eur_kwh"] = 2.5
    config = HemsConfig.model_validate(data)
    assert config.optimizer.prefer_full_power is True
    assert config.optimizer.full_power_penalty_eur_kwh == 2.5
    path = tmp_path / "config.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    loaded = load_config(path)
    assert loaded.optimizer.prefer_full_power is True
    assert loaded.optimizer.full_power_penalty_eur_kwh == 2.5
    assert loaded.optimizer.interval_s == DEFAULT_CONFIG.optimizer.interval_s


def test_saldering_fields_are_removed_and_tax_correction_is_kept() -> None:
    data = DEFAULT_CONFIG.model_dump(mode="json")
    data["tariffs"].update(
        {
            "saldering_enabled": True,
            "saldering_remaining_kwh": 1200.0,
            "saldering_applies_dynamic": True,
            "tax_correction": "supplier",
        }
    )

    config = HemsConfig.model_validate(data)

    assert config.tariffs.tax_correction == "supplier"
    assert not any(key.startswith("saldering") for key in config.tariffs.model_dump())
    assert "saldering_enabled" not in config.model_dump()["tariffs"]


def test_retired_flags_and_safety_fields_are_migrated() -> None:
    data = DEFAULT_CONFIG.model_dump(mode="json")
    data["features"].update(
        {
            "control_plane": True,
            "shadow_control_plane": True,
            "data_health": True,
            "multi_asset": True,
            "api_v1": True,
        }
    )
    data["safety"].update(
        {
            "dlb_enabled": False,
            "emergency_margin_a": 2.0,
            "max_ev_pause_s": 60,
            "fuse_margin_a": 1.0,
        }
    )
    config = HemsConfig.model_validate(data)
    assert config.features.model_dump() == {"tasks": True}
    assert not hasattr(config.safety, "dlb_enabled")
    assert not hasattr(config.safety, "emergency_margin_a")
    assert not hasattr(config.safety, "max_ev_pause_s")
