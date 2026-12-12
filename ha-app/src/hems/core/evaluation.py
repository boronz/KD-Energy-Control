"""Plan-versus-werkelijkheid evaluatie per kwartier.

De evaluator vergelijkt de energiehoeveelheden en kosten uit een opgeslagen
plan met de afgesloten grootboekintervallen. Het is bewust een pure functie op
twee databronnen, zodat dezelfde berekening in de API, de UI en tests wordt
gebruikt.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from pydantic import Field

from .domain import DomainModel, Plan, PlanSlot
from .timeutil import ensure_utc, parse_datetime

if TYPE_CHECKING:
    from .ledger.store import LedgerStore


class PlanEvaluationSlot(DomainModel):
    start: datetime
    planned_import_kwh: float = 0.0
    actual_import_kwh: float = 0.0
    planned_export_kwh: float = 0.0
    actual_export_kwh: float = 0.0
    planned_battery_charge_kwh: float = 0.0
    actual_battery_charge_kwh: float = 0.0
    planned_battery_discharge_kwh: float = 0.0
    actual_battery_discharge_kwh: float = 0.0
    planned_cost_eur: float = 0.0
    actual_cost_eur: float = 0.0


class PlanEvaluation(DomainModel):
    plan_id: str
    horizon_start: datetime
    horizon_end: datetime
    total_slots: int = 0
    evaluated_slots: int = 0
    coverage_pct: float = 0.0
    planned_import_kwh: float = 0.0
    actual_import_kwh: float = 0.0
    planned_export_kwh: float = 0.0
    actual_export_kwh: float = 0.0
    planned_battery_charge_kwh: float = 0.0
    actual_battery_charge_kwh: float = 0.0
    planned_battery_discharge_kwh: float = 0.0
    actual_battery_discharge_kwh: float = 0.0
    planned_cost_eur: float = 0.0
    actual_cost_eur: float = 0.0
    cost_delta_eur: float = 0.0
    import_mae_kwh: float = 0.0
    export_mae_kwh: float = 0.0
    battery_charge_mae_kwh: float = 0.0
    battery_discharge_mae_kwh: float = 0.0
    slots: list[PlanEvaluationSlot] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


def _kwh(value: Any) -> float:
    try:
        return max(0.0, float(value or 0.0))
    except (TypeError, ValueError):
        return 0.0


def _planned(slot: PlanSlot, power_w: float) -> float:
    return max(0.0, float(power_w)) * float(slot.duration_h) / 1000.0


def evaluate_plan(plan: Plan, intervals: list[dict[str, Any]]) -> PlanEvaluation:
    """Vergelijk een plan met de afgesloten kwartierintervallen."""
    actual_by_start = {}
    for row in intervals:
        try:
            start = ensure_utc(parse_datetime(str(row["interval_start"])))
        except (KeyError, TypeError, ValueError):
            continue
        actual_by_start[start] = row

    slot_evaluations: list[PlanEvaluationSlot] = []
    planned_import = planned_export = planned_charge = planned_discharge = planned_cost = 0.0
    actual_import = actual_export = actual_charge = actual_discharge = actual_cost = 0.0
    import_errors: list[float] = []
    export_errors: list[float] = []
    charge_errors: list[float] = []
    discharge_errors: list[float] = []

    for slot in plan.slots:
        actual_row = actual_by_start.get(slot.start)
        if actual_row is None:
            continue
        p_import = _planned(slot, slot.grid_import_w)
        p_export = _planned(slot, slot.grid_export_w)
        p_charge = _planned(slot, slot.battery_charge_w)
        p_discharge = _planned(slot, slot.battery_discharge_w)
        a_import = _kwh(actual_row.get("grid_import_kwh"))
        a_export = _kwh(actual_row.get("grid_export_kwh"))
        a_charge = _kwh(actual_row.get("battery_charge_kwh"))
        a_discharge = _kwh(actual_row.get("battery_discharge_kwh"))
        a_cost = float(actual_row.get("cost_eur") or 0.0)

        planned_import += p_import
        planned_export += p_export
        planned_charge += p_charge
        planned_discharge += p_discharge
        planned_cost += float(slot.cost_eur)
        actual_import += a_import
        actual_export += a_export
        actual_charge += a_charge
        actual_discharge += a_discharge
        actual_cost += a_cost
        import_errors.append(abs(a_import - p_import))
        export_errors.append(abs(a_export - p_export))
        charge_errors.append(abs(a_charge - p_charge))
        discharge_errors.append(abs(a_discharge - p_discharge))
        slot_evaluations.append(
            PlanEvaluationSlot(
                start=slot.start,
                planned_import_kwh=round(p_import, 6),
                actual_import_kwh=round(a_import, 6),
                planned_export_kwh=round(p_export, 6),
                actual_export_kwh=round(a_export, 6),
                planned_battery_charge_kwh=round(p_charge, 6),
                actual_battery_charge_kwh=round(a_charge, 6),
                planned_battery_discharge_kwh=round(p_discharge, 6),
                actual_battery_discharge_kwh=round(a_discharge, 6),
                planned_cost_eur=round(float(slot.cost_eur), 6),
                actual_cost_eur=round(a_cost, 6),
            )
        )

    evaluated = len(slot_evaluations)
    total = len(plan.slots)
    coverage = evaluated / total * 100.0 if total else 0.0
    notes = [
        f"{evaluated} van {total} plankwartieren hebben een afgesloten werkelijkheidsinterval.",
        "Kosten zijn de energiekosten op de prijzen van het moment van uitvoering.",
    ]
    if evaluated < total:
        notes.append("Ontbrekende kwartieren zijn niet in de foutgemiddelden meegenomen.")

    def _mean(values: list[float]) -> float:
        return round(sum(values) / len(values), 6) if values else 0.0

    return PlanEvaluation(
        plan_id=plan.plan_id,
        horizon_start=plan.horizon_start,
        horizon_end=plan.horizon_end,
        total_slots=total,
        evaluated_slots=evaluated,
        coverage_pct=round(coverage, 2),
        planned_import_kwh=round(planned_import, 6),
        actual_import_kwh=round(actual_import, 6),
        planned_export_kwh=round(planned_export, 6),
        actual_export_kwh=round(actual_export, 6),
        planned_battery_charge_kwh=round(planned_charge, 6),
        actual_battery_charge_kwh=round(actual_charge, 6),
        planned_battery_discharge_kwh=round(planned_discharge, 6),
        actual_battery_discharge_kwh=round(actual_discharge, 6),
        planned_cost_eur=round(planned_cost, 6),
        actual_cost_eur=round(actual_cost, 6),
        cost_delta_eur=round(actual_cost - planned_cost, 6),
        import_mae_kwh=_mean(import_errors),
        export_mae_kwh=_mean(export_errors),
        battery_charge_mae_kwh=_mean(charge_errors),
        battery_discharge_mae_kwh=_mean(discharge_errors),
        slots=slot_evaluations,
        notes=notes,
    )


def evaluate_recent_execution(
    store: LedgerStore,
    count: int = 4,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Vergelijk de laatste kwartieren met het plan dat toen van kracht was.

    Per afgesloten kwartier zoekt de functie het nieuwste opgeslagen plan dat
    vóór dat kwartier is gemaakt en het kwartier dekt. Zo blijft de vergelijking
    eerlijk, ook al is het actieve plan inmiddels een nieuwer plan.
    """
    moment = ensure_utc(now or datetime.now(UTC))
    end = moment.replace(minute=(moment.minute // 15) * 15, second=0, microsecond=0)
    rows: list[dict[str, Any]] = []
    for index in range(max(1, count)):
        start = end - timedelta(minutes=15 * (index + 1))
        interval_end = start + timedelta(minutes=15)
        plan_slot = store.plan_slot_at(start)
        intervals = store.energy_intervals(start, interval_end)
        if not plan_slot or not intervals:
            continue
        actual = intervals[0]
        duration_h = max(0.01, (interval_end - start).total_seconds() / 3600)

        planned_w = float(plan_slot["grid_import_w"] or 0.0) - float(plan_slot["grid_export_w"] or 0.0)
        actual_w = (
            float(actual["grid_import_kwh"] or 0.0) - float(actual["grid_export_kwh"] or 0.0)
        ) / duration_h * 1000.0
        planned_battery_w = float(plan_slot["battery_charge_w"] or 0.0) - float(plan_slot["battery_discharge_w"] or 0.0)
        actual_battery_w = (
            float(actual["battery_charge_kwh"] or 0.0) - float(actual["battery_discharge_kwh"] or 0.0)
        ) / duration_h * 1000.0
        planned_ev_w = float(plan_slot["ev_power_w"] or 0.0)
        actual_ev_w = float(actual["ev_kwh"] or 0.0) / duration_h * 1000.0
        planned_hp_w = float(plan_slot["hp_power_w"] or 0.0)
        actual_hp_w = float(actual["heat_pump_kwh"] or 0.0) / duration_h * 1000.0
        rows.append(
            {
                "start": start.isoformat(),
                "end": interval_end.isoformat(),
                "planned_w": round(planned_w, 1),
                "actual_w": round(actual_w, 1),
                "delta_w": round(actual_w - planned_w, 1),
                "planned_cost_eur": round(float(plan_slot["cost_eur"] or 0.0), 4),
                "actual_cost_eur": round(float(actual["cost_eur"] or 0.0), 4),
                "planned_reason": str(plan_slot["reason"] or ""),
                "planned_battery_w": round(planned_battery_w, 1),
                "actual_battery_w": round(actual_battery_w, 1),
                "planned_ev_w": round(planned_ev_w, 1),
                "actual_ev_w": round(actual_ev_w, 1),
                "planned_hp_w": round(planned_hp_w, 1),
                "actual_hp_w": round(actual_hp_w, 1),
            }
        )
    return rows


def evaluate_latest_plan(store: LedgerStore) -> PlanEvaluation | None:
    """Evalueer het laatst opgeslagen plan tegen het grootboek."""
    plan = store.latest_plan()
    if plan is None:
        return None
    intervals = store.energy_intervals(plan.horizon_start, plan.horizon_end)
    return evaluate_plan(plan, intervals)


__all__ = [
    "PlanEvaluation",
    "PlanEvaluationSlot",
    "evaluate_latest_plan",
    "evaluate_plan",
    "evaluate_recent_execution",
]
