"""Planner-tests voor taakrandvoorwaarden (EV niet uit accu, reserve)."""

from __future__ import annotations

import math
from datetime import date, timedelta

import pytest

from hems.core.domain import (
    BatteryState,
    EvState,
    OptimizationInput,
    OptimizationParams,
    PriceSlot,
    TimeSlot,
)
from hems.core.optimizer import optimize
from hems.core.timeutil import local_day_quarters, to_local


def build_day(
    *,
    allow_battery: bool = True,
    reserve_pct: float = 0.0,
    reserve_index: int | None = None,
    use_milp: bool = True,
    flat_price: bool = False,
) -> OptimizationInput:
    starts = local_day_quarters(date(2026, 6, 15))
    slots = [TimeSlot(start=start, end=start + timedelta(minutes=15)) for start in starts]
    prices: list[PriceSlot] = []
    pv_w: list[float] = []
    baseload_w: list[float] = []
    for start in starts:
        hour = to_local(start).hour + to_local(start).minute / 60.0
        import_price = (
            0.30
            if flat_price
            else 0.10 if hour < 7.0 else (0.35 if 17.0 <= hour < 22.0 else 0.22)
        )
        prices.append(
            PriceSlot(
                start=start,
                end=start + timedelta(minutes=15),
                import_eur_kwh=import_price,
                export_eur_kwh=0.06,
            )
        )
        pv_w.append(
            max(0.0, 5000.0 * math.sin(math.pi * (hour - 7.0) / 12.0))
            if 7.0 <= hour < 19.0
            else 0.0
        )
        baseload_w.append(300.0 + (300.0 if 7.0 <= hour < 9.0 or 17.0 <= hour < 22.0 else 0.0))
    params = OptimizationParams(
        use_milp=use_milp,
        ev_allow_battery_support=allow_battery,
        battery_reserve_until_pct=reserve_pct,
        battery_reserve_until=(
            starts[reserve_index] if reserve_index is not None else None
        ),
    )
    return OptimizationInput(
        now=starts[0],
        slots=slots,
        prices=prices,
        pv_w=pv_w,
        baseload_w=baseload_w,
        battery=BatteryState(
            soc_pct=50.0,
            capacity_kwh=10.0,
            max_charge_w=5000.0,
            max_discharge_w=5000.0,
            efficiency=0.95,
        ),
        ev=EvState(
            connected=True,
            soc_pct=30.0,
            target_soc_pct=80.0,
            departure=starts[72],
            battery_capacity_kwh=60.0,
        ),
        params=params,
    )


def ev_energy_kwh(data: OptimizationInput, plan) -> float:
    return sum(
        slot.ev_power_w * data.slots[index].duration_h / 1000.0
        for index, slot in enumerate(plan.slots)
    )


@pytest.mark.parametrize("use_milp", [True, False])
def test_ev_never_charges_from_battery_when_disabled(use_milp: bool) -> None:
    data = build_day(allow_battery=False, use_milp=use_milp, flat_price=not use_milp)
    plan = optimize(data)
    assert plan.solver != "unknown"
    ev_slots = [
        (index, slot)
        for index, slot in enumerate(plan.slots)
        if slot.ev_power_w > 10.0
    ]
    assert ev_slots, "de test heeft laadsessies nodig"
    for index, slot in ev_slots:
        house_load = data.baseload_w[index] + slot.hp_power_w
        assert slot.battery_discharge_w <= house_load + 1.0


def test_ev_battery_support_allows_discharge_and_keeps_energy() -> None:
    allowed = build_day(allow_battery=True)
    blocked = build_day(allow_battery=False)
    # Deze test isoleert het effect van accu-ondersteuning; de full-power-
    # voorkeur is een aparte optimalisatie-optie.
    allowed.params.prefer_full_power = False
    blocked.params.prefer_full_power = False
    plan_allowed = optimize(allowed)
    plan_blocked = optimize(blocked)
    assert ev_energy_kwh(allowed, plan_allowed) == pytest.approx(
        ev_energy_kwh(blocked, plan_blocked), abs=0.5
    )
    extra_allowed = max(
        (
            slot.battery_discharge_w - (allowed.baseload_w[index] + slot.hp_power_w)
            for index, slot in enumerate(plan_allowed.slots)
            if slot.ev_power_w > 10.0
        ),
        default=0.0,
    )
    extra_blocked = max(
        (
            slot.battery_discharge_w - (blocked.baseload_w[index] + slot.hp_power_w)
            for index, slot in enumerate(plan_blocked.slots)
            if slot.ev_power_w > 10.0
        ),
        default=0.0,
    )
    assert extra_allowed > 100.0
    assert extra_blocked <= 1.0


def test_reserve_until_holds_soc_floor() -> None:
    data = build_day(reserve_pct=40.0, reserve_index=72)
    plan = optimize(data)
    before = [slot.soc_pct for index, slot in enumerate(plan.slots) if index <= 72]
    assert min(value for value in before if value is not None) >= 39.9


def test_reserve_until_is_clamped_to_current_soc() -> None:
    data = build_day(reserve_pct=95.0, reserve_index=72)
    plan = optimize(data)
    before = [slot.soc_pct for index, slot in enumerate(plan.slots) if index <= 72]
    # De start-SoC is 50%; een hogere wens mag de solve niet onhaalbaar maken.
    assert min(value for value in before if value is not None) >= 49.9
    assert plan.feasible is True


def test_reserve_until_ignored_without_timestamp() -> None:
    data = build_day(reserve_pct=95.0, reserve_index=None)
    plan = optimize(data)
    assert plan.feasible is True


def test_heuristic_respects_reserve_floor() -> None:
    data = build_day(reserve_pct=40.0, reserve_index=72, use_milp=False, flat_price=True)
    plan = optimize(data)
    before = [slot.soc_pct for index, slot in enumerate(plan.slots) if index <= 72]
    assert min(value for value in before if value is not None) >= 39.9


def test_heuristic_clamps_reserve_to_start_soc() -> None:
    data = build_day(reserve_pct=95.0, reserve_index=72, use_milp=False, flat_price=True)
    plan = optimize(data)
    before = [slot.soc_pct for index, slot in enumerate(plan.slots) if index <= 72]
    assert min(value for value in before if value is not None) >= 49.9
