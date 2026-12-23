from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from hems.api.app import create_app
from hems.config import DEFAULT_CONFIG, VERSION, Settings
from hems.core.domain import AssetKind, AssetState, StrategyName
from hems.core.home_model import HomeModel, HomeModelStore
from hems.core.ledger import LedgerStore
from hems.core.timeutil import UTC
from hems.runtime.engine import HemsRuntime
from hems.storage.database import Database


def make_client(tmp_path: Path, token: str = "") -> tuple[TestClient, HemsRuntime, LedgerStore]:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'api.db'}", auth_token=token)
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.optimizer.dry_run = True
    runtime = HemsRuntime(settings, config, store)
    app = create_app(runtime, settings, store, start_runtime=False)
    return TestClient(app), runtime, store


def test_public_health_and_static_ui(tmp_path) -> None:
    client, _, _ = make_client(tmp_path)
    with client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["version"] == VERSION
        assert health.json()["database"] is True
        index = client.get("/")
        assert index.status_code == 200
        assert "KD Energy" in index.text
        assert client.get("/static/app.js").status_code == 200
        assert client.get("/manifest.webmanifest").status_code == 200


def test_viewers_can_read_but_only_admin_can_write(tmp_path) -> None:
    client, _, _ = make_client(tmp_path, token="geheim")
    with client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/status").status_code == 200
        assert client.get("/api/auth/status").json()["role"] == "viewer"
        config = client.get("/api/config").json()["config"]
        config["grid"]["fuse_a"] = 35
        assert client.put("/api/config", json=config).status_code == 403
        assert client.post("/api/auth/login", json={"token": "fout"}).status_code == 401
        assert client.post("/api/auth/login", json={"token": "geheim"}).status_code == 200
        assert client.get("/api/auth/status").json()["role"] == "admin"
        assert client.get("/api/status").status_code == 200


def test_config_roundtrip_and_meta(tmp_path) -> None:
    client, runtime, _ = make_client(tmp_path)
    with client:
        data = client.get("/api/config").json()
        assert data["config"]["grid"]["fuse_a"] == 25.0
        config = data["config"]
        config["grid"]["fuse_a"] = 35
        config["optimizer"]["strategy"] = "self_consumption"
        config["optimizer"]["dry_run"] = False
        response = client.put("/api/config", json=config)
        assert response.status_code == 200
        assert response.json()["config"]["grid"]["fuse_a"] == 35
        assert response.json()["config"]["optimizer"]["dry_run"] is False
        assert runtime.config.grid.fuse_a == 35
        assert runtime.config.optimizer.dry_run is False
        meta = client.get("/api/meta").json()
        assert "tax_tables" in meta
        assert meta["strategies"]
        assert meta["price_sources"] == ["epexprijzen", "manual"]
        assert len(meta["epexprijzen_providers"]) == 34
        assert meta["epexprijzen_verified"] == "2026-11-28"


def test_devices_ledger_and_declaration_exports(tmp_path) -> None:
    client, _, _ = make_client(tmp_path)
    with client:
        devices = client.get("/api/devices").json()["devices"]
        assert len(devices) == 5
        summary = client.get("/api/ledger/summary?period=today").json()
        assert summary["standing_charges_eur"] > 0
        assert summary["grid_import_kwh"] == 0.0
        csv_response = client.get("/api/ev/declaration.csv?period=2026-11")
        assert csv_response.status_code == 200
        assert csv_response.content.startswith(b"\xef\xbb\xbf")
        pdf_response = client.get("/api/ev/declaration.pdf?period=2026-11")
        assert pdf_response.status_code == 200
        assert pdf_response.content.startswith(b"%PDF")
        assert client.get("/api/ev/declaration?period=ongeldig").status_code == 422
        assert client.get("/api/backtest?days=1").status_code == 200


