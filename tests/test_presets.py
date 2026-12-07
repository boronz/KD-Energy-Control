from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from hems.config import DEFAULT_CONFIG
from hems.core.backtest import compare_presets
from hems.core.domain import (
    BatteryState,
    OptimizationInput,
    OptimizationParams,
    PriceSlot,
    StrategyName,
    TimeSlot,
)
from hems.core.ledger import LedgerStore
from hems.core.optimizer import optimize
from hems.core.optimizer.strategies import get_strategy
from hems.core.timeutil import UTC
from hems.storage.database import Database


def _case(*, strategy: StrategyName, start_soc: float = 80.0) -> OptimizationInput:
    start = datetime(2026, 6, 15, tzinfo=UTC)
    slots = [
        TimeSlot(start=start + timedelta(minutes=15 * index), end=start + timedelta(minutes=15 * (index + 1)))
        for index in range(8)
    ]
    prices = [
        PriceSlot(
            start=slot.start,
            end=slot.end,
            import_eur_kwh=0.05 if index < 4 else 0.50,
            export_eur_kwh=0.0,
        )
        for index, slot in enumerate(slots)
    ]
    return OptimizationInput(
        slots=slots,
        prices=prices,
        pv_w=[0.0] * len(slots),
        baseload_w=[1000.0] * len(slots),
        battery=BatteryState(
            soc_pct=start_soc,
            capacity_kwh=10.0,
            max_charge_w=5000.0,
            max_discharge_w=5000.0,
            efficiency=0.95,
        ),
        params=OptimizationParams(
            strategy=strategy,
            battery_allow_export=False,
            battery_degradation_eur_kwh=0.02,
            battery_terminal_value_eur_kwh=0.0,
            use_milp=True,
        ),
    )


def test_all_presets_have_a_profile() -> None:
    for name in StrategyName:
        profile = get_strategy(name).profile(OptimizationParams())
        assert profile.name == name


def test_backup_profile_keeps_reserve_and_blocks_export() -> None:
    profile = get_strategy(StrategyName.BACKUP).profile(OptimizationParams())

    assert profile.terminal_soc_mode == "start"
    assert profile.reserve_floor_pct == 50.0
    assert profile.battery_no_export is True


def test_battery_health_uses_higher_degradation() -> None:
    profile = get_strategy(StrategyName.BATTERY_HEALTH).profile(OptimizationParams())

    assert profile.degradation_multiplier == pytest.approx(5.0)


def test_self_sufficiency_penalizes_import() -> None:
    profile = get_strategy(StrategyName.SELF_SUFFICIENCY).profile(OptimizationParams())

    assert profile.import_penalty_eur_kwh == pytest.approx(1.0)


def test_backup_keeps_more_energy_than_cost() -> None:
    cost_plan = optimize(_case(strategy=StrategyName.COST_MINIMIZATION))
    backup_plan = optimize(_case(strategy=StrategyName.BACKUP))

    cost_end = cost_plan.slots[-1].soc_pct
    backup_end = backup_plan.slots[-1].soc_pct
    assert cost_end is not None
    assert backup_end is not None
    assert backup_end > cost_end


def test_battery_health_reduces_discharge() -> None:
    cost_plan = optimize(_case(strategy=StrategyName.COST_MINIMIZATION))
    health_plan = optimize(_case(strategy=StrategyName.BATTERY_HEALTH))

    cost_discharge = sum(slot.battery_discharge_w for slot in cost_plan.slots)
    health_discharge = sum(slot.battery_discharge_w for slot in health_plan.slots)
    assert health_discharge <= cost_discharge


def test_preset_comparison_uses_the_same_history(tmp_path) -> None:
    store = LedgerStore(Database(f"sqlite:///{tmp_path / 'presets.db'}"))
    start = datetime(2026, 6, 15, tzinfo=UTC)
    for index in range(8):
        slot_start = start + timedelta(minutes=15 * index)
        store.save_energy_interval(
            {
                "interval_start": slot_start,
                "interval_end": slot_start + timedelta(minutes=15),
                "grid_import_kwh": 0.25,
                "grid_export_kwh": 0.0,
                "solar_kwh": 0.0,
                "battery_charge_kwh": 0.0,
                "battery_discharge_kwh": 0.0,
                "ev_kwh": 0.0,
                "heat_pump_kwh": 0.0,
                "baseload_kwh": 0.25,
                "import_price_eur_kwh": 0.2,
                "export_price_eur_kwh": 0.05,
                "cost_eur": 0.05,
            },
            [],
        )
    config = DEFAULT_CONFIG.model_copy(deep=True)

    results = compare_presets(store, config, start, start + timedelta(hours=2))

    assert len(results) == len(StrategyName)
    assert {name for name, _ in results} == set(StrategyName)
    assert all(result.actual_cost_eur == results[0][1].actual_cost_eur for _, result in results)
