from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest

from hems.config import DEFAULT_CONFIG
from hems.core.backtest import (
    NO_SMART_CONTROL,
    compare_presets,
    run_no_smart_control,
    run_self_consumption,
)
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
from hems.core.optimizer.strategies import STRATEGIES, get_strategy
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


def _store_with_intervals(tmp_path, rows: list[dict[str, Any]]) -> tuple[LedgerStore, datetime]:
    store = LedgerStore(Database(f"sqlite:///{tmp_path / 'presets.db'}"))
    start = datetime(2026, 6, 15, tzinfo=UTC)
    for index, row in enumerate(rows):
        slot_start = start + timedelta(minutes=15 * index)
        base = {
            "interval_start": slot_start,
            "interval_end": slot_start + timedelta(minutes=15),
            "grid_import_kwh": 0.0,
            "grid_export_kwh": 0.0,
            "solar_kwh": 0.0,
            "battery_charge_kwh": 0.0,
            "battery_discharge_kwh": 0.0,
            "ev_kwh": 0.0,
            "heat_pump_kwh": 0.0,
            "baseload_kwh": 0.0,
            "import_price_eur_kwh": 0.2,
            "export_price_eur_kwh": 0.05,
            "cost_eur": 0.0,
        }
        base.update(row)
        store.save_energy_interval(base, [])
    return store, start


def test_every_planner_mode_has_a_profile() -> None:
    for name in StrategyName:
        strategy = get_strategy(name)
        if name is StrategyName.OFF:
            assert strategy is None
            continue
        assert strategy is not None
        assert strategy.profile(OptimizationParams()).name == name


def test_strategies_mapping_has_no_off_entry() -> None:
    assert set(STRATEGIES) == {StrategyName.COST_MINIMIZATION, StrategyName.SELF_CONSUMPTION}


def test_off_never_reaches_the_solver() -> None:
    plan = optimize(_case(strategy=StrategyName.OFF))

    assert plan.slots == []
    assert plan.feasible is False
    assert plan.strategy is StrategyName.OFF
    assert any("Planner staat uit" in warning for warning in plan.warnings)


def test_self_consumption_penalizes_export_and_blocks_battery_export() -> None:
    profile = get_strategy(StrategyName.SELF_CONSUMPTION).profile(OptimizationParams())

    assert profile.export_penalty_eur_kwh == pytest.approx(0.02)
    assert profile.battery_no_export is True


def test_self_consumption_uses_a_higher_configured_penalty() -> None:
    params = OptimizationParams(self_consumption_weight_eur_kwh=0.10)
    profile = get_strategy(StrategyName.SELF_CONSUMPTION).profile(params)

    assert profile.export_penalty_eur_kwh == pytest.approx(0.10)


def test_cost_mode_has_no_export_penalty() -> None:
    profile = get_strategy(StrategyName.COST_MINIMIZATION).profile(OptimizationParams())

    assert profile.export_penalty_eur_kwh == pytest.approx(0.0)
    assert profile.battery_no_export is False


def test_preset_comparison_compares_three_rows(tmp_path) -> None:
    store, start = _store_with_intervals(
        tmp_path,
        [{"baseload_kwh": 0.25, "grid_import_kwh": 0.25, "cost_eur": 0.05} for _ in range(8)],
    )
    config = DEFAULT_CONFIG.model_copy(deep=True)

    results = compare_presets(store, config, start, start + timedelta(hours=2))

    keys = [key for key, _ in results]
    assert keys == ["cost_minimization", "self_consumption", NO_SMART_CONTROL]
    assert all(result.actual_cost_eur == results[0][1].actual_cost_eur for _, result in results)


