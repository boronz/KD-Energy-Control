"""Tests voor het accu-planbeleid (zelfconsumptie = lokale CT + netladen)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from hems.core.domain import (
    BatteryState,
    OptimizationInput,
    OptimizationParams,
    Plan,
    PlanReason,
    PlanSlot,
    PriceSlot,
    StrategyName,
    TimeSlot,
)
from hems.core.optimizer.battery_policy import annotate_battery_modes, battery_break_even


def _data(
    slots: list[PlanSlot],
    *,
    soc_pct: float = 60.0,
    reserve_pct: float = 10.0,
    max_charge_price: float = 0.10,
    target_kwh: float = 5.0,
    strategy: StrategyName = StrategyName.SELF_CONSUMPTION,
) -> OptimizationInput:
    times = [TimeSlot(start=slot.start, end=slot.end) for slot in slots]
    prices = [
        PriceSlot(
            start=slot.start,
            end=slot.end,
            import_eur_kwh=slot.price_import_eur_kwh,
            export_eur_kwh=slot.price_export_eur_kwh,
        )
        for slot in slots
    ]
    return OptimizationInput(
        now=slots[0].start,
        slots=times,
        prices=prices,
        battery=BatteryState(
            soc_pct=soc_pct,
            capacity_kwh=10.0,
            reserve_soc_pct=reserve_pct,
            efficiency=0.95,
        ),
        params=OptimizationParams(
            strategy=strategy,
            battery_enabled=True,
            battery_reserve_soc_pct=reserve_pct,
            battery_max_charge_price_eur_kwh=max_charge_price,
            battery_degradation_eur_kwh=0.02,
            battery_target_kwh=target_kwh,
        ),
    )


def _plan(slots: list[PlanSlot]) -> Plan:
    return Plan(
        plan_id="policy-test",
        strategy=StrategyName.SELF_CONSUMPTION,
        horizon_start=slots[0].start,
        horizon_end=slots[-1].end,
        slots=slots,
    )


def _slot(start: datetime, **kwargs) -> PlanSlot:
    return PlanSlot(start=start, end=start + timedelta(minutes=15), **kwargs)


def test_local_ct_is_the_default() -> None:
    start = datetime(2026, 12, 11, 18, 0, tzinfo=UTC)
    slot = _slot(start, battery_discharge_w=1000.0, price_import_eur_kwh=0.30, soc_pct=58.0)
    data = _data([slot])
    plan = annotate_battery_modes(_plan([slot]), data)
    assert plan.slots[0].battery_mode == "self_consumption"
    assert "lokaal" in plan.slots[0].battery_reason


def test_a_planned_charge_is_a_setpoint() -> None:
    start = datetime(2026, 12, 11, 18, 0, tzinfo=UTC)
    slot = _slot(
        start,
        battery_charge_w=2000.0,
        price_import_eur_kwh=0.05,
        reason=PlanReason.GRID_CHARGE,
        soc_pct=62.0,
    )
    plan = annotate_battery_modes(_plan([slot]), _data([slot]))
    assert plan.slots[0].battery_mode == "setpoint"
    assert plan.slots[0].battery_reason == "laadplan"


def test_without_a_charge_target_everything_is_local_ct() -> None:
    start = datetime(2026, 12, 11, 18, 0, tzinfo=UTC)
    slot = _slot(
        start,
        battery_charge_w=2000.0,
        price_import_eur_kwh=0.05,
        reason=PlanReason.GRID_CHARGE,
        soc_pct=62.0,
    )
    data = _data([slot], target_kwh=0.0)
    plan = annotate_battery_modes(_plan([slot]), data)
    # Zonder voorspeld tekort wordt er niet bijgeladen: de omvormer regelt.
    assert plan.slots[0].battery_mode == "self_consumption"
    assert plan.slots[0].battery_reason == "zon dekt de vraag"


def test_the_local_ct_flag_is_no_longer_required() -> None:
    start = datetime(2026, 12, 11, 18, 0, tzinfo=UTC)
    slot = _slot(start, battery_discharge_w=1000.0, price_import_eur_kwh=0.30, soc_pct=58.0)
    data = _data([slot])
    data.params.battery_local_ct = False
    plan = annotate_battery_modes(_plan([slot]), data)
    assert plan.slots[0].battery_mode == "self_consumption"


def test_non_self_consumption_strategy_is_untouched() -> None:
    start = datetime(2026, 12, 11, 18, 0, tzinfo=UTC)
    slot = _slot(start, battery_discharge_w=1000.0, price_import_eur_kwh=0.30, soc_pct=58.0)
    data = _data([slot], strategy=StrategyName.COST_MINIMIZATION)
    plan = annotate_battery_modes(_plan([slot]), data)
    assert plan.slots[0].battery_mode == "setpoint"


def test_optimizer_output_contains_the_planned_battery_mode() -> None:
    from hems.core.optimizer import optimize

    start = datetime(2026, 12, 11, 18, 0, tzinfo=UTC)
    slots = [
        PlanSlot(
            start=start + timedelta(minutes=15 * index),
            end=start + timedelta(minutes=15 * (index + 1)),
            price_import_eur_kwh=0.30,
            battery_discharge_w=1000.0,
            soc_pct=60.0 - index,
        )
        for index in range(4)
    ]
    data = _data(slots, max_charge_price=0.10)
    data.params.use_milp = False
    plan = optimize(data)
    assert plan.slots
    assert all(slot.battery_mode == "self_consumption" for slot in plan.slots)
    assert all(slot.battery_reason == "lokaal eigen verbruik" for slot in plan.slots)


def test_break_even_still_computable() -> None:
    start = datetime(2026, 12, 11, 18, 0, tzinfo=UTC)
    slot = _slot(start, battery_discharge_w=1000.0, price_import_eur_kwh=0.30, soc_pct=58.0)
    data = _data([slot])
    plan = annotate_battery_modes(_plan([slot]), data)
    assert battery_break_even(data, plan) > 0.0
