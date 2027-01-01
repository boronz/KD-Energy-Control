from __future__ import annotations

from pathlib import Path

from hems.config import DEFAULT_CONFIG, Settings
from hems.core.ledger import LedgerStore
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
    runtime.config.tariffs.tax_correction = "none"

    params = runtime._optimizer_params(None)

    assert runtime._battery_export_guard is True
    assert params.battery_allow_export is False


def test_supplier_tax_correction_allows_battery_export(tmp_path) -> None:
    runtime = make_runtime(tmp_path)
    runtime.config.battery.allow_grid_charge = True
    runtime.config.battery.grid_charge_tax_ack = True
    runtime.config.battery.allow_export = True
    runtime.config.tariffs.tax_correction = "supplier"

    params = runtime._optimizer_params(None)

    assert runtime._battery_export_guard is False
    assert params.battery_allow_export is True


def test_unknown_supplier_tax_correction_blocks_battery_export(tmp_path) -> None:
    runtime = make_runtime(tmp_path)
    runtime.config.battery.allow_grid_charge = True
    runtime.config.battery.grid_charge_tax_ack = True
    runtime.config.battery.allow_export = True
    runtime.config.tariffs.tax_correction = "unknown"

    params = runtime._optimizer_params(None)

    assert runtime._battery_export_guard is True
    assert params.battery_allow_export is False