def test_energy_house_endpoint(tmp_path) -> None:
    client, _, _ = make_client(tmp_path)
    with client:
        response = client.get("/api/energy-house")
        assert response.status_code == 200
        data = response.json()
        assert set(data) >= {
            "as_of",
            "configured",
            "current",
            "today",
            "overige",
            "appliances",
            "layout",
        }
        assert "home_w" in data["current"]
        assert "home_kwh" in data["today"]
        assert data["today"]["until"] is None
        assert data["layout"]["columns"] == 2


def test_ev_assist_can_be_toggled_by_admin(tmp_path) -> None:
    client, _, _ = make_client(tmp_path, token="geheim")
    with client:
        assert client.put("/api/ev/assist", json={"enabled": True}).status_code == 403
        assert client.post("/api/auth/login", json={"token": "geheim"}).status_code == 200
        assert client.put("/api/ev/mode", json={"mode": "fast"}).status_code == 200
        response = client.put("/api/ev/assist", json={"enabled": True})
        assert response.status_code == 200
        assert response.json()["enabled"] is True
        assert client.get("/api/status").json()["ev_assist"] is True
        assert client.put("/api/ev/mode", json={"mode": "smart"}).status_code == 200
        assert client.put("/api/ev/assist", json={"enabled": True}).status_code == 400


def test_direct_api_is_blocked_by_default_in_addon(tmp_path) -> None:
    settings = Settings(
        data_dir=tmp_path,
        database_url=f"sqlite:///{tmp_path / 'direct.db'}",
        options_file=tmp_path / "options.json",
    )
    store = LedgerStore(Database(settings.resolved_database_url))
    runtime = HemsRuntime(settings, DEFAULT_CONFIG.model_copy(deep=True), store)
    client = TestClient(create_app(runtime, settings, store, start_runtime=False))
    with client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/status").status_code == 403
        # De HA-ingress moet blijven werken; de directe poort wordt aan de
        # Host-header herkend en geblokkeerd.
        assert client.get("/api/status", headers={"X-Ingress-Path": "/"}).status_code == 200
        assert client.get(
            "/api/status", headers={"host": "10.0.10.10:8098"}
        ).status_code == 403

    settings.direct_api = True
    settings.auth_token = "tijdelijk"
    client = TestClient(create_app(runtime, settings, store, start_runtime=False))
    with client:
        assert client.get("/api/status").status_code == 200


def test_plan_evaluation_endpoint_without_plan(tmp_path) -> None:
    client, _, _ = make_client(tmp_path)
    with client:
        response = client.get("/api/plan/evaluation")
        assert response.status_code == 200
        assert response.json()["available"] is False


def test_preset_comparison_endpoint(tmp_path) -> None:
    client, _, _ = make_client(tmp_path)
    with client:
        response = client.get("/api/plan/presets?days=1")
        assert response.status_code == 200
        payload = response.json()
        assert [item["key"] for item in payload["results"]] == [
            "cost_minimization",
            "self_consumption",
            "no_smart_control",
        ]
        assert [item["label"] for item in payload["results"]] == [
            "Kostenminimalisatie",
            "Zelfconsumptie",
            "Geen slimme sturing",
        ]
        assert "baseline_cost_eur" in payload


def test_strategy_endpoint_supports_off_and_returns_no_plan(tmp_path) -> None:
    client, runtime, _ = make_client(tmp_path)
    with client:
        response = client.put("/api/strategy", json={"strategy": "off"})
        assert response.status_code == 200
        assert runtime.config.optimizer.strategy is StrategyName.OFF

        plan = client.get("/api/plan").json()
        assert plan["plan"] is None
        assert plan["optimizer"]["solver"] == "off"
        assert plan["optimizer"]["strategy"] == "off"

        run = client.post("/api/plan/run").json()
        assert run["ok"] is False
        assert run["message"] == "Planner staat uit."

        status = client.get("/api/status").json()
        assert status["strategy"] == "off"

        # Een verwijderde strategie is geen geldige waarde meer.
        assert client.put("/api/strategy", json={"strategy": "comfort"}).status_code == 422


