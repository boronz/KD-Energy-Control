"""Runtime-integratie van taken: context, overrides en plannerintenties."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from hems.config import DEFAULT_CONFIG, Settings
from hems.core.domain import (
    BatteryState,
    Capability,
    CommandResult,
    ControlSource,
    EvState,
    HouseState,
    PriceSeries,
    PriceSlot,
    StrategyName,
)
from hems.core.ledger import LedgerStore
from hems.core.tasks import PlannerIntents, Task, TaskCard, TaskEvent, TaskKind, TaskOverrides
from hems.core.timeutil import UTC
from hems.runtime.engine import HemsRuntime
from hems.storage.database import Database

NOW = datetime(2026, 6, 15, 10, 0, tzinfo=UTC)


def make_runtime(tmp_path, *, enabled: bool = True, items: list[Task] | None = None) -> HemsRuntime:
    settings = Settings(
        data_dir=tmp_path,
        database_url=f"sqlite:///{tmp_path / 'tasks-runtime.db'}",
    )
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.features.tasks = enabled
    config.ev.mode = "fast"
    config.battery.allow_grid_charge = True
    config.battery.grid_charge_tax_ack = True
    config.tasks.items = items or []
    return HemsRuntime(settings, config, store)


def task_geen_accu() -> Task:
    return Task(
        id="geen_accu",
        name="Geen accu naar de auto",
        kind=TaskKind.POLICY,
        priority=60,
        conditions=[
            TaskCard(id="c1", type="ev_connected"),
            TaskCard(id="c2", type="price_is_above", args={"ct": 22}),
        ],
        actions=[TaskCard(id="a1", type="ev_battery_support", args={"allowed": "no"})],
    )


def set_expensive_prices(runtime: HemsRuntime, now: datetime = NOW) -> None:
    runtime.prices = PriceSeries(
        slots=[
            PriceSlot(
                start=now + index * timedelta(minutes=15),
                end=now + (index + 1) * timedelta(minutes=15),
                import_eur_kwh=0.30,
                export_eur_kwh=0.05,
            )
            for index in range(8)
        ]
    )


def test_tasks_disabled_by_default(tmp_path) -> None:
    runtime = make_runtime(tmp_path, enabled=False, items=[task_geen_accu()])
    tick = runtime.tasks.tick(NOW)
    assert tick.was_disabled is True
    assert runtime.tasks.status()["enabled"] is False
    assert runtime.tasks.status()["count"] == 1
    assert runtime.tasks.status()["valid_count"] == 1


def test_tasks_stay_idle_when_the_planner_is_off(tmp_path) -> None:
    runtime = make_runtime(tmp_path, items=[task_geen_accu()])
    runtime.config.optimizer.strategy = StrategyName.OFF
    runtime.house = HouseState(
        now=NOW,
        ev=EvState(connected=True, charging=True, soc_pct=40.0),
        battery=BatteryState(soc_pct=60.0),
    )
    set_expensive_prices(runtime)

    tick = runtime.tasks.tick(NOW)

    assert tick.step.planner.ev_battery_support is None
    assert not any(trace.task_id == "geen_accu" for trace in tick.step.traces)


def test_task_with_opt_in_runs_when_the_planner_is_off(tmp_path) -> None:
    task = task_geen_accu().model_copy(update={"run_without_planner": True})
    runtime = make_runtime(tmp_path, items=[task])
    runtime.config.optimizer.strategy = StrategyName.OFF
    runtime.house = HouseState(
        now=NOW,
        ev=EvState(connected=True, charging=True, soc_pct=40.0),
        battery=BatteryState(soc_pct=60.0),
    )
    set_expensive_prices(runtime)

    tick = runtime.tasks.tick(NOW)

    assert tick.step.planner.ev_battery_support is False
    assert any(trace.task_id == "geen_accu" and trace.matched for trace in tick.step.traces)


@pytest.mark.asyncio
async def test_task_override_is_applied_without_a_plan(tmp_path, monkeypatch) -> None:
    runtime = make_runtime(tmp_path)
    runtime.config.optimizer.strategy = StrategyName.OFF
    runtime.config.battery.enabled = True
    runtime.house = HouseState(
        now=NOW,
        battery=BatteryState(online=True, soc_pct=60.0, power_w=0.0),
    )
    runtime.tasks.step.overrides = TaskOverrides(battery_mode="hold")
    runtime.tasks.step.overrides.sources["battery_mode"] = ["Testtaak"]
    commands = []

    async def fake_apply(command):
        commands.append(command)
        return CommandResult(asset_id=command.asset_id, command_id="test", ok=True, message="ok")

    monkeypatch.setattr(runtime, "_apply_control", fake_apply)
    monkeypatch.setattr(
        runtime,
        "_asset_capabilities",
        lambda asset_id: {Capability.SET_POWER, Capability.SET_ON_OFF},
    )

    await runtime._apply_task_overrides_without_plan()

    battery = next(
        command
        for command in commands
        if command.asset_id == runtime.config.battery.asset_id
    )
    assert battery.mode == "hold"
    assert battery.source is ControlSource.TASK
    assert "planner uit" in battery.reason.lower()


def test_tick_builds_policy_and_planner_intents(tmp_path) -> None:
    runtime = make_runtime(tmp_path, items=[task_geen_accu()])
    runtime.house = HouseState(
        now=NOW,
        ev=EvState(connected=True, charging=True, soc_pct=40.0),
        battery=BatteryState(soc_pct=60.0),
    )
    set_expensive_prices(runtime)
    tick = runtime.tasks.tick(NOW)
    assert tick.step.planner.ev_battery_support is False
    assert tick.planner_changed is True
    assert tick.step.trace("geen_accu").matched is True
    status = runtime.tasks.status()
    assert status["planner"]["ev_battery_support"] is False
    assert status["active"][0]["task_id"] == "geen_accu"


def test_disabling_feature_releases_overrides(tmp_path) -> None:
    runtime = make_runtime(tmp_path, items=[task_geen_accu()])
    runtime.house = HouseState(now=NOW, ev=EvState(connected=True), battery=BatteryState(soc_pct=60.0))
    set_expensive_prices(runtime)
    runtime.tasks.tick(NOW)
    assert runtime.tasks.planner.ev_battery_support is False
    runtime.config.features.tasks = False
    tick = runtime.tasks.tick(NOW)
    assert tick.was_disabled is True
    assert tick.overrides_changed is True
    assert runtime.tasks.planner.ev_battery_support is None


def test_optimizer_params_apply_planner_limits(tmp_path) -> None:
    runtime = make_runtime(tmp_path)
    runtime.config.battery.max_charge_price_eur_kwh = 0.25
    runtime.tasks.step.planner = PlannerIntents(
        ev_battery_support=False,
        battery_grid_charge=False,
        battery_max_charge_price_eur_kwh=0.12,
        battery_reserve_pct=40.0,
        battery_reserve_until=NOW + timedelta(hours=8),
    )
    params = runtime._optimizer_params(None)
    assert params.ev_allow_battery_support is False
    assert params.battery_allow_grid_charge is False
    assert params.battery_max_charge_price_eur_kwh == pytest.approx(0.12)
    assert params.battery_reserve_until_pct == pytest.approx(40.0)
    assert params.battery_reserve_until == NOW + timedelta(hours=8)


def test_optimizer_params_do_not_widen_grid_charge(tmp_path) -> None:
    runtime = make_runtime(tmp_path)
    runtime.config.battery.allow_grid_charge = False
    runtime.tasks.step.planner = PlannerIntents(battery_grid_charge=True)
    params = runtime._optimizer_params(None)
    assert params.battery_allow_grid_charge is False


def test_task_battery_helper(tmp_path) -> None:
    runtime = make_runtime(tmp_path)
    value, mode, _ = runtime._task_battery(-2000.0, "setpoint", "test")
    assert (value, mode) == (-2000.0, "setpoint")
    runtime.tasks.step.overrides = TaskOverrides(battery_block_discharge=True)
    value, mode, _ = runtime._task_battery(-2000.0, "setpoint", "test")
    assert (value, mode) == (0.0, "hold")
    runtime.tasks.step.overrides = TaskOverrides(battery_mode="hold", battery_power_w=0.0)
    value, mode, _ = runtime._task_battery(1500.0, "setpoint", "test")
    assert (value, mode) == (0.0, "hold")
    runtime.tasks.step.overrides = TaskOverrides(battery_mode="setpoint", battery_power_w=1200.0)
    value, mode, _ = runtime._task_battery(0.0, "hold", "test")
    assert (value, mode) == (1200.0, "setpoint")


@pytest.mark.asyncio
async def test_notify_event_is_recorded(tmp_path) -> None:
    runtime = make_runtime(tmp_path)
    event = TaskEvent(
        task_id="melding",
        task_name="Melding",
        card=TaskCard(id="a1", type="notify", args={"message": "Hallo", "level": "warning"}),
    )
    await runtime._apply_task_event(event)
    assert runtime.tasks.notifications[0]["message"] == "Hallo"
    assert runtime.tasks.notifications[0]["level"] == "warning"


@pytest.mark.asyncio
async def test_unknown_asset_event_raises(tmp_path) -> None:
    runtime = make_runtime(tmp_path)
    event = TaskEvent(
        task_id="plug",
        task_name="Plug",
        card=TaskCard(id="a1", type="plug_set_on", args={"asset": "bestaat_niet", "on": "on"}),
    )
    with pytest.raises(ValueError, match="onbekend apparaat"):
        await runtime._apply_task_event(event)


def test_control_source_task_authority() -> None:
    from hems.core.control_plane import SOURCE_AUTHORITY, AuthorityLevel

    assert SOURCE_AUTHORITY[ControlSource.TASK] is AuthorityLevel.TASK
    assert AuthorityLevel.OPTIMIZER < AuthorityLevel.TASK < AuthorityLevel.USER < AuthorityLevel.SAFETY


def test_update_config_reloads_tasks(tmp_path) -> None:
    runtime = make_runtime(tmp_path)
    assert runtime.tasks.task("nieuw") is None
    config = runtime.config.model_copy(deep=True)
    config.tasks.items = [task_geen_accu().model_copy(update={"id": "nieuw"})]
    runtime.update_config(config)
    assert runtime.tasks.task("nieuw") is not None


def test_status_exposes_tasks(tmp_path) -> None:
    runtime = make_runtime(tmp_path, items=[task_geen_accu()])
    status = runtime.status()
    assert status.tasks["enabled"] is True
    assert status.tasks["count"] == 1


def test_invalid_task_is_reported_not_fatal(tmp_path) -> None:
    broken = Task(
        id="broken",
        name="Kapot",
        kind=TaskKind.POLICY,
        conditions=[TaskCard(id="c1", type="price_is_above", args={"ct": "geen getal"})],
        actions=[TaskCard(id="a1", type="ev_pause")],
    )
    runtime = make_runtime(tmp_path, items=[broken])
    assert runtime.tasks.status()["valid_count"] == 0
    assert runtime.tasks.status()["errors"]
    tick = runtime.tasks.tick(NOW)
    assert tick.step.overrides.ev_pause is False


def test_circuit_breaker_blocks_failing_task(tmp_path) -> None:
    runtime = make_runtime(tmp_path, items=[task_geen_accu()])
    for _ in range(5):
        runtime.tasks.record_failure("geen_accu", "adapterfout")
    assert "geen_accu" in runtime.tasks.blocked
    runtime.house = HouseState(now=NOW, ev=EvState(connected=True), battery=BatteryState(soc_pct=60.0))
    set_expensive_prices(runtime)
    tick = runtime.tasks.tick(NOW)
    assert tick.step.trace("geen_accu") is None
    status = runtime.tasks.status()
    assert status["blocked"] == ["geen_accu"]
    assert any("vijf" in warning for warning in status["warnings"])


def test_success_resets_failure_counter(tmp_path) -> None:
    runtime = make_runtime(tmp_path)
    for _ in range(4):
        runtime.tasks.record_failure("taak", "fout")
    runtime.tasks.record_success("taak")
    for _ in range(4):
        runtime.tasks.record_failure("taak", "fout")
    assert "taak" not in runtime.tasks.blocked


@pytest.mark.asyncio
async def test_apply_slot_applies_battery_hold_override(tmp_path, monkeypatch) -> None:
    from hems.core.domain import CommandResult, Plan, PlanReason, PlanSlot

    runtime = make_runtime(tmp_path)
    runtime.house = HouseState(
        now=NOW,
        battery=BatteryState(soc_pct=60.0),
        ev=EvState(connected=False),
    )
    slot = PlanSlot(
        start=NOW,
        end=NOW + timedelta(minutes=15),
        battery_charge_w=2000.0,
        reason=PlanReason.PRICE,
    )
    plan = Plan(plan_id="p", horizon_start=NOW, horizon_end=NOW + timedelta(minutes=15), slots=[slot])
    captured = []

    async def fake_apply(command):
        captured.append(command)
        return CommandResult(
            asset_id=command.asset_id,
            command_id="test",
            ok=True,
            applied=True,
            message="ok",
        )

    monkeypatch.setattr(runtime, "_apply_control", fake_apply)
    runtime.tasks.step.overrides = TaskOverrides(
        battery_mode="hold",
        battery_power_w=0.0,
        sources={"battery_mode": ["Testtaak"]},
    )
    await runtime._apply_slot(plan, slot, force=True)
    battery = next(command for command in captured if command.asset_id == "battery")
    assert battery.value == 0.0
    assert battery.mode == "hold"
    assert "taak" in battery.reason


@pytest.mark.asyncio
async def test_apply_slot_leaves_ev_current_to_the_controller(tmp_path, monkeypatch) -> None:
    """De EV-stroom heeft één schrijver: de controller, niet _apply_slot."""

    from hems.core.domain import CommandResult, Plan, PlanReason, PlanSlot

    runtime = make_runtime(tmp_path)
    runtime.config.ev.mode = "smart"
    runtime.house = HouseState(
        now=NOW,
        battery=None,
        ev=EvState(connected=True, charging=True, soc_pct=40.0, current_a=16.0),
    )
    slot = PlanSlot(
        start=NOW,
        end=NOW + timedelta(minutes=15),
        ev_current_a=16.0,
        reason=PlanReason.PRICE,
    )
    plan = Plan(plan_id="p", horizon_start=NOW, horizon_end=NOW + timedelta(minutes=15), slots=[slot])
    captured = []

    async def fake_apply(command):
        captured.append(command)
        return CommandResult(
            asset_id=command.asset_id,
            command_id="test",
            ok=True,
            applied=True,
            message="ok",
        )

    monkeypatch.setattr(runtime, "_apply_control", fake_apply)
    runtime.tasks.step.overrides = TaskOverrides(ev_pause=True)
    await runtime._apply_slot(plan, slot, force=True)
    assert not any(command.asset_id == "ev_charger" for command in captured)


async def test_plug_hold_applies_and_restores(tmp_path, monkeypatch) -> None:
    from hems.core.domain import AssetConfig, AssetKind, CommandAction

    runtime = make_runtime(tmp_path)
    runtime.config.assets = [
        AssetConfig(
            id="plug",
            name="Quooker",
            kind=AssetKind.SMART_PLUG,
            adapter="ha",
            capabilities=[Capability.SET_ON_OFF],
        )
    ]
    calls = []

    async def fake_apply(command):
        calls.append((command.asset_id, command.action, command.value))
        return CommandResult(asset_id=command.asset_id, ok=True, message="")

    async def fake_log(*args, **kwargs):
        return None

    monkeypatch.setattr(runtime, "_apply_control", fake_apply)
    monkeypatch.setattr(runtime.store, "log_command", fake_log)
    monkeypatch.setattr(runtime.gate, "allow", lambda *args, **kwargs: True)

    runtime.tasks.step.overrides = TaskOverrides(plug_holds={"plug": False})
    await runtime._apply_plug_holds(runtime.tasks.overrides)
    assert ("plug", CommandAction.SET_ON_OFF, 0.0) in calls

    # Vervalt de taak, dan herstelt de stekker naar "aan".
    runtime.tasks.step.overrides = TaskOverrides()
    await runtime._apply_plug_holds(runtime.tasks.overrides)
    assert ("plug", CommandAction.SET_ON_OFF, 1.0) in calls
