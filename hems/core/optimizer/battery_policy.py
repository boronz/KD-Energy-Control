"""Planbeleid voor de accu-uitvoermodus.

In de zelfconsumptie-modus is de omvormer leidend. De HEMS houdt zich er
grotendeels buiten en zet de accu per kwartier op:

* ``self_consumption``: de lokale CT-loop van de omvormer regelt eigen
  verbruik (milliseconden-snel);
* ``setpoint``: het geplande laadvermogen — alleen de goedkope netlaad-blokken
  waarmee de accu wordt bijgevuld wanneer de voorspelde zonnestroom de vraag
  niet dekt.

``hold`` (0 W) wordt hier niet meer gebruikt: die zou de omvormer juist
blokkeren en zonnestroom laten wegstromen.
"""

from __future__ import annotations

import math
from typing import Literal

from ..domain import OptimizationInput, Plan, StrategyName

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


def annotate_battery_modes(plan: Plan, data: OptimizationInput) -> Plan:
    """Vul ``battery_mode`` en ``battery_reason`` per planslot.

    Alleen in de zelfconsumptie-modus. Er is geen aparte ``local_ct``-vlag meer
    nodig: zelfconsumptie betekent per definitie dat de omvormer het zelf regelt
    en de HEMS alleen bijlaadt.
    """
    if data.params.strategy is not StrategyName.SELF_CONSUMPTION:
        return plan
    if data.battery is None or not data.params.battery_enabled:
        return plan
    has_target = float(data.params.battery_target_kwh) > 0.0
    for slot in plan.slots:
        if has_target and float(slot.battery_charge_w) > 1.0:
            slot.battery_mode = "setpoint"
            slot.battery_reason = "laadplan"
        else:
            slot.battery_mode = "self_consumption"
            slot.battery_reason = "lokaal eigen verbruik" if has_target else "zon dekt de vraag"
    return plan