def test_forecast_status_without_forecast(tmp_path) -> None:
    client, _, _ = make_client(tmp_path)
    with client:
        response = client.get("/api/forecast")
        assert response.status_code == 200
        payload = response.json()
        assert payload["enabled"] is False
        assert payload["points"] == []


def test_model_health_without_model(tmp_path) -> None:
    client, _, _ = make_client(tmp_path)
    with client:
        response = client.get("/api/model-health")
        assert response.status_code == 200
        payload = response.json()
        assert payload["available"] is False
        assert payload["previous_available"] is False
        assert payload["evaluation"] is None


def test_model_rollback_without_previous_version(tmp_path) -> None:
    client, _, _ = make_client(tmp_path)
    with client:
        assert client.post("/api/model/rollback").status_code == 404


def test_model_health_and_rollback_with_versions(tmp_path) -> None:
    client, _, store = make_client(tmp_path)
    with client:
        first = HomeModel(trained_at=datetime.now(UTC), status="preliminary", sample_days=3)
        second = HomeModel(trained_at=datetime.now(UTC), status="ready", sample_days=8)
        HomeModelStore.save(store, first)
        HomeModelStore.save(store, second)

        health = client.get("/api/model-health").json()
        assert health["available"] is True
        assert health["model"]["status"] == "ready"
        assert health["previous_available"] is True

        rollback = client.post("/api/model/rollback")
        assert rollback.status_code == 200
        assert rollback.json()["model"]["status"] == "preliminary"


def test_web_dir_resolution_and_env_override(tmp_path, monkeypatch) -> None:
    from hems.api import app as app_module
    from hems.api.app import _resolve_web_dir

    assert (Path(app_module.__file__).resolve().parents[2] / "web" / "index.html").is_file()
    assert (_resolve_web_dir() / "index.html").is_file()
    (tmp_path / "index.html").write_text("<html>custom</html>", encoding="utf-8")
    monkeypatch.setenv("HEMS_WEB_DIR", str(tmp_path))
    assert _resolve_web_dir() == tmp_path


def test_deye_plugin_visible_in_setup(tmp_path) -> None:
    client, _, _ = make_client(tmp_path)
    with client:
        plugins = client.get("/api/setup/plugins").json()["plugins"]
        deye = next(plugin for plugin in plugins if plugin["id"] == "deye")
        assert deye["categories"] == ["hybrid_inverter"]
        assert {model["id"] for model in deye["models"]} >= {"auto", "deye_3ph_lv"}
        models = client.get("/api/setup/plugins/deye/models").json()
        assert len(models["transports"]) == 2


def test_marstek_plugin_visible_in_setup(tmp_path) -> None:
    client, _, _ = make_client(tmp_path)
    with client:
        plugins = client.get("/api/setup/plugins").json()["plugins"]
        marstek = next(plugin for plugin in plugins if plugin["id"] == "marstek")
        assert marstek["categories"] == ["battery"]
        assert {transport["id"] for transport in marstek["transports"]} == {
            "openapi",
            "modbus_tcp",
            "modbus_rtu",
        }
        assert {model["id"] for model in marstek["models"]} >= {"auto", "venus_e_3_0"}

        # De batterijpagina toont zowel thuisbatterijen als hybride omvormers.
        combined = client.get(
            "/api/setup/plugins?category=battery,hybrid_inverter"
        ).json()["plugins"]
        combined_ids = {plugin["id"] for plugin in combined}
        assert {"marstek", "deye"} <= combined_ids


def test_register_read_endpoint_rejects_unsupported_adapter(tmp_path) -> None:
    client, _, _ = make_client(tmp_path)
    with client:
        response = client.post(
            "/api/diagnostics/sim/registers",
            json={"address": 0, "count": 4},
        )
        assert response.status_code == 400


def test_deye_test_endpoint_rejects_non_deye_adapter(tmp_path) -> None:
    client, _, _ = make_client(tmp_path)
    with client:
        response = client.post(
            "/api/diagnostics/sim/deye-test",
            json={"action": "cycle", "confirm": True},
        )
        assert response.status_code == 400


