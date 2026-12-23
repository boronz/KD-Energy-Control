"""Lineair MILP voor één MPC-horizon.

De implementatie gebruikt cvxpy met HiGHS. De doelfunctie en alle
randvoorwaarden zijn lineair; er wordt dus **geen** gemengd-integer
kwadratisch probleem aan HiGHS aangeboden. Hulptemperaturen en
eventuele zachte EV-tekorten zijn gewone lineaire hulpvariabelen.

Aannames:

* Vermogens zijn watt, energie kWh en tijdstippen UTC.
* De warmtepomp regelt alleen ruimteverwarming. Warm tapwater wordt niet
  gemodelleerd en dus ook nooit onderbroken; een eventueel buffervat wordt
  als constantelast beschouwd.
* De thermische constante (4000 Wh/K) en tijdconstante (96 h) zijn bewust
  eenvoudig en conservatief; zonder weersvoorspelling gebruiken we
  ``thermal.outdoor_temp_c`` of 8 °C.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any

import cvxpy as cp
import numpy as np
from numpy.typing import NDArray

from hems.core.domain import OptimizationInput, TimeSlot
from hems.core.optimizer.strategies import DispatchResult, Strategy
from hems.core.timeutil import ensure_utc

FloatArray = NDArray[np.float64]
BoolArray = NDArray[np.bool_]

THERMAL_CAPACITY_WH_PER_K = 4000.0
THERMAL_TAU_H = 96.0
DEFAULT_OUTDOOR_C = 8.0
EPS = 1e-9
#: Tie-break in de doelfunctie: binnen een vlak prijsplateau zijn veel
#: oplossingen even duur en koos de solver elke run andere kwartieren,
#: waardoor het plan in de UI per solve versprong. Dit gewicht (ver onder
#: elk betekenisvol prijsverschil) breekt alleen gelijkspel: de accu laadt zo
#: vroeg mogelijk en ontlaadt zo laat mogelijk binnen gelijke prijzen.
TIE_BREAK_EUR_KWH = 1e-5


class MilpFailure(RuntimeError):
    """De MILP kon geen bruikbare oplossing leveren."""


@dataclass(frozen=True, slots=True)
class _Limits:
    max_import_w: float
    max_export_w: float
    fuse_w: float


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _as_float_array(values: list[float], count: int) -> FloatArray:
    if not values:
        return np.zeros(count, dtype=float)
    array = np.asarray(values, dtype=float).reshape(-1)
    array = np.nan_to_num(array, nan=0.0, posinf=0.0, neginf=0.0)
    return np.maximum(array, 0.0)


def _limits(params: Any) -> _Limits:
    phases = max(1, int(params.grid_phases))
    voltage = max(1.0, float(params.grid_voltage_v))
    fuse_a = max(0.0, float(params.grid_fuse_a) - float(params.grid_safety_margin_a))
    fuse_w = fuse_a * phases * voltage
    max_import = fuse_w
    if params.max_grid_import_w is not None:
        max_import = min(max_import, max(0.0, float(params.max_grid_import_w)))
    max_export = fuse_w
    if params.max_grid_export_w is not None:
        max_export = min(max_export, max(0.0, float(params.max_grid_export_w)))
    return _Limits(max_import_w=max_import, max_export_w=max_export, fuse_w=fuse_w)


def _phase_allocations(
    power: cp.Expression,
    *,
    phase: int | None,
    phases: int,
    grid_phases: int,
) -> list[Any]:
    """Verdeel een vermogen over fasen; onbekend/3-fase wordt gelijkmatig verdeeld."""
    if grid_phases <= 1:
        return [power]
    if phase is not None and phases == 1 and 1 <= phase <= grid_phases:
        return [power if index == phase - 1 else 0.0 for index in range(grid_phases)]
    return [power / grid_phases for _ in range(grid_phases)]


def _battery_terminal_pct(params: Any) -> float:
    """Eind-SoC die de accu minimaal moet vasthouden (de reserve)."""
    min_pct = _clamp(float(params.battery_min_soc_pct), 0.0, 100.0)
    max_pct = _clamp(float(params.battery_max_soc_pct), min_pct, 100.0)
    reserve = _clamp(float(params.battery_reserve_soc_pct), min_pct, max_pct)
    return _clamp(reserve, min_pct, max_pct)


def _eligible_ev_slots(slots: list[TimeSlot], departure: Any) -> tuple[BoolArray, int, float]:
    """Bepaal laadbare slots, deadline-index en horizonfractie.

    Valt het vertrek buiten de horizon, dan wordt de benodigde energie naar
    rato van de beschikbare horizontijd bepaald. Zo hoeft de auto in een
    korte MPC-horizon niet onnodig volgeladen te worden.
    """
    count = len(slots)
    if departure is None:
        return np.ones(count, dtype=bool), count - 1, 1.0

    horizon_start = slots[0].start
    horizon_end = slots[-1].end
    if departure >= horizon_end:
        total_s = (departure - horizon_start).total_seconds()
        horizon_s = (horizon_end - horizon_start).total_seconds()
        fraction = 1.0 if total_s <= 0.0 else _clamp(horizon_s / total_s, 0.0, 1.0)
        return np.ones(count, dtype=bool), count - 1, fraction

    eligible = np.asarray([slot.end <= departure for slot in slots], dtype=bool)
    indices = np.flatnonzero(eligible)
    deadline = int(indices[-1]) if indices.size else -1
    return eligible, deadline, 1.0


def _add_hp_runtime_constraints(
    hp_on: cp.Variable,
    count: int,
    min_run: int,
    min_off: int,
    initial_on: bool,
    constraints: list[cp.Constraint],
) -> None:
    """Minimum aan/uit-tijden met alleen de bestaande binaire variabele."""
    min_run = max(0, int(min_run))
    min_off = max(0, int(min_off))
    if count == 0:
        return

    for slot in range(count):
        if slot == 0:
            start_expr = 0.0 if initial_on else hp_on[0]
            shut_expr = (1.0 - hp_on[0]) if initial_on else 0.0
        else:
            start_expr = hp_on[slot] - hp_on[slot - 1]
            shut_expr = hp_on[slot - 1] - hp_on[slot]

        for offset in range(1, min_run):
            if slot + offset < count:
                constraints.append(start_expr <= hp_on[slot + offset])
        for offset in range(1, min_off):
            if slot + offset < count:
                constraints.append(shut_expr <= 1.0 - hp_on[slot + offset])


def _max_constraint_violation(problem: cp.Problem) -> float | None:
    """Grootste schending van de constraints, of ``None`` als dit niet kan."""
    worst = 0.0
    try:
        for constraint in problem.constraints:
            violation = constraint.violation()
            if violation is None:
                return None
            values = np.asarray(violation, dtype=float)
            if values.size == 0:
                continue
            if not np.all(np.isfinite(values)):
                return None
            worst = max(worst, float(np.max(values)))
    except Exception:
        return None
    return worst


def _has_usable_incumbent(problem: cp.Problem) -> bool:
    """True als de solver bij een time-out een haalbare oplossing achterliet."""
    if problem.value is None:
        return False
    if any(variable.value is None for variable in problem.variables()):
        return False
    violation = _max_constraint_violation(problem)
    return violation is not None and violation <= 1e-4


def _solve_problem(problem: cp.Problem, params: Any) -> list[str]:
    """Los het probleem op en retourneer eventuele waarschuwingen.

    HiGHS noemt de MIP-gap ``mip_rel_gap``. We proberen eerst de generieke
    naam ``mip_gap`` uit de opdracht, daarna de HiGHS-naam en uiteindelijk
    zonder opties. Een ``TypeError`` of ``ValueError`` betekent dat deze
    solver de kwargs niet accepteert; dan vallen we terug.
    """
    time_limit = max(0.1, float(params.time_limit_s))
    mip_gap = _clamp(float(params.mip_gap), 0.0, 1.0)
    attempts: list[dict[str, Any]] = [
        {"solver": cp.HIGHS, "verbose": False, "time_limit": time_limit, "mip_gap": mip_gap},
        {"solver": cp.HIGHS, "verbose": False, "time_limit": time_limit, "mip_rel_gap": mip_gap},
        {"solver": cp.HIGHS, "verbose": False, "time_limit": time_limit},
        {"solver": cp.HIGHS, "verbose": False},
        {"solver": cp.HIGHS},
    ]
    last_error: Exception | None = None
    for kwargs in attempts:
        try:
            problem.solve(**kwargs)
            break
        except (TypeError, ValueError) as exc:
            last_error = exc
            continue
    else:
        raise MilpFailure(f"solver-aanroep mislukt: {last_error}") from last_error

    status = problem.status
    if status in {
        cp.INFEASIBLE,
        cp.INFEASIBLE_INACCURATE,
        cp.UNBOUNDED,
        cp.UNBOUNDED_INACCURATE,
    }:
        raise MilpFailure(f"MILP-status {status}")
    if status == cp.USER_LIMIT:
        if _has_usable_incumbent(problem):
            return [
                "Tijdslimiet bereikt; de beste haalbare oplossing is gebruikt "
                "(niet gegarandeerd optimaal)."
            ]
        raise MilpFailure("tijdslimiet bereikt zonder haalbare oplossing")
    if status not in {cp.OPTIMAL, cp.OPTIMAL_INACCURATE}:
        raise MilpFailure(f"MILP-status {status}")
    if status == cp.OPTIMAL_INACCURATE:
        return ["MILP-oplossing is numeriek inaccurate; controleren voor uitvoering."]
    return []


def _vector(variable: cp.Variable, count: int) -> FloatArray:
    value = variable.value
    if value is None:
        raise MilpFailure("solver gaf geen variabelewaarden")
    array = np.asarray(value, dtype=float).reshape(-1)
    if array.size != count:
        raise MilpFailure("solver gaf een onverwachte vectorlengte")
    if not np.all(np.isfinite(array)):
        raise MilpFailure("solver gaf niet-eindige variabelewaarden")
    array = np.where(np.abs(array) < 1e-7, 0.0, array)
    return np.maximum(array, 0.0)


def _bool_vector(variable: cp.Variable, count: int) -> BoolArray:
    value = variable.value
    if value is None:
        raise MilpFailure("solver gaf geen binaire waarden")
    array = np.asarray(value, dtype=float).reshape(-1)
    if array.size != count:
        raise MilpFailure("solver gaf een onverwachte binaire vector")
    return array > 0.5


def _soc_from_variable(soc_kwh: cp.Variable, capacity_kwh: float, count: int) -> FloatArray:
    value = soc_kwh.value
    if value is None:
        raise MilpFailure("solver gaf geen SoC-waarden")
    array = np.asarray(value, dtype=float).reshape(-1)
    if array.size != count + 1:
        raise MilpFailure("solver gaf een onverwachte SoC-vector")
    percentages = np.clip(array[1:] / capacity_kwh * 100.0, 0.0, 100.0)
    return percentages


def solve_milp(data: OptimizationInput, strategy: Strategy) -> DispatchResult:
    """Bouw en los het lineaire MILP op; gooi :class:`MilpFailure` bij falen."""
    params = data.params
    profile = strategy.profile(params)
    count = len(data.slots)
    if count == 0:
        empty = np.zeros(0, dtype=float)
        return DispatchResult(
            grid_import_w=empty,
            grid_export_w=empty.copy(),
            battery_charge_w=empty.copy(),
            battery_discharge_w=empty.copy(),
            ev_power_w=empty.copy(),
            hp_power_w=empty.copy(),
            curtail_w=empty.copy(),
            ev_connected=np.zeros(0, dtype=bool),
            hp_on=np.zeros(0, dtype=bool),
            feasible=False,
            solver="cvxpy-HIGHS",
            warnings=["Lege horizon: geen slots om te optimaliseren."],
        )

    dt_h = np.asarray([slot.duration_h for slot in data.slots], dtype=float)
    pv_w = _as_float_array(data.pv_w, count)
    baseload_w = _as_float_array(data.baseload_w, count)
    import_price = np.nan_to_num(
        np.asarray([price.import_eur_kwh for price in data.prices], dtype=float),
        nan=0.0,
        posinf=0.0,
        neginf=0.0,
    )
    export_price = np.nan_to_num(
        np.asarray([price.export_eur_kwh for price in data.prices], dtype=float),
        nan=0.0,
        posinf=0.0,
        neginf=0.0,
    )
    limits = _limits(params)
    warnings: list[str] = []

    # --- variabelen -----------------------------------------------------
    grid_import = cp.Variable(count, nonneg=True)
    grid_export = cp.Variable(count, nonneg=True)
    battery_charge = cp.Variable(count, nonneg=True)
    battery_discharge = cp.Variable(count, nonneg=True)
    ev_power = cp.Variable(count, nonneg=True)
    hp_power = cp.Variable(count, nonneg=True)
    curtail = cp.Variable(count, nonneg=True)
    grid_importing = cp.Variable(count, boolean=True)
    battery_charging_mode = cp.Variable(count, boolean=True)
    ev_on = cp.Variable(count, boolean=True)
    hp_on = cp.Variable(count, boolean=True)
    ev_full_power_w = 0.0

    constraints: list[cp.Constraint] = []

    # --- net en vermogensbalans ----------------------------------------
    constraints.extend(
        [
            grid_import <= limits.max_import_w,
            grid_export <= limits.max_export_w,
            grid_import <= max(limits.max_import_w, limits.max_export_w, 1.0) * grid_importing,
            grid_export
            <= max(limits.max_import_w, limits.max_export_w, 1.0) * (1.0 - grid_importing),
            grid_export <= pv_w + battery_discharge,
            curtail <= pv_w,
        ]
    )
    if not params.allow_export:
        constraints.append(grid_export == 0)
    elif not params.battery_allow_export or profile.battery_no_export:
        # Alleen PV-overschot mag naar het net; de accu dekt uitsluitend
        # eigen verbruik. Zo blijft het lokale zero-exportgedrag van de
        # omvormer leidend voor de accu.
        constraints.append(grid_export <= pv_w)
    if not params.allow_curtailment:
        constraints.append(curtail == 0)

    constraints.append(
        grid_import
        - grid_export
        + (pv_w - curtail)
        + battery_discharge
        == baseload_w + ev_power + hp_power + battery_charge
    )

    # --- accu -----------------------------------------------------------
    battery = data.battery
    use_battery = battery is not None and params.battery_enabled and battery.online
    soc_kwh: cp.Variable | None = None
    terminal_kwh: cp.Expression | None = None
    eta_discharge = 1.0
    battery_max_discharge_w = 0.0
    if use_battery and battery is not None:
        capacity = max(0.1, float(battery.capacity_kwh))
        efficiency = _clamp(float(battery.efficiency), 0.05, 1.0)
        round_trip_eta = float(np.sqrt(efficiency))
        eta_charge = _clamp(
            float(battery.charge_efficiency)
            if battery.charge_efficiency is not None
            else round_trip_eta,
            0.05,
            1.0,
        )
        eta_discharge = _clamp(
            float(battery.discharge_efficiency)
            if battery.discharge_efficiency is not None
            else round_trip_eta,
            0.05,
            1.0,
        )
        max_charge = max(0.0, float(battery.max_charge_w))
        max_discharge = max(0.0, float(battery.max_discharge_w))
        battery_max_discharge_w = max_discharge
        min_pct = _clamp(float(params.battery_min_soc_pct), 0.0, 100.0)
        max_pct = _clamp(float(params.battery_max_soc_pct), min_pct, 100.0)
        terminal_pct = _battery_terminal_pct(params)
        soc_min_kwh = min_pct / 100.0 * capacity
        soc_max_kwh = max_pct / 100.0 * capacity
        terminal_floor_kwh = terminal_pct / 100.0 * capacity
        soc_kwh = cp.Variable(count + 1, nonneg=True)
        terminal_kwh = soc_kwh[count] - terminal_floor_kwh

        # Een startsoc boven max_pct (bijv. vlak na een LFP-kalibratie naar
        # 100 %) wordt niet stilzwijgend naar max_pct geklemd: de planner
        # ontlaadt het surplus binnen een paar slots weer naar max_pct.
        raw_start_pct = _clamp(float(battery.soc_pct), min_pct, 100.0)
        surplus_kwh = max(0.0, (raw_start_pct - max_pct) / 100.0 * capacity)
        if surplus_kwh > 0.0 and max_discharge > 0.0:
            soc_start_kwh = raw_start_pct / 100.0 * capacity
            discharge_per_slot_kwh = max(
                0.01, max_discharge * float(dt_h[0]) / 1000.0 * eta_discharge
            )
            grace_slots = min(count, math.ceil(surplus_kwh / discharge_per_slot_kwh))
        else:
            soc_start_kwh = _clamp(raw_start_pct, min_pct, max_pct) / 100.0 * capacity
            grace_slots = 0

        constraints.extend(
            [
                soc_kwh >= soc_min_kwh,
                soc_kwh[0] == soc_start_kwh,
                soc_kwh[count] >= terminal_floor_kwh,
                battery_charge <= max_charge * battery_charging_mode,
                battery_discharge <= max_discharge * (1.0 - battery_charging_mode),
            ]
        )
        if grace_slots > 0:
            constraints.append(soc_kwh[grace_slots:] <= soc_max_kwh)
        else:
            constraints.append(soc_kwh <= soc_max_kwh)
        if profile.battery_no_discharge:
            # Eigen verbruik wordt door de omvormer zelf geregeld; de HEMS
            # mag de accu alleen laden en nooit via een setpoint ontladen.
            constraints.append(battery_discharge == 0)
        reserve_until_pct = _clamp(
            float(params.battery_reserve_until_pct), 0.0, 100.0
        )
        if reserve_until_pct > 0.0 and params.battery_reserve_until is not None:
            # Een taak mag de accu niet onder een vloer laten zakken tot een
            # tijdstip. De vloer wordt begrensd door de huidige SoC, zodat een
            # onhaalbare wens nooit de hele solve infeasible maakt.
            until = ensure_utc(params.battery_reserve_until)
            floor_kwh = min(reserve_until_pct, raw_start_pct) / 100.0 * capacity
            for reserve_index, reserve_slot in enumerate(data.slots):
                if ensure_utc(reserve_slot.start) >= until:
                    break
                constraints.append(soc_kwh[reserve_index + 1] >= floor_kwh)
        for slot in range(count):
            constraints.append(
                soc_kwh[slot + 1]
                == soc_kwh[slot]
                + (eta_charge * battery_charge[slot] - battery_discharge[slot] / eta_discharge)
                * dt_h[slot]
                / 1000.0
            )
        grid_charge_allowed = bool(
            params.battery_allow_grid_charge and params.battery_grid_charge_tax_ack
        )
        if not grid_charge_allowed:
            # Geen netladen: laden mag alleen uit PV-overschot komen.
            constraints.append(battery_charge <= pv_w)
        else:
            # Netladen alleen onder de ingestelde maximumprijs en/of de
            # prijsgrens van het dynamische doel; PV laden mag altijd. Zo kan
            # een doel niet tegen elke prijs worden gehaald.
            caps = [
                float(value)
                for value in (
                    params.battery_max_charge_price_eur_kwh,
                    params.battery_target_max_price_eur_kwh,
                )
                if float(value) > 0.0
            ]
            if caps:
                allowed = (import_price <= min(caps) + 1e-9).astype(float)
                constraints.append(battery_charge <= pv_w + max_charge * allowed)
    else:
        constraints.extend([battery_charge == 0, battery_discharge == 0])

    degradation_cost = max(0.0, float(params.battery_degradation_eur_kwh))
    terminal_value_eur_kwh = 0.0
    if terminal_kwh is not None:
        configured_terminal = params.battery_terminal_value_eur_kwh
        if configured_terminal is None:
            recent_price = float(np.median(import_price[-4:])) if count else 0.0
            terminal_value_eur_kwh = max(0.0, recent_price * eta_discharge - degradation_cost)
        else:
            terminal_value_eur_kwh = max(0.0, float(configured_terminal))

    # --- EV -------------------------------------------------------------
    ev = data.ev
    use_ev = ev is not None and params.ev_enabled and bool(ev.connected)
    ev_soc_kwh: cp.Variable | None = None
    ev_soc_pct_values: FloatArray | None = None
    ev_connected_values = np.zeros(count, dtype=bool)
    ev_deficit: cp.Variable | None = None
    ev_soft_penalty = 0.0

    if use_ev and ev is not None:
        capacity_ev = float(params.ev_battery_capacity_kwh)
        if capacity_ev <= 0.0:
            capacity_ev = max(0.1, float(ev.battery_capacity_kwh))
        capacity_ev = max(0.1, capacity_ev)
        eta_ev = _clamp(float(params.ev_charge_efficiency), 0.05, 1.0)
        soc_start_pct = _clamp(float(ev.soc_pct or 0.0), 0.0, 100.0)
        target_pct = _clamp(float(params.ev_target_soc_pct), 0.0, 100.0)
        max_power = max(
            0.0,
            float(params.ev_max_current_a)
            * float(params.ev_voltage_v)
            * max(1, int(params.ev_phases)),
        )
        min_power = max(
            0.0,
            float(params.ev_min_current_a)
            * float(params.ev_voltage_v)
            * max(1, int(params.ev_phases)),
        )
        if max_power <= 0.0:
            constraints.extend([ev_power == 0, ev_on == 0])
            use_ev = False
        else:
            min_power = min(min_power, max_power)
            ev_full_power_w = max_power
            eligible, deadline, fraction = _eligible_ev_slots(data.slots, ev.departure)
            ev_connected_values = eligible & use_ev
            for slot in range(count):
                if not eligible[slot]:
                    constraints.extend([ev_power[slot] == 0, ev_on[slot] == 0])
            constraints.extend(
                [
                    ev_power <= max_power * ev_on,
                    ev_power >= min_power * ev_on,
                ]
            )
            minimum_pct = (
                _clamp(float(params.ev_minimum_soc_pct), 0.0, 100.0)
                if ev.soc_pct is not None
                else 0.0
            )
            minimum_stored = max(0.0, (minimum_pct - soc_start_pct) / 100.0 * capacity_ev)
            if minimum_stored > 1e-6 and max_power > 0.0:
                # Tibber/externe slimladers laden bij aansluiten onder de
                # minimum-SoC direct op vol vermogen, ongeacht de prijs. Model
                # dat als vaste last in de eerste geschikte kwartieren, zodat
                # de batterij en zekeringplanning er rekening mee houden.
                remaining_minimum = minimum_stored
                for slot in range(count):
                    if not eligible[slot]:
                        continue
                    slot_energy = max_power * eta_ev * float(dt_h[slot]) / 1000.0
                    if slot_energy <= 0.0:
                        continue
                    constraints.extend(
                        [ev_power[slot] == max_power, ev_on[slot] == 1]
                    )
                    remaining_minimum -= slot_energy
                    if remaining_minimum <= 1e-9:
                        break
                warnings.append(
                    "EV onder minimum-SoC: direct laden tot "
                    f"{minimum_pct:.0f}% meegenomen in de planning."
                )
            soc_start_kwh = soc_start_pct / 100.0 * capacity_ev
            needed_stored = max(0.0, (target_pct - soc_start_pct) / 100.0 * capacity_ev)
            required_stored = needed_stored * fraction
            ev_soc_kwh = cp.Variable(count + 1, nonneg=True)
            constraints.extend(
                [
                    ev_soc_kwh >= 0,
                    ev_soc_kwh <= capacity_ev,
                    ev_soc_kwh[0] == soc_start_kwh,
                ]
            )
            for slot in range(count):
                constraints.append(
                    ev_soc_kwh[slot + 1]
                    == ev_soc_kwh[slot] + eta_ev * ev_power[slot] * dt_h[slot] / 1000.0
                )

            delivered = (
                ev_soc_kwh[deadline + 1] - soc_start_kwh if deadline >= 0 else cp.Constant(0.0)
            )
            max_deliverable_stored = float(
                np.sum(max_power * eta_ev * dt_h[eligible] / 1000.0)
            )
            if (
                profile.ev_deadline_hard
                and required_stored > max_deliverable_stored + 1e-6
            ):
                # Een onhaalbare harde EV-deadline mag de hele MILP niet
                # infeasible maken. Laat het doel zacht worden en meld het.
                profile = replace(profile, ev_deadline_hard=False)
                warnings.append(
                    "EV-doel niet haalbaar binnen de deadline: "
                    f"maximaal {max_deliverable_stored:.1f} kWh beschikbaar, "
                    f"{required_stored:.1f} kWh nodig; zacht doel gebruikt."
                )
            if profile.ev_deadline_hard:
                constraints.append(delivered >= required_stored)
            else:
                ev_deficit = cp.Variable(nonneg=True)
                constraints.append(ev_deficit >= required_stored - delivered)
                ev_soft_penalty = profile.ev_soft_penalty_eur_kwh
    else:
        constraints.extend([ev_power == 0, ev_on == 0])
        if ev is not None:
            ev_soc_pct_values = np.full(count, _clamp(float(ev.soc_pct or 0.0), 0.0, 100.0))

    if use_ev and use_battery and not bool(params.ev_allow_battery_support):
        # Geen accu naar de auto: tijdens een laadblok mag de accu maximaal
        # het huis (baseload + warmtepomp) voeden. Zo kan de accu het huis
        # blijven ondersteunen zonder de auto te laden.
        for slot in range(count):
            constraints.append(
                battery_discharge[slot]
                <= baseload_w[slot]
                + hp_power[slot]
                + battery_max_discharge_w * (1.0 - ev_on[slot])
            )

    # --- warmtepomp en thermisch RC-model -------------------------------
    thermal = data.thermal
    use_hp = bool(params.heat_pump_enabled) and thermal is not None
    thermal_slacks: list[cp.Variable] = []
    thermal_penalty = 0.0
    if bool(params.heat_pump_enabled) and thermal is None:
        warnings.append("Warmtepomp ingeschakeld maar thermische toestand ontbreekt; pomp uit.")
    if use_hp and thermal is not None:
        min_hp = max(0.0, float(params.heat_pump_min_w))
        max_hp = max(min_hp, float(params.heat_pump_max_w))
        if max_hp <= 0.0:
            constraints.extend([hp_power == 0, hp_on == 0])
            use_hp = False
        else:
            constraints.extend(
                [
                    hp_power <= max_hp * hp_on,
                    hp_power >= min_hp * hp_on,
                ]
            )
            _add_hp_runtime_constraints(
                hp_on,
                count,
                int(params.heat_pump_min_run_slots),
                int(params.heat_pump_min_off_slots),
                bool(thermal.on),
                constraints,
            )
            indoor_start = float(thermal.indoor_temp_c or thermal.setpoint_c)
            outdoor = float(
                thermal.outdoor_temp_c if thermal.outdoor_temp_c is not None else DEFAULT_OUTDOOR_C
            )
            band = max(0.1, float(profile.comfort_band_c))
            setpoint = float(thermal.setpoint_c)
            lower = setpoint - band
            upper = setpoint + band
            temperature = cp.Variable(count + 1)
            constraints.append(temperature[0] == indoor_start)
            for slot in range(count):
                constraints.append(
                    temperature[slot + 1]
                    == temperature[slot]
                    + dt_h[slot] / THERMAL_TAU_H * (outdoor - temperature[slot])
                    + dt_h[slot] * hp_power[slot] / THERMAL_CAPACITY_WH_PER_K
                )
            low_slack = cp.Variable(count, nonneg=True)
            high_slack = cp.Variable(count, nonneg=True)
            constraints.extend(
                [
                    low_slack >= lower - temperature[1:],
                    high_slack >= temperature[1:] - upper,
                ]
            )
            thermal_slacks = [low_slack, high_slack]
            thermal_penalty = profile.thermal_soft_penalty_eur_k_dt
    else:
        constraints.extend([hp_power == 0, hp_on == 0])

    # --- per-fase zekeringbewaking --------------------------------------
    if params.grid_phases > 1:
        phase_fuse_w = max(
            0.0,
            (float(params.grid_fuse_a) - float(params.grid_safety_margin_a))
            * float(params.grid_voltage_v),
        )
        phase_import_limit = min(phase_fuse_w, limits.max_import_w)
        phase_export_limit = min(phase_fuse_w, limits.max_export_w)
        phase_base = baseload_w / params.grid_phases
        phase_pv = (pv_w - curtail) / params.grid_phases
        phase_ok = True
        ev_allocations: list[Any] = [0.0 for _ in range(params.grid_phases)]
        if use_ev and ev is not None:
            ev_phases = max(1, int(ev.phases))
            if ev_phases == 1 and ev.phase is None:
                phase_ok = False
                warnings.append(
                    "Per-fase optimalisatie overgeslagen: fase van enkelfase-EV onbekend."
                )
            else:
                ev_allocations = _phase_allocations(
                    ev_power,
                    phase=ev.phase,
                    phases=ev_phases,
                    grid_phases=params.grid_phases,
                )
        if phase_ok:
            battery_phase = data.battery.phase if use_battery and data.battery is not None else None
            battery_allocations = _phase_allocations(
                battery_charge,
                phase=battery_phase,
                phases=1 if battery_phase is not None else params.grid_phases,
                grid_phases=params.grid_phases,
            )
            discharge_allocations = _phase_allocations(
                battery_discharge,
                phase=battery_phase,
                phases=1 if battery_phase is not None else params.grid_phases,
                grid_phases=params.grid_phases,
            )
            hp_phase = data.thermal.phase if use_hp and data.thermal is not None else None
            hp_allocations = _phase_allocations(
                hp_power,
                phase=hp_phase,
                phases=1 if hp_phase is not None else params.grid_phases,
                grid_phases=params.grid_phases,
            )
            for index in range(params.grid_phases):
                phase_net = (
                    phase_base[index]
                    + ev_allocations[index]
                    + hp_allocations[index]
                    + battery_allocations[index]
                    - phase_pv[index]
                    - discharge_allocations[index]
                )
                constraints.append(phase_net <= phase_import_limit)
                constraints.append(phase_net >= -phase_export_limit)

    target_slack: cp.Variable | None = None
    target_index: int | None = None
    post_target_slack: cp.Variable | None = None
    if (
        use_battery
        and soc_kwh is not None
        and float(params.battery_target_kwh) > 0.0
        and params.battery_target_index is not None
    ):
        target_index = int(min(max(0, int(params.battery_target_index)), count))
        if bool(params.battery_target_hard):
            constraints.append(soc_kwh[target_index] >= float(params.battery_target_kwh))
        else:
            target_slack = cp.Variable(nonneg=True)
            constraints.append(soc_kwh[target_index] + target_slack >= float(params.battery_target_kwh))
    if (
        use_battery
        and soc_kwh is not None
        and target_index is not None
        and params.battery_post_target_max_soc_pct is not None
    ):
        # Na een tijdelijk verhoogd doel (LFP-kalibratie) mag de accu tijdens
        # de hold boven het normale plafond blijven, maar daarna moet het
        # surplus binnen de ontlaadgrace weer naar het normale plafond.
        post_max_pct = _clamp(float(params.battery_post_target_max_soc_pct), min_pct, max_pct)
        post_max_kwh = post_max_pct / 100.0 * capacity
        if post_max_kwh < soc_max_kwh - 1e-9:
            grace = max(0, int(params.battery_post_target_grace_slots))
            cap_point = min(count, target_index + max(1, grace))
            if cap_point <= count:
                post_target_slack = cp.Variable(count + 1 - cap_point, nonneg=True)
                constraints.append(soc_kwh[cap_point:] <= post_max_kwh + post_target_slack)

    # --- doelfunctie (volledig lineair) --------------------------------
    kwh_factor = dt_h / 1000.0
    import_cost = cp.sum(cp.multiply(kwh_factor * import_price, grid_import))
    export_revenue = cp.sum(cp.multiply(kwh_factor * export_price, grid_export))
    export_penalty = cp.sum(
        cp.multiply(kwh_factor * profile.export_penalty_eur_kwh, grid_export)
    )
    degradation = cp.sum(
        cp.multiply(kwh_factor * degradation_cost, battery_discharge)
    )
    objective = import_cost - export_revenue + export_penalty + degradation
    if terminal_kwh is not None and terminal_value_eur_kwh > 0.0:
        objective -= terminal_value_eur_kwh * terminal_kwh
    if target_slack is not None:
        objective += float(params.battery_target_penalty_eur_kwh) * target_slack
    if post_target_slack is not None:
        # Zacht plafond: bij voldoende ontlaadruimte of export is het surplus
        # snel weg; als de accu door een exportbeperking niet kan ontladen,
        # blijft de solve haalbaar in plaats van infeasible.
        # ``post_target_slack`` is in kWh (niet in W), dus geen kwh_factor.
        objective += float(params.soft_constraint_penalty_eur_kwh) * cp.sum(post_target_slack)
    full_power_penalty = (
        max(0.0, float(params.full_power_penalty_eur_kwh))
        if params.prefer_full_power
        else 0.0
    )
    if full_power_penalty > 0.0 and use_ev and ev_full_power_w > 0.0:
        # Alleen de EV kent een volledige-blokvoorkeur: die heeft een echte
        # minimumstroom en laadt het efficiëntst in volle blokken. De accu
        # laadt altijd op het economisch optimale vermogen; een boete op
        # accu-deellast blokkeerde in de winter elk PV-laden onder het
        # maximale laadvermogen en kostte daarmee geld.
        ev_partial_w = ev_full_power_w * ev_on - ev_power
        objective += full_power_penalty * cp.sum(
            cp.multiply(kwh_factor, ev_partial_w)
        )
    if use_battery:
        objective += TIE_BREAK_EUR_KWH * cp.sum(
            cp.multiply(kwh_factor * np.arange(count, dtype=float), battery_charge)
        )
        objective -= TIE_BREAK_EUR_KWH * cp.sum(
            cp.multiply(kwh_factor * np.arange(count, dtype=float), battery_discharge)
        )
    if ev_deficit is not None:
        objective += ev_soft_penalty * ev_deficit
    if thermal_slacks:
        objective += thermal_penalty * cp.sum(
            cp.multiply(dt_h, thermal_slacks[0] + thermal_slacks[1])
        )

    problem = cp.Problem(cp.Minimize(objective), constraints)
    warnings.extend(_solve_problem(problem, params))
    deficit_value = (
        None
        if ev_deficit is None or ev_deficit.value is None
        else float(np.asarray(ev_deficit.value).reshape(-1)[0])
    )
    if deficit_value is not None and deficit_value > 1e-6:
        warnings.append("EV-doel niet volledig gehaald binnen de deadline (zacht doel).")

    # --- oplossing extraheren ------------------------------------------
    grid_import_value = _vector(grid_import, count)
    grid_export_value = _vector(grid_export, count)
    battery_charge_value = _vector(battery_charge, count)
    battery_discharge_value = _vector(battery_discharge, count)
    ev_power_value = _vector(ev_power, count)
    hp_power_value = _vector(hp_power, count)
    curtail_value = _vector(curtail, count)
    ev_connected_value = ev_connected_values.copy()
    hp_on_value = _bool_vector(hp_on, count) & (hp_power_value > 1e-6)

    # Numerieke marge: nooit gelijktijdig importeren/exporteren of laden/ontladen.
    both_grid = np.minimum(grid_import_value, grid_export_value)
    grid_import_value = np.maximum(0.0, grid_import_value - both_grid)
    grid_export_value = np.maximum(0.0, grid_export_value - both_grid)
    both_battery = np.minimum(battery_charge_value, battery_discharge_value)
    battery_charge_value = np.maximum(0.0, battery_charge_value - both_battery)
    battery_discharge_value = np.maximum(0.0, battery_discharge_value - both_battery)
    ev_power_value = np.where(ev_power_value < 1e-3, 0.0, ev_power_value)
    hp_power_value = np.where(hp_power_value < 1e-3, 0.0, hp_power_value)

    soc_pct = None
    if use_battery and soc_kwh is not None and battery is not None:
        soc_pct = _soc_from_variable(soc_kwh, max(0.1, float(battery.capacity_kwh)), count)
    elif battery is not None:
        soc_pct = np.full(count, _clamp(float(battery.soc_pct), 0.0, 100.0))

    if use_ev and ev_soc_kwh is not None and ev is not None:
        capacity_ev = float(params.ev_battery_capacity_kwh) or max(0.1, float(ev.battery_capacity_kwh))
        ev_soc_pct_values = _soc_from_variable(ev_soc_kwh, max(0.1, capacity_ev), count)
    elif ev_soc_pct_values is None and ev is not None:
        ev_soc_pct_values = np.full(count, _clamp(float(ev.soc_pct or 0.0), 0.0, 100.0))

    return DispatchResult(
        grid_import_w=grid_import_value,
        grid_export_w=grid_export_value,
        battery_charge_w=battery_charge_value,
        battery_discharge_w=battery_discharge_value,
        ev_power_w=ev_power_value,
        hp_power_w=hp_power_value,
        curtail_w=curtail_value,
        ev_connected=ev_connected_value,
        hp_on=hp_on_value,
        soc_pct=soc_pct,
        ev_soc_pct=ev_soc_pct_values,
        feasible=True,
        solver="cvxpy-HIGHS",
        warnings=warnings,
    )
