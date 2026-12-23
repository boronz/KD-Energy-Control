"""Perfect-optimization backtest op historische grootboekdata.

De benchmark herspeelt een periode met de werkelijke PV-productie, baseload en
kwartierprijzen. De EV en warmtepomp worden als vaste last meegenomen (hun
werkelijke gedrag), terwijl de batterij met volledige voorkennis optimaal wordt
ingezet. Zo ontstaat een bovengrens van de haalbare besparing.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ..config import HemsConfig
from .domain import (
    BacktestResult,
    BatteryState,
    OptimizationInput,
    OptimizationParams,
    PriceSlot,
    StrategyName,
    TimeSlot,
)
from .ledger.store import LedgerStore
from .limits import planning_limit_a
from .optimizer import optimize
from .pricing.engine import TariffEngine
from .timeutil import ensure_utc, floor_to

logger = logging.getLogger(__name__)

#: De planner-modi die in de vergelijking worden doorgerekend.
PLANNER_BACKTEST_MODES: tuple[StrategyName, ...] = (
    StrategyName.COST_MINIMIZATION,
    StrategyName.SELF_CONSUMPTION,
)

#: Sleutel van de nulmeting "geen slimme sturing"; geen StrategyName, want er
#: wordt niet geoptimaliseerd.
NO_SMART_CONTROL = "no_smart_control"


def run_backtest(store: LedgerStore, config: HemsConfig, start: datetime, end: datetime) -> BacktestResult:
    start, end = floor_to(ensure_utc(start), 15), floor_to(ensure_utc(end), 15)
    rows = store.energy_intervals(start, end)
    if not rows:
        return BacktestResult(
            period_start=start,
            period_end=end,
            notes=["Geen afgesloten kwartierintervallen in deze periode."],
        )
    slots: list[TimeSlot] = []
    prices: list[PriceSlot] = []
    pv_w: list[float] = []
    fixed_load_w: list[float] = []
    actual_cost = 0.0
    engine = TariffEngine(config)
    for row in rows:
        slot_start = ensure_utc(datetime.fromisoformat(str(row["interval_start"]).replace("Z", "+00:00")))
        slot_end = ensure_utc(datetime.fromisoformat(str(row["interval_end"]).replace("Z", "+00:00")))
        price = store.price_at(slot_start + (slot_end - slot_start) / 2)
        if price is None:
            price = engine.price_for(slot_start, slot_end, max(0.0, config.tariffs.fixed_import_eur_kwh / 1.21))
        slots.append(TimeSlot(start=slot_start, end=slot_end))
        prices.append(price)
        pv_w.append(max(0.0, float(row["solar_kwh"]) * 4.0 * 1000.0))
        fixed_load_w.append(
            max(0.0, (float(row["baseload_kwh"]) + float(row["ev_kwh"]) + float(row["heat_pump_kwh"])) * 4.0 * 1000.0)
        )
        actual_cost += float(row["cost_eur"])

    # Met de planner uit is er geen strategie om te benchmarken; kosten
    # minimaliseren is dan de eerlijke bovengrens.
    strategy = config.optimizer.strategy
    if strategy is StrategyName.OFF:
        strategy = StrategyName.COST_MINIMIZATION
    params = OptimizationParams(
        strategy=strategy,
        battery_enabled=config.battery.enabled,
        battery_degradation_eur_kwh=config.battery.degradation_cost_eur_kwh,
        ev_enabled=False,
        heat_pump_enabled=False,
        grid_fuse_a=config.grid.fuse_a,
        grid_phases=config.grid.phases,
        grid_voltage_v=config.grid.voltage_v,
        grid_safety_margin_a=max(0.0, float(config.grid.fuse_a) - planning_limit_a(config)),
        battery_terminal_value_eur_kwh=config.battery.terminal_value_eur_kwh,
        time_limit_s=max(10.0, config.optimizer.time_limit_s),
        use_milp=config.optimizer.use_milp,
    )
    data = OptimizationInput(
        slots=slots,
        prices=prices,
        pv_w=pv_w,
        baseload_w=fixed_load_w,
        battery=BatteryState(
            soc_pct=50.0,
            capacity_kwh=config.battery.capacity_kwh,
            max_charge_w=config.battery.max_charge_w,
            max_discharge_w=config.battery.max_discharge_w,
            efficiency=config.battery.efficiency,
            charge_efficiency=config.battery.charge_efficiency,
            discharge_efficiency=config.battery.discharge_efficiency,
            reserve_soc_pct=config.battery.reserve_soc_pct,
        ),
        params=params,
    )
    try:
        plan = optimize(data)
        optimized = plan.objective_eur
        solver = plan.solver
        notes = [
            "Benchmark met volledige voorkennis; EV en warmtepomp zijn als vaste last meegenomen.",
            f"Batterij start op 50% SoC en heeft {config.battery.capacity_kwh:.1f} kWh capaciteit.",
        ]
        if not plan.feasible:
            notes.extend(plan.warnings[:3])
    except Exception as exc:  # pragma: no cover - solver-omgeving
        logger.exception("Backtest-optimalisatie mislukt")
        optimized = actual_cost
        solver = "mislukt"
        notes = [f"Optimalisatie mislukt: {exc}"]
    savings = actual_cost - optimized
    result = BacktestResult(
        period_start=start,
        period_end=end,
        actual_cost_eur=round(actual_cost, 6),
        optimized_cost_eur=round(optimized, 6),
        savings_eur=round(savings, 6),
        savings_pct=round((savings / actual_cost * 100.0) if actual_cost else 0.0, 2),
        actual_import_kwh=round(sum(float(row["grid_import_kwh"]) for row in rows), 6),
        optimized_import_kwh=round(sum(float(slot.grid_import_w) for slot in plan.slots) * 0.25 / 1000.0, 6),
        actual_export_kwh=round(sum(float(row["grid_export_kwh"]) for row in rows), 6),
        optimized_export_kwh=round(sum(float(slot.grid_export_w) for slot in plan.slots) * 0.25 / 1000.0, 6),
        slots=len(slots),
        solver=solver,
        notes=notes,
    )
    return result


@dataclass(frozen=True, slots=True)
class _BatterySimulation:
    """Accugegevens voor de nulmeting, in kWh, kW en procenten."""

    capacity_kwh: float
    eta_charge: float
    eta_discharge: float
    max_charge_kw: float
    max_discharge_kw: float
    soc_min_pct: float
    soc_max_pct: float
    reserve_pct: float


def _battery_simulation(config: HemsConfig) -> _BatterySimulation:
    """Lees de accugrenzen uit de configuratie voor de nulmeting."""
    battery = config.battery
    efficiency = min(1.0, max(0.05, float(battery.efficiency)))
    round_trip = math.sqrt(efficiency)
    soc_min = max(0.0, float(battery.min_soc_pct))
    return _BatterySimulation(
        capacity_kwh=max(0.1, float(battery.capacity_kwh)),
        eta_charge=min(1.0, max(0.05, float(battery.charge_efficiency or round_trip))),
        eta_discharge=min(1.0, max(0.05, float(battery.discharge_efficiency or round_trip))),
        max_charge_kw=max(0.0, float(battery.max_charge_w)) / 1000.0,
        max_discharge_kw=max(0.0, float(battery.max_discharge_w)) / 1000.0,
        soc_min_pct=soc_min,
        soc_max_pct=min(100.0, max(soc_min, float(battery.max_soc_pct))),
        reserve_pct=min(100.0, max(soc_min, float(battery.reserve_soc_pct))),
    )


@dataclass(frozen=True, slots=True)
class _SimulationResult:
    """Uitkomst van een deterministische accu-simulatie."""

    cost_eur: float
    import_kwh: float
    export_kwh: float
    actual_cost_eur: float
    actual_import_kwh: float
    actual_export_kwh: float


def _simulate_inverter(
    rows: list[dict[str, Any]],
    battery_sim: _BatterySimulation,
    *,
    grid_charge_price_eur_kwh: float | None = None,
) -> _SimulationResult:
    """Simuleer de accu zoals de omvormer die zelf regelt.

    PV-overschot gaat eerst de accu in, een tekort komt eerst uit de accu; pas
    daarna volgt import of export. Optioneel laadt de HEMS de accu bij op
    goedkope momenten (``grid_charge_price_eur_kwh``), maar alleen wanneer er
    later een duurder tekort is dat anders uit het net moet komen. De accu
    start op 50 % van de capaciteit, net als :func:`run_backtest`.
    """
    capacity_kwh = battery_sim.capacity_kwh
    round_trip = battery_sim.eta_charge * battery_sim.eta_discharge
    soc_floor_kwh = battery_sim.reserve_pct / 100.0 * capacity_kwh
    soc_max_kwh = battery_sim.soc_max_pct / 100.0 * capacity_kwh

    count = len(rows)
    solar = [0.0] * count
    load = [0.0] * count
    import_price = [0.0] * count
    export_price = [0.0] * count
    dt_h = [0.0] * count
    for index, row in enumerate(rows):
        solar[index] = max(0.0, float(row["solar_kwh"]))
        load[index] = max(
            0.0,
            float(row["baseload_kwh"]) + float(row["ev_kwh"]) + float(row["heat_pump_kwh"]),
        )
        import_price[index] = float(row["import_price_eur_kwh"] or 0.0)
        export_price[index] = float(row["export_price_eur_kwh"] or 0.0)
        slot_start = ensure_utc(datetime.fromisoformat(str(row["interval_start"]).replace("Z", "+00:00")))
        slot_end = ensure_utc(datetime.fromisoformat(str(row["interval_end"]).replace("Z", "+00:00")))
        dt_h[index] = max(0.0, (slot_end - slot_start).total_seconds() / 3600.0)

    start_soc = max(battery_sim.soc_min_pct, min(battery_sim.soc_max_pct, 50.0)) / 100.0 * capacity_kwh

    def _charge_surplus(soc: float, surplus: float, dt: float) -> tuple[float, float]:
        if surplus > 0.0 and soc < soc_max_kwh:
            charged = min(
                surplus,
                battery_sim.max_charge_kw * dt,
                (soc_max_kwh - soc) / battery_sim.eta_charge,
            )
            soc += charged * battery_sim.eta_charge
            surplus -= charged
        return soc, surplus

    def _discharge_deficit(soc: float, deficit: float, dt: float) -> tuple[float, float]:
        if deficit > 0.0 and soc > soc_floor_kwh:
            stored = min(
                deficit / battery_sim.eta_discharge,
                battery_sim.max_discharge_kw * dt,
                soc - soc_floor_kwh,
            )
            soc -= stored
            deficit -= stored * battery_sim.eta_discharge
        return soc, deficit

    # --- Pass 1: omvormer-zelfconsumptie zonder netladen (de nulmeting). ---
    # ``unmet`` is de netimport per slot die anders uit het net moet komen; die
    # is al gecorrigeerd voor PV-overschot dat de accu gratis laadt.
    soc = start_soc
    unmet = [0.0] * count
    for index in range(count):
        surplus = solar[index] - min(solar[index], load[index])
        deficit = load[index] - min(solar[index], load[index])
        soc, surplus = _charge_surplus(soc, surplus, dt_h[index])
        soc, deficit = _discharge_deficit(soc, deficit, dt_h[index])
        unmet[index] = deficit

    # --- Pass 2: netladen door de HEMS bovenop de nulmeting; totalen. ---
    remaining = list(unmet) if grid_charge_price_eur_kwh is not None else None
    soc = start_soc
    import_kwh = 0.0
    export_kwh = 0.0
    cost = 0.0
    for index in range(count):
        direct = min(solar[index], load[index])
        surplus = solar[index] - direct
        deficit = load[index] - direct
        soc, surplus = _charge_surplus(soc, surplus, dt_h[index])
        soc, deficit = _discharge_deficit(soc, deficit, dt_h[index])

        grid_charge = 0.0
        if (
            remaining is not None
            and grid_charge_price_eur_kwh is not None
            and import_price[index] <= grid_charge_price_eur_kwh + 1e-9
            and soc < soc_max_kwh
        ):
            eligible = [
                j
                for j in range(index + 1, count)
                if remaining[j] > 1e-9 and import_price[j] * round_trip > import_price[index] + 1e-9
            ]
            if eligible:
                need = sum(remaining[j] for j in eligible) / round_trip
                charge = min(
                    need,
                    battery_sim.max_charge_kw * dt_h[index],
                    (soc_max_kwh - soc) / battery_sim.eta_charge,
                )
                if charge > 1e-9:
                    soc += charge * battery_sim.eta_charge
                    grid_charge = charge
                    to_cover = charge * round_trip
                    for j in eligible:
                        take = min(remaining[j], to_cover)
                        remaining[j] -= take
                        to_cover -= take
                        if to_cover <= 1e-9:
                            break

        import_kwh += deficit + grid_charge
        export_kwh += surplus
        cost += (deficit + grid_charge) * import_price[index] - surplus * export_price[index]

    return _SimulationResult(
        cost_eur=cost,
        import_kwh=import_kwh,
        export_kwh=export_kwh,
        actual_cost_eur=sum(float(row["cost_eur"]) for row in rows),
        actual_import_kwh=sum(float(row["grid_import_kwh"]) for row in rows),
        actual_export_kwh=sum(float(row["grid_export_kwh"]) for row in rows),
    )


def _grid_charge_price(config: HemsConfig) -> float | None:
    """De netlaadprijsdrempel voor zelfconsumptie, of ``None`` als netladen uit staat."""
    if not config.battery.allow_grid_charge or not config.battery.grid_charge_tax_ack:
        return None
    price = max(0.0, float(config.battery.max_charge_price_eur_kwh))
    return price if price > 0.0 else None


def _backtest_result_from_simulation(
    store: LedgerStore,
    config: HemsConfig,
    start: datetime,
    end: datetime,
    solver: str,
    grid_charge_price_eur_kwh: float | None,
    notes: list[str],
) -> BacktestResult:
    start, end = floor_to(ensure_utc(start), 15), floor_to(ensure_utc(end), 15)
    rows = store.energy_intervals(start, end)
    if not rows:
        return BacktestResult(
            period_start=start,
            period_end=end,
            solver=solver,
            notes=["Geen afgesloten kwartierintervallen in deze periode."],
        )
    battery_sim = _battery_simulation(config)
    sim = _simulate_inverter(rows, battery_sim, grid_charge_price_eur_kwh=grid_charge_price_eur_kwh)
    savings = sim.actual_cost_eur - sim.cost_eur
    return BacktestResult(
        period_start=start,
        period_end=end,
        actual_cost_eur=round(sim.actual_cost_eur, 6),
        optimized_cost_eur=round(sim.cost_eur, 6),
        savings_eur=round(savings, 6),
        savings_pct=round((savings / sim.actual_cost_eur * 100.0) if sim.actual_cost_eur else 0.0, 2),
        actual_import_kwh=round(sim.actual_import_kwh, 6),
        optimized_import_kwh=round(sim.import_kwh, 6),
        actual_export_kwh=round(sim.actual_export_kwh, 6),
        optimized_export_kwh=round(sim.export_kwh, 6),
        slots=len(rows),
        solver=solver,
        notes=notes,
    )


def run_no_smart_control(
    store: LedgerStore,
    config: HemsConfig,
    start: datetime,
    end: datetime,
) -> BacktestResult:
    """Wat kost dezelfde periode als de HEMS niet stuurt?

    Dit is de nulmeting voor de vergelijking en tegelijk de rekenregel van de
    modus "Uit": de accu volgt de omvormer. PV-overschot gaat eerst de accu in,
    een tekort komt eerst uit de accu; pas daarna volgt import of export.

    De simulatie is deterministisch en gebruikt geen solver. De accu start op
    50 % van de capaciteit, net als :func:`run_backtest`, omdat de werkelijke
    SoC aan het begin van de periode niet in het grootboek staat.
    """
    return _backtest_result_from_simulation(
        store,
        config,
        start,
        end,
        solver=NO_SMART_CONTROL,
        grid_charge_price_eur_kwh=None,
        notes=[
            "Nulmeting: de accu volgt de omvormer (local-CT) zonder planning.",
            "De accu start op 50 % van de capaciteit; de werkelijke begin-SoC is onbekend.",
        ],
    )


def run_self_consumption(
    store: LedgerStore,
    config: HemsConfig,
    start: datetime,
    end: datetime,
) -> BacktestResult:
    """Wat kost de zelfconsumptie-modus over dezelfde periode?

    In zelfconsumptie regelt de omvormer het eigen verbruik lokaal (laden op
    overschot, ontladen bij tekort) en laadt de HEMS alleen goedkoop bij
    wanneer de zonnestroom tekortschiet. Deze simulatie combineert beide: de
    nulmeting uit :func:`run_no_smart_control` plus een netlaadstap zodra die
    goedkoper is dan een later duurder tekort.
    """
    return _backtest_result_from_simulation(
        store,
        config,
        start,
        end,
        solver=StrategyName.SELF_CONSUMPTION.value,
        grid_charge_price_eur_kwh=_grid_charge_price(config),
        notes=[
            "Zelfconsumptie: de omvormer regelt eigen verbruik; de HEMS laadt goedkoop bij.",
            "De accu start op 50 % van de capaciteit; de werkelijke begin-SoC is onbekend.",
        ],
    )


def compare_presets(
    store: LedgerStore,
    config: HemsConfig,
    start: datetime,
    end: datetime,
) -> list[tuple[str, BacktestResult]]:
    """Draai dezelfde historie door de twee modi en de nulmeting.

    De besparing per regel is uitgedrukt ten opzichte van de nulmeting
    ("geen slimme sturing"): positief betekent goedkoper dan niets doen,
    negatief betekent duurder.
    """
    results: list[tuple[str, BacktestResult]] = []
    candidate = config.model_copy(deep=True)
    candidate.optimizer.strategy = StrategyName.COST_MINIMIZATION
    results.append((StrategyName.COST_MINIMIZATION.value, run_backtest(store, candidate, start, end)))
    results.append((StrategyName.SELF_CONSUMPTION.value, run_self_consumption(store, config, start, end)))
    results.append((NO_SMART_CONTROL, run_no_smart_control(store, config, start, end)))

    baseline = next(result.optimized_cost_eur for key, result in results if key == NO_SMART_CONTROL)
    for _, result in results:
        savings = baseline - result.optimized_cost_eur
        result.savings_eur = round(savings, 6)
        result.savings_pct = round((savings / baseline * 100.0) if baseline else 0.0, 2)
    return results


__all__ = [
    "NO_SMART_CONTROL",
    "PLANNER_BACKTEST_MODES",
    "compare_presets",
    "run_backtest",
    "run_no_smart_control",
    "run_self_consumption",
]
