"""Planbeleid voor de accu-uitvoermodus.

De MILP bepaalt het energieplan. Deze module markeert daarna per kwartier
*hóe* de accu wordt uitgevoerd:

* ``self_consumption``: de lokale CT-loop van de omvormer;
* ``hold``: 0 W, het net levert;
* ``setpoint``: het geplande laad-/ontlaadvermogen.

Zo staat de werkelijke actie in het plan en hoeft de runtime hem niet meer
achteraf te bedenken.
"""

from __future__ import annotations

import math
from typing import Literal

from ..domain import OptimizationInput, Plan, PlanReason, PlanSlot, StrategyName

BatteryMode = Literal["setpoint", "self_consumption", "hold"]


def battery_break_even(data: OptimizationInput, plan: Plan) -> float:
    """Prijs waarbij ontladen net niet rendabel is.

    De referentie is de goedkoopste laadprijs in het plan; zonder laadplan de
    ingestelde maximale laadprijs. Daarna komen round-tripverlies en
    degradatie erbij.
    """
    planned = [
        float(slot.price_import_eur_kwh)
        for slot in plan.slots
        if float(slot.battery_charge_w) > 1.0
    ]
    configured = max(0.0, float(data.params.battery_max_charge_price_eur_kwh))
    if planned:
        charge_price = min(planned)
        if configured > 0.0:
            charge_price = min(charge_price, configured)
    else:
        charge_price = configured
    battery = data.battery
    efficiency = float(battery.efficiency) if battery is not None else 1.0
    efficiency = max(0.05, min(1.0, efficiency))
    charge_eff = float(battery.charge_efficiency or math.sqrt(efficiency)) if battery else 1.0
    discharge_eff = float(battery.discharge_efficiency or math.sqrt(efficiency)) if battery else 1.0
    roundtrip = max(0.05, min(1.0, charge_eff * discharge_eff))
    degradation = max(0.0, float(data.params.battery_degradation_eur_kwh))
    return charge_price / roundtrip + degradation


def _mode_for_slot(
    slot: PlanSlot,
    *,
    start_soc: float | None,
    reserve: float,
    break_even: float,
) -> tuple[BatteryMode, str]:
    if float(slot.battery_charge_w) > 1.0 or slot.reason == PlanReason.GRID_CHARGE:
        return "setpoint", "laadplan"
    end_soc = slot.soc_pct if slot.soc_pct is not None else start_soc
    soc_low = min(
        value for value in (start_soc, end_soc) if value is not None
    ) if start_soc is not None or end_soc is not None else None
    if soc_low is not None and soc_low <= reserve + 0.5:
        return "hold", "accu-reserve"
    price = float(slot.price_import_eur_kwh)
    if price <= break_even:
        return "hold", f"prijs {price * 100:.1f} ct < {break_even * 100:.1f} ct"
    return "self_consumption", "lokaal eigen verbruik"


def annotate_battery_modes(plan: Plan, data: OptimizationInput) -> Plan:
    """Vul ``battery_mode`` en ``battery_reason`` per planslot.

    Alleen in de zelfconsumptie-modus met local CT. In andere gevallen blijft
    de standaard ``setpoint`` staan en volgt de accu het geplande vermogen.
    """
    if data.params.strategy is not StrategyName.SELF_CONSUMPTION:
        return plan
    if not data.params.battery_local_ct:
        return plan
    if data.battery is None or not data.params.battery_enabled:
        return plan
    break_even = battery_break_even(data, plan)
    reserve = max(
        float(data.params.battery_reserve_soc_pct),
        float(data.battery.reserve_soc_pct),
    )
    start_soc: float | None = float(data.battery.soc_pct)
    for slot in plan.slots:
        slot.battery_mode, slot.battery_reason = _mode_for_slot(
            slot,
            start_soc=start_soc,
            reserve=reserve,
            break_even=break_even,
        )
        if slot.soc_pct is not None:
            start_soc = float(slot.soc_pct)
    return plan
