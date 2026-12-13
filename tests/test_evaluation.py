from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from hems.core.domain import Plan, PlanSlot, StrategyName
from hems.core.evaluation import evaluate_latest_plan, evaluate_plan, evaluate_recent_execution
from hems.core.ledger import LedgerStore
from hems.core.timeutil import UTC
from hems.storage.database import Database


def _plan() -> Plan:
    start = datetime(2026, 6, 15, 12, tzinfo=UTC)
    slots = [
        PlanSlot(
            start=start + timedelta(minutes=15 * index),
            end=start + timedelta(minutes=15 * (index + 1)),
            grid_import_w=1000.0,
            grid_export_w=0.0,
            battery_charge_w=500.0,
            battery_discharge_w=0.0,
            cost_eur=0.10,
        )
        for index in range(2)
    ]
    return Plan(
        plan_id="plan-1",
        horizon_start=slots[0].start,
        horizon_end=slots[-1].end,
        slots=slots,
        objective_eur=0.20,
    )


def _interval(start: datetime, *, import_kwh: float, cost: float) -> dict[str, float | str]:
    return {
        "interval_start": start.isoformat(),
        "interval_end": (start + timedelta(minutes=15)).isoformat(),
        "grid_import_kwh": import_kwh,
        "grid_export_kwh": 0.0,
        "battery_charge_kwh": 0.125,
        "battery_discharge_kwh": 0.0,
        "cost_eur": cost,
    }


def test_evaluate_plan_compares_energy_and_cost() -> None:
    plan = _plan()
    intervals = [
        _interval(plan.slots[0].start, import_kwh=0.30, cost=0.06),
        _interval(plan.slots[1].start, import_kwh=0.20, cost=0.04),
    ]

    evaluation = evaluate_plan(plan, intervals)

    assert evaluation.plan_id == "plan-1"
    assert evaluation.total_slots == 2
    assert evaluation.evaluated_slots == 2
    assert evaluation.coverage_pct == 100.0
    assert evaluation.planned_import_kwh == pytest.approx(0.5)
    assert evaluation.actual_import_kwh == pytest.approx(0.5)
    assert evaluation.planned_battery_charge_kwh == pytest.approx(0.25)
    assert evaluation.actual_battery_charge_kwh == pytest.approx(0.25)
    assert evaluation.planned_cost_eur == pytest.approx(0.20)
    assert evaluation.actual_cost_eur == pytest.approx(0.10)
    assert evaluation.cost_delta_eur == pytest.approx(-0.10)
    assert evaluation.import_mae_kwh == pytest.approx(0.05)


def test_evaluate_plan_marks_missing_intervals() -> None:
    plan = _plan()
    intervals = [_interval(plan.slots[0].start, import_kwh=0.30, cost=0.06)]

    evaluation = evaluate_plan(plan, intervals)

    assert evaluation.evaluated_slots == 1
    assert evaluation.coverage_pct == 50.0
    assert any("1 van 2" in note for note in evaluation.notes)
    assert any("Ontbrekende" in note for note in evaluation.notes)


def test_evaluate_latest_plan_serializes_from_store(tmp_path) -> None:
    store = LedgerStore(Database(f"sqlite:///{tmp_path / 'evaluation.db'}"))
    plan = _plan()
    store.save_plan(plan)
    for slot in plan.slots:
        store.save_energy_interval(
            {
                "interval_start": slot.start,
                "interval_end": slot.end,
                "grid_import_kwh": 0.30,
                "grid_export_kwh": 0.0,
                "solar_kwh": 0.0,
                "battery_charge_kwh": 0.125,
                "battery_discharge_kwh": 0.0,
                "ev_kwh": 0.0,
                "heat_pump_kwh": 0.0,
                "baseload_kwh": 0.30,
                "import_price_eur_kwh": 0.2,
                "export_price_eur_kwh": 0.05,
                "cost_eur": 0.06,
            },
            [],
        )

    evaluation = evaluate_latest_plan(store)

    assert evaluation is not None
    assert evaluation.evaluated_slots == 2
    payload = evaluation.model_dump(mode="json")
    assert payload["slots"][0]["start"]


def test_latest_plan_with_a_removed_strategy_stays_readable(tmp_path) -> None:
    """Een plan van vóór 1.152.0 mag de Plan-pagina niet laten crashen."""
    store = LedgerStore(Database(f"sqlite:///{tmp_path / 'legacy.db'}"))
    plan = _plan()
    store.save_plan(plan)
    # Simuleer een rij die door een oudere release is geschreven.
    store.db.execute(
        "UPDATE plans SET strategy = ? WHERE plan_id = ?",
        ("comfort", plan.plan_id),
    )

    loaded = store.latest_plan()

    assert loaded is not None
    assert loaded.strategy is StrategyName.COST_MINIMIZATION


def test_recent_execution_uses_plan_that_was_active(tmp_path) -> None:
    store = LedgerStore(Database(f"sqlite:///{tmp_path / 'execution.db'}"))
    base = datetime(2026, 6, 15, 12, 0, tzinfo=UTC)

    early = Plan(
        plan_id="plan-early",
        created_at=base + timedelta(minutes=2),
        horizon_start=base + timedelta(minutes=15),
        horizon_end=base + timedelta(minutes=45),
        slots=[
            PlanSlot(
                start=base + timedelta(minutes=15 * index),
                end=base + timedelta(minutes=15 * (index + 1)),
                grid_import_w=1000.0,
                battery_charge_w=500.0,
                cost_eur=0.10,
            )
            for index in (1, 2)
        ],
    )
    store.save_plan(early)
    late = Plan(
        plan_id="plan-late",
        created_at=base + timedelta(minutes=20),
        horizon_start=base + timedelta(minutes=30),
        horizon_end=base + timedelta(minutes=45),
        slots=[
            PlanSlot(
                start=base + timedelta(minutes=30),
                end=base + timedelta(minutes=45),
                grid_import_w=800.0,
                battery_charge_w=500.0,
                cost_eur=0.10,
            )
        ],
    )
    store.save_plan(late)
    for index in (1, 2):
        start = base + timedelta(minutes=15 * index)
        store.save_energy_interval(
            {
                "interval_start": start,
                "interval_end": start + timedelta(minutes=15),
                "grid_import_kwh": 0.30,
                "grid_export_kwh": 0.0,
                "solar_kwh": 0.0,
                "battery_charge_kwh": 0.125,
                "battery_discharge_kwh": 0.0,
                "ev_kwh": 0.0,
                "heat_pump_kwh": 0.0,
                "baseload_kwh": 0.30,
                "import_price_eur_kwh": 0.20,
                "export_price_eur_kwh": 0.05,
                "cost_eur": 0.06,
            },
            [],
        )

    rows = evaluate_recent_execution(store, count=2, now=base + timedelta(minutes=45))

    assert len(rows) == 2
    newest, oldest = rows
    assert newest["start"] == (base + timedelta(minutes=30)).isoformat()
    assert newest["planned_w"] == pytest.approx(800.0)
    assert newest["actual_w"] == pytest.approx(1200.0)
    assert newest["delta_w"] == pytest.approx(400.0)
    assert newest["actual_battery_w"] == pytest.approx(500.0)
    assert newest["planned_cost_eur"] == pytest.approx(0.10)
    assert oldest["start"] == (base + timedelta(minutes=15)).isoformat()
    assert oldest["planned_w"] == pytest.approx(1000.0)
