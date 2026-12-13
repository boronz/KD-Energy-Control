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
    start, end = floor_to(ensure_utc(start), 15), floor_to(ensure_utc(end), 15)
    rows = store.energy_intervals(start, end)
    if not rows:
        return BacktestResult(
            period_start=start,
            period_end=end,
            solver=NO_SMART_CONTROL,
            notes=["Geen afgesloten kwartierintervallen in deze periode."],
        )

    battery_sim = _battery_simulation(config)
    capacity_kwh = battery_sim.capacity_kwh
    soc_kwh = max(battery_sim.soc_min_pct, min(battery_sim.soc_max_pct, 50.0)) / 100.0 * capacity_kwh
    # De omvormer stopt met ontladen bij zijn eigen reserve.
    soc_floor_kwh = battery_sim.reserve_pct / 100.0 * capacity_kwh
    soc_max_kwh = battery_sim.soc_max_pct / 100.0 * capacity_kwh

    actual_cost = 0.0
    actual_import = 0.0
    actual_export = 0.0
    import_kwh = 0.0
    export_kwh = 0.0
    cost = 0.0
    for row in rows:
        slot_start = ensure_utc(datetime.fromisoformat(str(row["interval_start"]).replace("Z", "+00:00")))
        slot_end = ensure_utc(datetime.fromisoformat(str(row["interval_end"]).replace("Z", "+00:00")))
        dt_h = max(0.0, (slot_end - slot_start).total_seconds() / 3600.0)
        solar = max(0.0, float(row["solar_kwh"]))
        load = max(
            0.0,
            float(row["baseload_kwh"]) + float(row["ev_kwh"]) + float(row["heat_pump_kwh"]),
        )
        direct = min(solar, load)
        surplus = solar - direct
        deficit = load - direct

        if surplus > 0.0 and soc_kwh < soc_max_kwh:
            headroom_kwh = max(0.0, soc_max_kwh - soc_kwh)
            charged = min(
                surplus,
                battery_sim.max_charge_kw * dt_h,
                headroom_kwh / battery_sim.eta_charge,
            )
            soc_kwh += charged * battery_sim.eta_charge
            surplus -= charged
        if deficit > 0.0 and soc_kwh > soc_floor_kwh:
            stored = min(
                deficit / battery_sim.eta_discharge,
                battery_sim.max_discharge_kw * dt_h,
                soc_kwh - soc_floor_kwh,
            )
            soc_kwh -= stored
            deficit -= stored * battery_sim.eta_discharge

        import_kwh += deficit
        export_kwh += surplus
        cost += (
            deficit * float(row["import_price_eur_kwh"])
            - surplus * float(row["export_price_eur_kwh"])
        )
        actual_cost += float(row["cost_eur"])
        actual_import += float(row["grid_import_kwh"])
        actual_export += float(row["grid_export_kwh"])

    savings = actual_cost - cost
    return BacktestResult(
        period_start=start,
        period_end=end,
        actual_cost_eur=round(actual_cost, 6),
        optimized_cost_eur=round(cost, 6),
        savings_eur=round(savings, 6),
        savings_pct=round((savings / actual_cost * 100.0) if actual_cost else 0.0, 2),
        actual_import_kwh=round(actual_import, 6),
        optimized_import_kwh=round(import_kwh, 6),
        actual_export_kwh=round(actual_export, 6),
        optimized_export_kwh=round(export_kwh, 6),
        slots=len(rows),
        solver=NO_SMART_CONTROL,
        notes=[
            "Nulmeting: de accu volgt de omvormer (local-CT) zonder planning.",
            "De accu start op 50 % van de capaciteit; de werkelijke begin-SoC is onbekend.",
        ],
    )


def compare_presets(
    store: LedgerStore,
    config: HemsConfig,
    start: datetime,
    end: datetime,
) -> list[tuple[str, BacktestResult]]:
    """Draai dezelfde historie door de twee modi en de nulmeting."""
    results: list[tuple[str, BacktestResult]] = []
    for name in PLANNER_BACKTEST_MODES:
        candidate = config.model_copy(deep=True)
        candidate.optimizer.strategy = name
        results.append((name.value, run_backtest(store, candidate, start, end)))
    results.append((NO_SMART_CONTROL, run_no_smart_control(store, config, start, end)))
    return results


__all__ = [
    "NO_SMART_CONTROL",
    "PLANNER_BACKTEST_MODES",
    "compare_presets",
    "run_backtest",
    "run_no_smart_control",
]