def test_deye_test_request_allows_zero_power_for_watchdog() -> None:
    from hems.api.app import DeyeTestRequest

    request = DeyeTestRequest(action="watchdog", power_w=0, confirm=True)
    assert request.power_w == 0



def test_ev_mode_endpoint_updates_runtime_config(tmp_path) -> None:
    client, runtime, _ = make_client(tmp_path)
    with client:
        response = client.put("/api/ev/mode", json={"mode": "pv"})
        assert response.status_code == 200
        assert response.json()["mode"] == "pv"
        assert runtime.config.ev.mode == "pv"
        invalid = client.put("/api/ev/mode", json={"mode": "turbo"})
        assert invalid.status_code == 422
        removed = client.put("/api/ev/mode", json={"mode": "external"})
        assert removed.status_code == 422



def test_ev_switch_phases_endpoint_updates_config(tmp_path) -> None:
    client, runtime, _ = make_client(tmp_path)
    with client:
        assert runtime.config.ev.switch_phases is False
        response = client.put("/api/ev/switch-phases", json={"enabled": True})
        assert response.status_code == 200
        assert response.json()["enabled"] is True
        assert runtime.config.ev.switch_phases is True
        response = client.put("/api/ev/switch-phases", json={"enabled": False})
        assert response.status_code == 200
        assert runtime.config.ev.switch_phases is False
        invalid = client.put("/api/ev/switch-phases", json={"enabled": "ja"})
        assert invalid.status_code == 422


def test_grid_protection_config_roundtrip(tmp_path) -> None:
    client, runtime, _ = make_client(tmp_path)
    with client:
        config = runtime.config.model_dump(mode="json")
        config["grid"]["plan_limit_a"] = 23.5
        config["grid"]["protection_curve"] = "gG"
        config["grid"]["ambient_c"] = 30.0
        config["safety"]["dlb_start_a"] = 26.0
        config["safety"]["emergency_cutoff_a"] = 28.0
        config["safety"]["recovery_ev_step_a"] = 0.5
        response = client.put("/api/config", json=config)
        assert response.status_code == 200
        saved = runtime.config
        assert saved.grid.plan_limit_a == 23.5
        assert saved.grid.protection_curve == "gG"
        assert saved.grid.ambient_c == 30.0
        assert saved.safety.dlb_start_a == 26.0
        assert saved.safety.emergency_cutoff_a == 28.0
        assert saved.safety.recovery_ev_step_a == 0.5


def test_vehicle_profiles_api(tmp_path) -> None:
    client, runtime, _ = make_client(tmp_path)
    with client:
        response = client.put(
            "/api/vehicles",
            json={
                "vehicles": [
                    {"id": "tesla", "name": "Tesla", "capacity_kwh": 75, "target_soc_pct": 80},
                    {"id": "volvo", "name": "Volvo", "capacity_kwh": 69, "target_soc_pct": 90},
                ],
                "active_vehicle": "volvo",
            },
        )
        assert response.status_code == 200
        assert response.json()["active_vehicle"] == "volvo"
        assert runtime.config.ev.active_vehicle == "volvo"
        assert len(runtime.config.ev.vehicles) == 2

        selected = client.put("/api/ev/vehicle", json={"vehicle_id": "tesla"})
        assert selected.status_code == 200
        assert runtime.config.ev.active_vehicle == "tesla"

        entities = client.get("/api/vehicles/ha-entities")
        assert entities.status_code == 200
        assert entities.json()["entities"] == []


