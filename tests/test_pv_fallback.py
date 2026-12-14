"""Tests voor de PV-persistence-fallback van de planner.

Zonder forecast en zonder geleerd PV-profiel gebruikt de planner de gemeten
PV-vorm van gisteren (per kwartier van de lokale dag) voor toekomstige
kwartieren, in plaats van 0 W. Ontbrekende of foutieve data valt terug op 0 W.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from hems.config import DEFAULT_CONFIG, Settings
from hems.core.domain import TimeSlot
from hems.core.ledger import LedgerStore
from hems.core.timeutil import UTC
from hems.runtime.engine import HemsRuntime
from hems.storage.database import Database


def make_store(tmp_path: Path) -> LedgerStore:
    return LedgerStore(Database(f"sqlite:///{tmp_path / 'pv-fallback.db'}"))


def add_day(store: LedgerStore, day: datetime, solar_by_quarter: dict[int, float]) -> None:
    for index in range(96):
        start = day + timedelta(minutes=15 * index)
        store.save_energy_interval(
            {
                "interval_start": start,
                "interval_end": start + timedelta(minutes=15),
                "grid_import_kwh": 0.5,
                "grid_export_kwh": 0.0,
                "solar_kwh": solar_by_quarter.get(index, 0.0),
                "battery_charge_kwh": 0.0,
                "battery_discharge_kwh": 0.0,
                "ev_kwh": 0.0,
                "heat_pump_kwh": 0.0,
                "baseload_kwh": 0.5,
                "import_price_eur_kwh": 0.3,
                "export_price_eur_kwh": 0.05,
                "cost_eur": 0.15,
            },
            [],
        )


def make_runtime(tmp_path: Path, store: LedgerStore) -> HemsRuntime:
    settings = Settings(
        data_dir=tmp_path,
        database_url=f"sqlite:///{tmp_path / 'runtime.db'}",
    )
    config = DEFAULT_CONFIG.model_copy(deep=True)
    runtime = HemsRuntime(settings, config, store)
    runtime.house = runtime.house.model_copy(
        update={"pv_power_w": 0.0, "baseload_w": 0.0}
    )
    return runtime


def make_slots(day: datetime, count: int = 96) -> list[TimeSlot]:
    return [
        TimeSlot(
            start=day + timedelta(minutes=15 * index),
            end=day + timedelta(minutes=15 * (index + 1)),
        )
        for index in range(count)
    ]


def test_persisted_pv_w_uses_yesterdays_shape(tmp_path) -> None:
    store = make_store(tmp_path)
    day = datetime(2026, 6, 15, 0, 0, tzinfo=UTC)
    add_day(store, day - timedelta(days=1), {40: 0.25, 41: 0.5, 42: 0.25})
    runtime = make_runtime(tmp_path, store)

    pv = runtime._persisted_pv_w(make_slots(day))

    assert len(pv) == 96
    # 0,25 kWh per kwartier komt overeen met 1 kW gemiddeld vermogen.
    assert pv[40] == 1000.0
    assert pv[41] == 2000.0
    assert pv[42] == 1000.0
    assert sum(pv) == 4000.0


def test_persisted_pv_w_is_zero_without_history(tmp_path) -> None:
    store = make_store(tmp_path)
    runtime = make_runtime(tmp_path, store)
    day = datetime(2026, 6, 15, 0, 0, tzinfo=UTC)

    assert runtime._persisted_pv_w(make_slots(day, count=4)) == [0.0, 0.0, 0.0, 0.0]


def test_load_arrays_falls_back_to_persistence_without_forecast(tmp_path) -> None:
    store = make_store(tmp_path)
    day = datetime(2026, 6, 15, 0, 0, tzinfo=UTC)
    add_day(store, day - timedelta(days=1), {40: 0.25, 41: 0.5, 42: 0.25})
    runtime = make_runtime(tmp_path, store)
    runtime.config.optimizer.use_learned_pv_profile = False
    runtime.house = runtime.house.model_copy(
        update={"pv_power_w": 123.0, "baseload_w": 200.0}
    )

    pv, baseload, _ = runtime._load_arrays(make_slots(day), None)

    # Het eerste kwartier blijft de echte meting; daarna geldt de vorm van
    # gisteren.
    assert pv[0] == 123.0
    assert pv[40] == 1000.0
    assert pv[41] == 2000.0
    assert baseload[0] == 200.0


def test_forecast_takes_precedence_over_persistence(tmp_path) -> None:
    store = make_store(tmp_path)
    day = datetime(2026, 6, 15, 0, 0, tzinfo=UTC)
    add_day(store, day - timedelta(days=1), {40: 0.25})
    runtime = make_runtime(tmp_path, store)
    runtime.config.forecast.use_pv = True
    runtime.house = runtime.house.model_copy(
        update={"pv_power_w": 123.0, "baseload_w": 200.0}
    )

    class _FakeForecast:
        pv_available = True

        @staticmethod
        def pv_at(moment: datetime) -> float:
            return 900.0

    pv, _, _ = runtime._load_arrays(make_slots(day), _FakeForecast())  # type: ignore[arg-type]

    assert pv[0] == 123.0
    assert all(value == 900.0 for value in pv[1:])
