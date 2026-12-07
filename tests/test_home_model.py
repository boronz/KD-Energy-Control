from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from hems.config import DEFAULT_CONFIG, Settings
from hems.core.domain import EvSession, SessionStatus
from hems.core.home_model import PROFILE_BINS, HomeModelStore, train_home_model
from hems.core.ledger import LedgerStore
from hems.core.timeutil import UTC
from hems.runtime.engine import HemsRuntime
from hems.storage.database import Database

TZ = ZoneInfo("Europe/Amsterdam")


def make_store(tmp_path: Path) -> LedgerStore:
    return LedgerStore(Database(f"sqlite:///{tmp_path / 'home-model.db'}"))


def add_day(
    store: LedgerStore,
    day: datetime,
    baseload_kwh: float = 0.5,
    solar_kwh: float = 0.0,
) -> None:
    for index in range(96):
        start = day + timedelta(minutes=15 * index)
        store.save_energy_interval(
            {
                "interval_start": start,
                "interval_end": start + timedelta(minutes=15),
                "grid_import_kwh": baseload_kwh,
                "grid_export_kwh": 0.0,
                "solar_kwh": solar_kwh,
                "battery_charge_kwh": 0.0,
                "battery_discharge_kwh": 0.0,
                "ev_kwh": 0.0,
                "heat_pump_kwh": 0.0,
                "baseload_kwh": baseload_kwh,
                "import_price_eur_kwh": 0.3,
                "export_price_eur_kwh": 0.05,
                "cost_eur": 0.15,
            },
            [],
        )


def test_train_home_model_builds_profile_and_confidence(tmp_path) -> None:
    store = make_store(tmp_path)
    now = datetime(2026, 6, 15, 12, tzinfo=UTC)
    for days in range(7, 0, -1):
        add_day(store, now - timedelta(days=days))

    model = train_home_model(store, TZ, now=now)

    assert model.status == "ready"
    assert model.sample_days >= 7
    assert model.coverage == 1.0
    assert model.confidence > 0.0
    assert model.mae_w is not None
    assert len(model.baseload_profile_w) == PROFILE_BINS
    assert model.baseload_profile_w[0] == 2000.0
    assert model.pv_peak_w == 0.0


def test_home_model_store_persists_and_rolls_back(tmp_path) -> None:
    store = make_store(tmp_path)
    now = datetime(2026, 6, 15, 12, tzinfo=UTC)
    for days in range(7, 0, -1):
        add_day(store, now - timedelta(days=days), baseload_kwh=0.5)
    first = train_home_model(store, TZ, now=now)
    HomeModelStore.save(store, first)

    for days in range(7, 0, -1):
        add_day(store, now - timedelta(days=days), baseload_kwh=1.0)
    second = train_home_model(store, TZ, now=now)
    HomeModelStore.save(store, second)
    assert HomeModelStore.load(store) is not None
    assert HomeModelStore.load(store).baseload_profile_w[0] == 4000.0  # type: ignore[union-attr]

    previous = HomeModelStore.rollback(store)
    assert previous is not None
    assert previous.baseload_profile_w[0] == 2000.0
    assert HomeModelStore.load(store).baseload_profile_w[0] == 2000.0  # type: ignore[union-attr]


def test_insufficient_data_falls_back_to_profile(tmp_path) -> None:
    store = make_store(tmp_path)
    now = datetime(2026, 6, 15, 12, tzinfo=UTC)
    add_day(store, now - timedelta(days=1), baseload_kwh=0.5)
    # Alleen 96 intervallen is nog niet genoeg voor een betrouwbaar model.
    model = train_home_model(store, TZ, now=now, days=1)
    assert model.status in {"insufficient", "preliminary"}
    assert len(model.baseload_profile_w) == PROFILE_BINS


def test_runtime_uses_learned_home_model(tmp_path) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'runtime-home.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    runtime = HemsRuntime(settings, config, store)
    now = datetime.now(UTC)
    for days in range(7, 0, -1):
        add_day(
            store,
            now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days),
            solar_kwh=0.5,
        )
    runtime.refresh_home_model()
    runtime.config.optimizer.use_learned_pv_profile = True

    start = now.replace(minute=(now.minute // 15) * 15, second=0, microsecond=0)
    TimeSlot = __import__("hems.core.domain", fromlist=["TimeSlot"]).TimeSlot
    slots = [
        TimeSlot(start=start, end=start + timedelta(minutes=15)),
        TimeSlot(start=start + timedelta(minutes=15), end=start + timedelta(minutes=30)),
    ]
    runtime.house = runtime.house.model_copy(update={"baseload_w": 0.0, "pv_power_w": 0.0})
    pv, baseload, _ = runtime._load_arrays(slots)
    assert baseload[0] == 2000.0
    assert pv[0] == 0.0
    assert pv[1] == 2000.0


def test_train_home_model_learns_pv_profile(tmp_path) -> None:
    store = make_store(tmp_path)
    now = datetime(2026, 6, 15, 12, tzinfo=UTC)
    for days in range(7, 0, -1):
        add_day(store, now - timedelta(days=days), solar_kwh=0.5)

    model = train_home_model(store, TZ, now=now)

    assert model.pv_coverage == 1.0
    assert model.pv_peak_w == 2000.0
    assert model.pv_mae_w is not None
    assert max(model.pv_profile_w) == 2000.0


def test_train_home_model_learns_ev_patterns(tmp_path) -> None:
    store = make_store(tmp_path)
    now = datetime(2026, 6, 15, 12, tzinfo=UTC)
    for index in range(5):
        start = datetime(2026, 6, 14, 16, 0, tzinfo=UTC)
        store.upsert_ev_session(
            EvSession(
                session_id=f"ev-{index}",
                asset_id="ev_charger",
                started_at=start,
                ended_at=start + timedelta(hours=2),
                energy_kwh=10.0,
                status=SessionStatus.COMPLETED,
            )
        )

    model = train_home_model(store, TZ, now=now)

    assert model.ev_session_count == 5
    assert model.ev_energy_kwh_median == 10.0
    assert model.ev_arrival_hour_median == 18.0
    assert model.ev_departure_hour_median == 20.0
    assert model.ev_confidence == 0.5