def test_compensation_and_ere_can_be_disabled_and_removed(tmp_path) -> None:
    client, runtime, _ = make_client(tmp_path)
    with client:
        disabled = client.post("/api/compensation/enabled", json={"enabled": False})
        assert disabled.status_code == 200
        assert runtime.config.compensation.enabled is False

        enabled = client.post("/api/compensation/enabled", json={"enabled": True})
        assert enabled.status_code == 200
        assert runtime.config.compensation.enabled is True

        removed = client.post("/api/compensation/remove")
        assert removed.status_code == 200
        assert runtime.config.compensation.enabled is False
        assert runtime.config.compensation.rate_eur_kwh == 0.0

        ere_disabled = client.post("/api/ere/enabled", json={"enabled": False})
        assert ere_disabled.status_code == 200
        assert runtime.config.ere.active is False
        assert client.get("/api/ere").json()["enabled"] is False

        disconnected = client.post("/api/ere/disconnect")
        assert disconnected.status_code == 200
        assert runtime.config.ere.api_token == ""
        assert runtime.config.ere.active is False


def test_battery_history_endpoint_returns_soc_samples(tmp_path) -> None:
    client, runtime, store = make_client(tmp_path)
    now = datetime.now(UTC)
    store.add_asset_states(
        [
            AssetState(
                asset_id=runtime.config.battery.asset_id,
                kind=AssetKind.BATTERY,
                ts=now - timedelta(minutes=15),
                online=True,
                power_w=-1000.0,
                soc_pct=64.0,
            ),
            AssetState(
                asset_id=runtime.config.battery.asset_id,
                kind=AssetKind.BATTERY,
                ts=now,
                online=True,
                power_w=-500.0,
                soc_pct=63.0,
            ),
        ]
    )
    with client:
        response = client.get(
            "/api/battery/history",
            params={
                "start": (now - timedelta(hours=1)).isoformat(),
                "end": (now + timedelta(minutes=1)).isoformat(),
            },
        )
    assert response.status_code == 200
    payload = response.json()
    assert payload["asset_id"] == runtime.config.battery.asset_id
    assert len(payload["samples"]) == 2
    assert payload["samples"][0]["soc_pct"] == 64.0


def test_ledger_energy_endpoint_returns_bucketed_series(tmp_path) -> None:
    client, _, _ = make_client(tmp_path)
    with client:
        response = client.get(
            "/api/ledger/energy",
            params={
                "start": "2026-12-10T00:00:00+01:00",
                "end": "2026-12-11T00:00:00+01:00",
            },
        )
    assert response.status_code == 200
    payload = response.json()
    assert payload["bucket_s"] == 900
    assert payload["series"] == []
    assert payload["devices"] == []


def test_versioned_api_is_always_available(tmp_path) -> None:
    client, _runtime, _ = make_client(tmp_path)
    with client:
        assert client.get("/api/v1/status").status_code == 200
        assert client.get("/api/v1/control-plane").status_code == 200
        assert client.get("/api/v1/devices").status_code == 200


def test_system_diagnostics_and_backup_do_not_leak_tokens(tmp_path) -> None:
    client, runtime, _ = make_client(tmp_path, token="geheim")
    runtime.config.home_assistant.token = "ha-geheim"
    runtime.config.ere.api_token = "ere-geheim"
    with client:
        diagnostics = client.get("/api/system/diagnostics")
        assert diagnostics.status_code == 200
        assert "ha-geheim" not in diagnostics.text
        assert "ere-geheim" not in diagnostics.text
        assert client.get("/api/system/backup").status_code == 403
        client.post("/api/auth/login", json={"token": "geheim"})
        backup = client.get("/api/system/backup")
        assert backup.status_code == 200
        assert "ha-geheim" not in backup.text
        assert "ere-geheim" not in backup.text
        assert backup.json()["manifest"]["format"] == "kd-energy-control-config-backup"


def test_v1_status_accepts_live_meter_computed_fields(tmp_path) -> None:
    from hems.core.domain import HouseState, MeterReading

    client, runtime, _ = make_client(tmp_path)
    runtime.house = HouseState(
        meter=MeterReading(
            power_import_w=1200.0,
            current_l1_a=3.2,
            current_l2_a=2.0,
            current_l3_a=1.0,
        )
    )
    with client:
        response = client.get("/api/v1/status")
        assert response.status_code == 200
        assert response.json()["house"]["meter"]["net_power_w"] == 1200.0
