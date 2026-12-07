from __future__ import annotations

from datetime import datetime
from pathlib import Path

from hems.config import DEFAULT_CONFIG, Settings
from hems.core.ledger import LedgerStore
from hems.core.pricing import engine as pricing_engine
from hems.runtime.engine import HemsRuntime
from hems.storage.database import Database


def make_runtime(tmp_path: Path) -> HemsRuntime:
    settings = Settings(
        data_dir=tmp_path,
        database_url=f"sqlite:///{tmp_path / 'contract.db'}",
    )
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.optimizer.dry_run = True
    return HemsRuntime(settings, config, store)


def test_tax_guard_blocks_battery_export_without_correction(tmp_path) -> None:
    runtime = make_runtime(tmp_path)
    runtime.config.battery.allow_grid_charge = True
    runtime.config.battery.grid_charge_tax_ack = True
    runtime.config.battery.allow_export = True
    runtime.config.tariffs.saldering_enabled = False
    runtime.config.tariffs.tax_correction = "none"

    params = runtime._optimizer_params(None)

    assert runtime._battery_export_guard is True
    assert params.battery_allow_export is False


def test_supplier_tax_correction_allows_battery_export(tmp_path) -> None:
    runtime = make_runtime(tmp_path)
    runtime.config.battery.allow_grid_charge = True
    runtime.config.battery.grid_charge_tax_ack = True
    runtime.config.battery.allow_export = True
    runtime.config.tariffs.saldering_enabled = False
    runtime.config.tariffs.tax_correction = "supplier"

    params = runtime._optimizer_params(None)

    assert runtime._battery_export_guard is False
    assert params.battery_allow_export is True


def test_tax_guard_is_off_during_saldering(tmp_path, monkeypatch) -> None:
    runtime = make_runtime(tmp_path)
    runtime.config.battery.allow_grid_charge = True
    runtime.config.battery.grid_charge_tax_ack = True
    runtime.config.battery.allow_export = True
    runtime.config.tariffs.saldering_enabled = True
    runtime.config.tariffs.tax_correction = "none"
    monkeypatch.setattr(pricing_engine, "SALDERING_END", datetime(2030, 1, 1, tzinfo=pricing_engine.UTC))

    params = runtime._optimizer_params(None)

    assert runtime._battery_export_guard is False
    assert params.battery_allow_export is True
