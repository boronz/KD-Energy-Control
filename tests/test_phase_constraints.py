from __future__ import annotations

from datetime import datetime, timedelta

from hems.core.domain import (
    BatteryState,
    OptimizationInput,
    OptimizationParams,
    PriceSlot,
    TimeSlot,
)
from hems.core.optimizer import optimize
from hems.core.timeutil import UTC


def _case(*, battery_phase: int | None = 1) -> OptimizationInput:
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
        baseload_w=[5000.0] * len(slots),
        battery=BatteryState(
            soc_pct=10.0,
            capacity_kwh=20.0,
            max_charge_w=10000.0,
            max_discharge_w=10000.0,
            efficiency=0.95,
            phase=battery_phase,
        ),
        params=OptimizationParams(
            battery_allow_grid_charge=True,
            battery_grid_charge_tax_ack=True,
            battery_allow_export=False,
            battery_degradation_eur_kwh=0.0,
            battery_terminal_value_eur_kwh=0.0,
            grid_phases=3,
            grid_fuse_a=25.0,
            grid_safety_margin_a=1.0,
            grid_voltage_v=230.0,
            use_milp=True,
        ),
    )


def test_single_phase_battery_is_limited_to_one_phase() -> None:
    plan = optimize(_case(battery_phase=1))

    max_charge = max(slot.battery_charge_w for slot in plan.slots)
    assert max_charge <= 24.0 * 230.0 + 1e-6


def test_unknown_battery_phase_is_treated_as_balanced() -> None:
    plan = optimize(_case(battery_phase=None))

    max_charge = max(slot.battery_charge_w for slot in plan.slots)
    # Zonder fase-informatie is 3-fase/verdeeld de veilige aanname.
    assert max_charge > 24.0 * 230.0