def test_no_smart_control_lets_the_battery_absorb_surplus(tmp_path) -> None:
    # Kwartier 1: 2 kWh PV, geen vraag; kwartier 2: 1 kWh vraag, geen PV.
    store, start = _store_with_intervals(
        tmp_path,
        [
            {"solar_kwh": 2.0, "grid_export_kwh": 2.0, "cost_eur": -0.1},
            {"baseload_kwh": 1.0, "grid_import_kwh": 1.0, "cost_eur": 0.2},
        ],
    )
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.battery.capacity_kwh = 10.0
    config.battery.max_charge_w = 5000.0
    config.battery.max_discharge_w = 5000.0
    config.battery.efficiency = 1.0
    config.battery.charge_efficiency = 1.0
    config.battery.discharge_efficiency = 1.0
    config.battery.min_soc_pct = 10.0
    config.battery.reserve_soc_pct = 10.0
    config.battery.max_soc_pct = 100.0

    result = run_no_smart_control(store, config, start, start + timedelta(minutes=30))

    # De accu laadt 1,25 kWh (5 kW gedurende een kwartier) en dekt daarna de
    # vraag, dus alleen het restant van het overschot gaat naar het net.
    assert result.optimized_import_kwh == pytest.approx(0.0)
    assert result.optimized_export_kwh == pytest.approx(0.75)
    assert result.optimized_cost_eur == pytest.approx(-0.75 * 0.05)
    assert result.solver == NO_SMART_CONTROL


def _self_consumption_config() -> Any:
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.battery.capacity_kwh = 10.0
    config.battery.max_charge_w = 8000.0
    config.battery.max_discharge_w = 8000.0
    config.battery.efficiency = 1.0
    config.battery.charge_efficiency = 1.0
    config.battery.discharge_efficiency = 1.0
    config.battery.min_soc_pct = 10.0
    config.battery.reserve_soc_pct = 10.0
    config.battery.max_soc_pct = 100.0
    config.battery.allow_grid_charge = True
    config.battery.grid_charge_tax_ack = True
    config.battery.max_charge_price_eur_kwh = 0.10
    return config


def test_self_consumption_is_never_worse_than_no_smart_control(tmp_path) -> None:
    # Vier goedkope slots zonder last, daarna vier dure slots met flinke last.
    rows = [
        *[{"import_price_eur_kwh": 0.05, "baseload_kwh": 0.0} for _ in range(4)],
        *[{"import_price_eur_kwh": 0.30, "baseload_kwh": 2.0, "grid_import_kwh": 2.0, "cost_eur": 0.60} for _ in range(4)],
    ]
    store, start = _store_with_intervals(tmp_path, rows)
    config = _self_consumption_config()

    no_smart = run_no_smart_control(store, config, start, start + timedelta(hours=2))
    self_cons = run_self_consumption(store, config, start, start + timedelta(hours=2))

    # Zelfconsumptie laadt hier goedkoop bij, dus nooit duurder en hier strikt
    # goedkoper dan de nulmeting.
    assert self_cons.optimized_cost_eur < no_smart.optimized_cost_eur
    assert no_smart.optimized_import_kwh == pytest.approx(4.0)
    assert self_cons.optimized_import_kwh == pytest.approx(4.0)


def test_self_consumption_without_grid_charge_equals_no_smart_control(tmp_path) -> None:
    rows = [
        *[{"import_price_eur_kwh": 0.05, "baseload_kwh": 0.0} for _ in range(4)],
        *[{"import_price_eur_kwh": 0.30, "baseload_kwh": 2.0, "grid_import_kwh": 2.0, "cost_eur": 0.60} for _ in range(4)],
    ]
    store, start = _store_with_intervals(tmp_path, rows)
    config = _self_consumption_config()
    config.battery.allow_grid_charge = False

    no_smart = run_no_smart_control(store, config, start, start + timedelta(hours=2))
    self_cons = run_self_consumption(store, config, start, start + timedelta(hours=2))

    assert self_cons.optimized_cost_eur == pytest.approx(no_smart.optimized_cost_eur)


def test_preset_comparison_savings_are_relative_to_baseline(tmp_path) -> None:
    rows = [
        *[{"import_price_eur_kwh": 0.05, "baseload_kwh": 0.0} for _ in range(4)],
        *[{"import_price_eur_kwh": 0.30, "baseload_kwh": 2.0, "grid_import_kwh": 2.0, "cost_eur": 0.60} for _ in range(4)],
    ]
    store, start = _store_with_intervals(tmp_path, rows)
    config = _self_consumption_config()

    results = compare_presets(store, config, start, start + timedelta(hours=2))
    by_key = dict(results)

    baseline = by_key[NO_SMART_CONTROL].optimized_cost_eur
    # De nulmeting is de basis: besparing 0.
    assert by_key[NO_SMART_CONTROL].savings_eur == pytest.approx(0.0)
    # Iedere regel is uitgedrukt ten opzichte van die basis.
    for result in by_key.values():
        assert result.savings_eur == pytest.approx(baseline - result.optimized_cost_eur)
