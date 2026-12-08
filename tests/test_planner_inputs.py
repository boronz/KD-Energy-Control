from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from hems.config import DEFAULT_CONFIG, Settings
from hems.core.domain import AssetKind, AssetState, TimeSlot
from hems.core.forecast import ForecastPoint, ForecastSeries
from hems.core.ledger import LedgerStore
from hems.core.load_profile import default_profile_w
from hems.core.timeutil import UTC, floor_to
from hems.runtime.engine import HemsRuntime
from hems.storage.database import Database


def make_runtime(tmp_path: Path) -> tuple[HemsRuntime, LedgerStore]:
    settings = Settings(
        data_dir=tmp_path,
        database_url=f"sqlite:///{tmp_path / 'planner-inputs.db'}",
    )
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.optimizer.dry_run = True
    return HemsRuntime(settings, config, store), store


def test_load_arrays_uses_measured_values_for_current_slot(tmp_path) -> None:
    runtime, _ = make_runtime(tmp_path)
    start = floor_to(datetime.now(UTC), 15)
    slots = [TimeSlot(start=start, end=start + timedelta(minutes=15))]
    slots.append(TimeSlot(start=start + timedelta(minutes=15), end=start + timedelta(minutes=30)))
    runtime.house = runtime.house.model_copy(
        update={"pv_power_w": 1234.0, "baseload_w": 567.0}
    )

    pv, baseload, _ = runtime._load_arrays(slots)

    assert pv[0] == pytest.approx(1234.0)
    assert pv[1] == 0.0
    assert baseload[0] == pytest.approx(567.0)
    assert baseload[1] == pytest.approx(default_profile_w(slots[1].start.astimezone(runtime.tz)))


def test_load_arrays_uses_forecast_after_measured_first_slot(tmp_path) -> None:
    runtime, _ = make_runtime(tmp_path)
    start = floor_to(datetime.now(UTC), 15)
    slots = [
        TimeSlot(start=start, end=start + timedelta(minutes=15)),
        TimeSlot(start=start + timedelta(minutes=15), end=start + timedelta(minutes=30)),
    ]
    series = ForecastSeries(
        points=(
            ForecastPoint(start=start, end=start + timedelta(minutes=15), pv_w=2000.0, temperature_c=18.0),
            ForecastPoint(
                start=start + timedelta(minutes=15),
                end=start + timedelta(minutes=30),
                pv_w=2000.0,
                temperature_c=18.0,
            ),
        ),
        source="test",
        fetched_at=start,
    )

    pv, _, _ = runtime._load_arrays(slots, series)

    assert pv[0] == 0.0
    assert pv[1] == pytest.approx(2000.0)


def test_historical_baseload_uses_measured_intervals(tmp_path) -> None:
    runtime, store = make_runtime(tmp_path)
    start = floor_to(datetime.now(UTC), 15)
    for days in range(7, 11):
        interval_start = start - timedelta(days=days)
        store.save_energy_interval(
            {
                "interval_start": interval_start,
                "interval_end": interval_start + timedelta(minutes=15),
                "grid_import_kwh": 0.5,
                "grid_export_kwh": 0.0,
                "solar_kwh": 0.0,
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

    slot = TimeSlot(start=start, end=start + timedelta(minutes=15))
    values = runtime._historical_baseload_w([slot])

    assert values[0] == pytest.approx(2000.0)


def test_load_arrays_falls_back_without_history(tmp_path) -> None:
    runtime, _ = make_runtime(tmp_path)
    start = floor_to(datetime.now(UTC), 15)
    slot = TimeSlot(start=start, end=start + timedelta(minutes=15))
    runtime.house = runtime.house.model_copy(update={"pv_power_w": 0.0, "baseload_w": 0.0})

    pv, baseload, _ = runtime._load_arrays([slot])

    assert pv == [0.0]
    assert baseload[0] == pytest.approx(default_profile_w(slot.start.astimezone(runtime.tz)))


def test_ev_state_uses_configured_connection_phase(tmp_path) -> None:
    runtime, _ = make_runtime(tmp_path)
    runtime.config.ev.phases = 1
    runtime.config.ev.phase = 2
    state = AssetState(
        asset_id=runtime.config.ev.asset_id,
        kind=AssetKind.EV_CHARGER,
        online=True,
        power_w=0.0,
    )

    ev = runtime._ev_state([state], datetime.now(UTC))

    assert ev is not None
    assert ev.phase == 2


def test_ev_state_uses_minimum_soc_from_vehicle_profile(tmp_path) -> None:
    runtime, _ = make_runtime(tmp_path)
    runtime.config.ev.vehicles[0].minimum_soc_pct = 25.0
    state = AssetState(
        asset_id=runtime.config.ev.asset_id,
        kind=AssetKind.EV_CHARGER,
        online=True,
        power_w=0.0,
    )

    ev = runtime._ev_state([state], datetime.now(UTC))

    assert ev is not None
    assert ev.minimum_soc_pct == 25.0
    assert runtime._optimizer_params(ev).ev_minimum_soc_pct == 25.0


def test_three_phase_ev_has_no_single_phase_assignment(tmp_path) -> None:
    runtime, _ = make_runtime(tmp_path)
    runtime.config.ev.phases = 3
    runtime.config.ev.phase = 2
    state = AssetState(
        asset_id=runtime.config.ev.asset_id,
        kind=AssetKind.EV_CHARGER,
        online=True,
        power_w=0.0,
    )

    ev = runtime._ev_state([state], datetime.now(UTC))

    assert ev is not None
    assert ev.phase is None
