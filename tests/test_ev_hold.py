from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from hems.config import DEFAULT_CONFIG, Settings
from hems.core.domain import (
    AssetConfig,
    AssetKind,
    BatteryState,
    Capability,
    CommandResult,
    EvState,
    Plan,
    PlanSlot,
    PriceSeries,
    PriceSlot,
)
from hems.core.ledger import LedgerStore
from hems.core.timeutil import UTC, floor_to
from hems.runtime.engine import HemsRuntime
from hems.storage.database import Database


def _runtime(tmp_path: Path) -> HemsRuntime:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'hold.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.ev.enabled = True
    config.ev.mode = "external"
    return HemsRuntime(settings, config, store)


def _house(runtime: HemsRuntime, *, soc: float = 50.0, power: float = 7000.0) -> datetime:
    now = floor_to(datetime.now(UTC), 15) + timedelta(minutes=1)
    runtime.house = runtime.house.model_copy(
        update={
            "ev": EvState(
                connected=True,
                charging=power > 0,
                soc_pct=soc,
                target_soc_pct=80.0,
                minimum_soc_pct=20.0,
                battery_capacity_kwh=60.0,
                departure=now + timedelta(hours=2),
                power_w=power,
                current_a=10.0 if power > 0 else 0.0,
            )
        }
    )
    return now


@pytest.mark.asyncio
async def test_sync_hold_sets_and_releases_battery_hold(tmp_path, monkeypatch) -> None:
    runtime = _runtime(tmp_path)
    runtime.config.ev.flat_price_span_eur_kwh = 0.0
    now = _house(runtime)
    current = floor_to(now, 15)
    runtime.prices = PriceSeries(
        slots=[
            PriceSlot(start=current, end=current + timedelta(minutes=15), import_eur_kwh=0.30, export_eur_kwh=0.0),
            PriceSlot(start=current + timedelta(minutes=15), end=current + timedelta(minutes=30), import_eur_kwh=0.10, export_eur_kwh=0.0),
        ]
    )
    calls: list[datetime] = []

    async def fake_hold(moment: datetime) -> None:
        calls.append(moment)

    monkeypatch.setattr(runtime, "_apply_battery_hold", fake_hold)

    await runtime._sync_ev_hold(now)
    assert runtime._ev_hold_active is True
    assert calls == [now]

    runtime.prices = PriceSeries(
        slots=[
            PriceSlot(start=current, end=current + timedelta(minutes=15), import_eur_kwh=0.11, export_eur_kwh=0.0),
            PriceSlot(start=current + timedelta(minutes=15), end=current + timedelta(minutes=30), import_eur_kwh=0.30, export_eur_kwh=0.0),
        ]
    )
    await runtime._sync_ev_hold(now)
    assert runtime._ev_hold_active is False
    assert runtime._last_dispatch_quarter is None


@pytest.mark.asyncio
async def test_apply_battery_hold_uses_explicit_hold_mode(tmp_path, monkeypatch) -> None:
    runtime = _runtime(tmp_path)
    runtime.config.battery.enabled = True
    runtime.config.assets = [
        AssetConfig(
            id=runtime.config.battery.asset_id,
            name="Accu",
            kind=AssetKind.BATTERY,
            adapter="test",
            capabilities=[Capability.SET_POWER],
        )
    ]
    runtime.house = runtime.house.model_copy(
        update={"battery": BatteryState(online=True, soc_pct=60.0, power_w=0.0)}
    )
    commands = []

    async def fake_apply(command):
        commands.append(command)
        return CommandResult(
            asset_id=command.asset_id,
            command_id=command.command_id or "test",
            ok=True,
            message="ok",
        )

    monkeypatch.setattr(runtime, "_apply_control", fake_apply)

    await runtime._apply_battery_hold(datetime.now(UTC))

    assert len(commands) == 1
    assert commands[0].mode == "hold"
    assert commands[0].value == 0.0


@pytest.mark.asyncio
async def test_hold_release_reapplies_plan_immediately(tmp_path, monkeypatch) -> None:
    runtime = _runtime(tmp_path)
    runtime.config.ev.flat_price_span_eur_kwh = 0.0
    now = _house(runtime)
    current = floor_to(now, 15)
    runtime.prices = PriceSeries(
        slots=[
            PriceSlot(start=current, end=current + timedelta(minutes=15), import_eur_kwh=0.30, export_eur_kwh=0.0),
            PriceSlot(start=current + timedelta(minutes=15), end=current + timedelta(minutes=30), import_eur_kwh=0.10, export_eur_kwh=0.0),
        ]
    )
    runtime.plan = Plan(
        plan_id="hold-release",
        horizon_start=now,
        horizon_end=now + timedelta(minutes=30),
        slots=[
            PlanSlot(
                start=current,
                end=current + timedelta(minutes=15),
                battery_discharge_w=5000.0,
                soc_pct=50.0,
            )
        ],
    )
    applied: list[tuple[str, float]] = []

    async def fake_hold(moment):
        return None

    async def fake_apply(plan, slot, *, force=False):
        applied.append(("apply", slot.battery_discharge_w))

    monkeypatch.setattr(runtime, "_apply_battery_hold", fake_hold)
    monkeypatch.setattr(runtime, "_apply_slot", fake_apply)

    await runtime._sync_ev_hold(now)
    assert runtime._ev_hold_active is True

    runtime.house = runtime.house.model_copy(
        update={"ev": runtime.house.ev.model_copy(update={"charging": False, "power_w": 0.0, "current_a": 0.0})}
    )
    runtime.price_hold._active = True
    runtime.price_hold._ev_stopped_since = now - timedelta(seconds=60)
    await runtime._sync_ev_hold(now)
    assert runtime._ev_hold_active is False
    assert applied == [("apply", 5000.0)]
