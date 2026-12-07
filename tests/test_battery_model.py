from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from hems.core.domain import (
    BatteryState,
    OptimizationInput,
    OptimizationParams,
    PriceSlot,
    TimeSlot,
)
from hems.core.optimizer import optimize
from hems.core.timeutil import UTC


def _case(
    *,
    terminal_value: float | None,
    charge_efficiency: float | None = None,
    discharge_efficiency: float | None = None,
) -> OptimizationInput:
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
            soc_pct=50.0,
            capacity_kwh=10.0,
            max_charge_w=5000.0,
            max_discharge_w=5000.0,
            efficiency=0.95,
            charge_efficiency=charge_efficiency,
            discharge_efficiency=discharge_efficiency,
        ),
        params=OptimizationParams(
            battery_allow_grid_charge=True,
            battery_grid_charge_tax_ack=True,
            battery_allow_export=False,
            battery_degradation_eur_kwh=0.0,
            battery_terminal_value_eur_kwh=terminal_value,
            use_milp=True,
        ),
    )


def test_terminal_value_keeps_energy_above_reserve() -> None:
    without_value = _case(terminal_value=0.0)
    with_value = _case(terminal_value=1.0)

    plan_without = optimize(without_value)
    plan_with = optimize(with_value)

    end_without = plan_without.slots[-1].soc_pct
    end_with = plan_with.slots[-1].soc_pct
    assert end_without is not None
    assert end_with is not None
    assert end_with > end_without + 1.0


def test_split_efficiencies_are_used_in_soc_trajectory() -> None:
    data = _case(
        terminal_value=0.0,
        charge_efficiency=0.5,
        discharge_efficiency=1.0,
    )
    plan = optimize(data)

    soc_kwh = 5.0
    for slot in plan.slots:
        soc_kwh += (
            0.5 * slot.battery_charge_w * slot.duration_h / 1000.0
            - slot.battery_discharge_w * slot.duration_h / 1000.0
        )
        assert slot.soc_pct == pytest.approx(soc_kwh / 10.0 * 100.0, abs=1e-5)
