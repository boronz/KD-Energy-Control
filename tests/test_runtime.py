from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest

from hems.config import APP_DEFAULT_CONFIG, DEFAULT_CONFIG, AdapterConfig, Settings
from hems.core.domain import (
    AssetConfig,
    AssetKind,
    AssetState,
    BatteryState,
    Capability,
    CommandAction,
    CommandResult,
    ControlCommand,
    ControlSource,
    EvState,
    MeterReading,
    OptimizationInput,
    OptimizationParams,
    Plan,
    PlanSlot,
    PriceSlot,
    StrategyName,
    TimeSlot,
)
from hems.core.ledger import LedgerStore
from hems.core.timeutil import UTC, floor_to
from hems.runtime.engine import HemsRuntime
from hems.runtime.manager import AdapterManager
from hems.storage.database import Database


@pytest.mark.asyncio
async def test_runtime_produces_plan_with_simulator(tmp_path) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'runtime.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.optimizer.dry_run = True
    config.setup_completed = True
    config.optimizer.time_limit_s = 10.0
    # Maak de test tijdsonafhankelijk: een harde 80%-deadline kan 's ochtends
    # onhaalbaar zijn en dan terecht op de heuristische fallback uitkomen.
    config.ev.vehicles[0].target_soc_pct = 50.0
    config.ev.vehicles[0].deadline_hard = False
    runtime = HemsRuntime(settings, config, store)
    await runtime.adapters.start_all()
    try:
        await runtime.refresh_house(force=True)
        slots = runtime._horizon_slots(datetime.now(UTC))
        runtime.prices = __import__("hems.core.domain", fromlist=["PriceSeries"]).PriceSeries(
            slots=[
                PriceSlot(
                    start=slot.start,
                    end=slot.end,
                    import_eur_kwh=0.30 if slot.start.hour < 12 else 0.10,
                    export_eur_kwh=0.05,
                )
                for slot in slots
            ]
        )
        plan = await runtime.run_optimizer()
        assert plan is not None
        assert len(plan.slots) >= 96
        assert plan.solver == "cvxpy-HIGHS"
        assert plan.feasible is True
        assert plan.slots[0].start == slots[0].start
        assert store.latest_plan() is not None
        assert runtime.optimizer_status.last_run is not None
    finally:
        await runtime.adapters.stop_all()


def test_safety_controller_reduces_battery_charge_when_ev_does_not_follow() -> None:
    from datetime import timedelta

    from hems.core.domain import EvState
    from hems.runtime.safety import SafetyController

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.grid.fuse_a = 25
    config.grid.safety_margin_a = 1
    config.safety.ev_throttle_grace_s = 3.0
    config.safety.dlb_overload_delay_s = 0.0
    if not any(asset.id == "battery" for asset in config.assets):
        config.assets.append(
            AssetConfig(
                id="battery",
                name="Batterij",
                kind=AssetKind.BATTERY,
                adapter="deye",
                capabilities=[Capability.SET_POWER],
            )
        )
    controller = SafetyController(config)
    now = datetime.now(UTC)
    meter = MeterReading(
        ts=now,
        power_import_w=14000.0,
        current_l1_a=26.5,
        current_l2_a=20.0,
        current_l3_a=20.0,
        phases=3,
    )
    ev = EvState(asset_id="ev_charger", connected=True, current_a=16.0, phases=3, soc_pct=50)
    battery = AssetState(
        asset_id="battery",
        kind=AssetKind.BATTERY,
        online=True,
        power_w=5000.0,
        soc_pct=50.0,
    )
    controller.evaluate(meter, ev, None, [battery], now=now)
    _, commands = controller.evaluate(
        meter, ev, None, [battery], now=now + timedelta(seconds=6)
    )
    battery_commands = [
        command for command in commands if command.asset_id == "battery" and command.action is CommandAction.SET_POWER
    ]
    assert battery_commands
    assert battery_commands[0].value is not None and battery_commands[0].value < 5000.0


def test_battery_headroom_uses_unused_ev_reservation(tmp_path) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'headroom.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    runtime = HemsRuntime(settings, DEFAULT_CONFIG.model_copy(deep=True), store)
    now = datetime.now(UTC)
    runtime.house = runtime.house.model_copy(
        update={
            "meter": MeterReading(
                ts=now,
                power_import_w=12000.0,
                current_l1_a=20.0,
                current_l2_a=10.0,
                current_l3_a=10.0,
                phases=3,
            ),
            "battery": BatteryState(online=True, soc_pct=50.0, power_w=3000.0),
            "ev": EvState(connected=True, power_w=7000.0, current_a=10.0),
        }
    )
    slot = PlanSlot(
        start=now,
        end=now + timedelta(minutes=15),
        ev_power_w=11000.0,
        battery_charge_w=3000.0,
    )

    adjusted = runtime._adjust_battery_for_headroom(slot, 3000.0)

    assert adjusted > 3000.0
    assert adjusted <= runtime._battery_charge_headroom_w() + 1e-6


@pytest.mark.asyncio
async def test_battery_headroom_guard_backs_off_before_ev(tmp_path, monkeypatch) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'guard.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    runtime = HemsRuntime(settings, DEFAULT_CONFIG.model_copy(deep=True), store)
    now = datetime.now(UTC)
    runtime.house = runtime.house.model_copy(
        update={
            "meter": MeterReading(
                ts=now,
                power_import_w=18000.0,
                current_l1_a=30.0,
                current_l2_a=10.0,
                current_l3_a=10.0,
                phases=3,
            ),
            "battery": BatteryState(online=True, soc_pct=50.0, power_w=3000.0),
        }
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

    guarded = await runtime._guard_battery_headroom(now)

    assert guarded is True
    assert commands
    assert commands[-1].value == 0.0
    assert commands[-1].asset_id == runtime.config.battery.asset_id


@pytest.mark.asyncio
async def test_blocked_battery_headroom_guard_does_not_suppress_safety(
    tmp_path, monkeypatch
) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'guard-blocked.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    runtime = HemsRuntime(settings, DEFAULT_CONFIG.model_copy(deep=True), store)
    now = datetime.now(UTC)
    runtime.house = runtime.house.model_copy(
        update={
            "meter": MeterReading(
                ts=now,
                power_import_w=18000.0,
                current_l1_a=30.0,
                current_l2_a=10.0,
                current_l3_a=10.0,
                phases=3,
            ),
            "battery": BatteryState(online=True, soc_pct=50.0, power_w=3000.0),
        }
    )

    async def fake_apply(command):
        return CommandResult(
            asset_id=command.asset_id,
            command_id="blocked",
            ok=False,
            message="geblokkeerd door safety (prioriteit 90)",
        )

    monkeypatch.setattr(runtime, "_apply_control", fake_apply)

    guarded = await runtime._guard_battery_headroom(now)

    assert guarded is False
    assert any("Batterij-hoofdruimteregeling mislukt" in warning for warning in runtime.warnings)


def test_dlb_trims_ev_between_start_and_emergency() -> None:
    from hems.core.domain import EvState
    from hems.runtime.safety import SafetyController

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.grid.fuse_a = 25
    config.safety.dlb_overload_delay_s = 0.0
    controller = SafetyController(config)
    now = datetime.now(UTC)
    meter = MeterReading(
        ts=now,
        power_import_w=14000.0,
        current_l1_a=26.5,
        current_l2_a=20.0,
        current_l3_a=20.0,
        phases=3,
    )
    ev = EvState(asset_id="ev_charger", connected=True, current_a=16.0, phases=3, soc_pct=50)

    status, first = controller.evaluate(meter, ev, None, now=now)
    assert status.dlb_active is True
    assert status.emergency_active is False
    assert first
    assert first[0].value == pytest.approx(15.0, abs=0.2)  # 16 - (26,5 - 25,5)


def test_dlb_does_not_switch_plugs_or_heat_pump() -> None:
    from hems.core.domain import EvState
    from hems.runtime.safety import SafetyController

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.grid.fuse_a = 25.0
    config.safety.dlb_overload_delay_s = 0.0
    config.assets.append(
        AssetConfig(id="heat_pump", name="WP", kind=AssetKind.HEAT_PUMP, adapter="sim", enabled=True)
    )
    config.assets.append(
        AssetConfig(id="plug", name="Plug", kind=AssetKind.SMART_PLUG, adapter="sim", enabled=True)
    )
    controller = SafetyController(config)
    now = datetime.now(UTC)
    meter = MeterReading(
        ts=now,
        power_import_w=15000.0,
        current_l1_a=26.5,
        current_l2_a=20.0,
        current_l3_a=20.0,
        phases=3,
    )
    ev = EvState(asset_id="ev_charger", connected=True, current_a=16.0, phases=3, soc_pct=50)
    states = [
        AssetState(asset_id="heat_pump", kind=AssetKind.HEAT_PUMP, power_w=3000.0),
        AssetState(asset_id="plug", kind=AssetKind.SMART_PLUG, power_w=500.0),
        AssetState(asset_id="battery", kind=AssetKind.BATTERY, power_w=2000.0),
    ]

    status, commands = controller.evaluate(meter, ev, None, states, now=now)

    assert status.dlb_active is True
    assert status.emergency_active is False
    assert not any(command.action is CommandAction.SET_ON_OFF for command in commands)


def test_safety_controller_reduces_ev_current(tmp_path) -> None:
    from hems.core.domain import EvState
    from hems.runtime.safety import SafetyController

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.grid.fuse_a = 25
    controller = SafetyController(config)
    now = datetime.now(UTC)
    meter = MeterReading(
        ts=now,
        power_import_w=8000.0,
        current_l1_a=30.0,
        current_l2_a=20.0,
        current_l3_a=20.0,
        phases=3,
    )
    ev = EvState(asset_id="ev_charger", connected=True, current_a=16.0, phases=3, soc_pct=50)
    status, commands = controller.evaluate(meter, ev, None, now=now)
    assert status.dlb_active is True
    assert commands
    assert commands[0].asset_id == "ev_charger"
    assert commands[0].value is not None and commands[0].value < 16.0


@pytest.mark.asyncio
async def test_optimizer_is_blocked_until_setup_completed(tmp_path) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'gate.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.setup_completed = False
    runtime = HemsRuntime(settings, config, store)
    result = await runtime.run_optimizer()
    assert result is None
    assert runtime.optimizer_status.feasible is False
    assert "Setup" in runtime.optimizer_status.error
    assert runtime.status().setup_required is True


def test_optimizer_params_use_plan_limit(tmp_path) -> None:
    from hems.core.limits import planning_limit_a, planning_limit_w

    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'plan.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.grid.fuse_a = 25.0
    runtime = HemsRuntime(settings, config, store)
    params = runtime._optimizer_params(None)
    assert planning_limit_a(config) == 24.0
    assert planning_limit_w(config) == 24.0 * 3 * 230.0
    assert params.grid_safety_margin_a == pytest.approx(1.0)


def test_emergency_cutoff_only_controls_ev_and_battery() -> None:
    from hems.core.domain import AssetKind, EvState
    from hems.runtime.safety import SafetyController

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.grid.fuse_a = 25.0
    config.assets.append(
        AssetConfig(id="heat_pump", name="WP", kind=AssetKind.HEAT_PUMP, adapter="sim", enabled=True)
    )
    config.assets.append(
        AssetConfig(id="plug", name="Plug", kind=AssetKind.SMART_PLUG, adapter="sim", enabled=True)
    )
    controller = SafetyController(config)
    now = datetime.now(UTC)
    meter = MeterReading(
        ts=now,
        power_import_w=25000.0,
        current_l1_a=28.0,
        current_l2_a=20.0,
        current_l3_a=20.0,
        phases=3,
    )
    ev = EvState(asset_id="ev_charger", connected=True, current_a=16.0, phases=3, soc_pct=50)
    states = [
        AssetState(asset_id="heat_pump", kind=AssetKind.HEAT_PUMP, power_w=3000.0, phase=1),
        AssetState(asset_id="plug", kind=AssetKind.SMART_PLUG, power_w=500.0),
        AssetState(asset_id="battery", kind=AssetKind.BATTERY, power_w=2000.0),
    ]
    status, commands = controller.evaluate(meter, ev, None, states, now=now)
    assert status.emergency_active is True
    assert status.recovery_phase == "wait"
    assert status.dlb_start_a == 25.5
    assert status.emergency_cutoff_a == 27.0
    actions = {(command.asset_id, command.action, round(float(command.value or 0.0), 1)) for command in commands}
    assert ("ev_charger", CommandAction.SET_CURRENT, 0.0) in actions
    assert ("battery", CommandAction.SET_POWER, 0.0) in actions
    # Stekkers en warmtepomp vallen niet meer onder de noodafschakeling;
    # gebruikers regelen dat via Taken.
    assert not any(command.action is CommandAction.SET_ON_OFF for command in commands)
    assert any("niet automatisch geschakeld" in action for action in status.actions)


def test_emergency_does_not_stop_battery_discharge() -> None:
    from hems.core.domain import AssetKind
    from hems.runtime.safety import SafetyController

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.grid.fuse_a = 25.0
    controller = SafetyController(config)
    now = datetime.now(UTC)
    meter = MeterReading(
        ts=now,
        power_import_w=25000.0,
        current_l1_a=28.0,
        current_l2_a=20.0,
        current_l3_a=20.0,
        phases=3,
    )
    states = [AssetState(asset_id="battery", kind=AssetKind.BATTERY, power_w=-2000.0)]
    _, commands = controller.evaluate(meter, None, None, states, now=now)
    assert not any(
        command.asset_id == "battery" and command.action is CommandAction.SET_POWER
        for command in commands
    )


def test_emergency_recovery_order_ev_then_battery() -> None:
    from hems.core.domain import AssetKind, EvState
    from hems.runtime.safety import SafetyController

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.grid.fuse_a = 25.0
    config.assets.append(
        AssetConfig(id="heat_pump", name="WP", kind=AssetKind.HEAT_PUMP, adapter="sim", enabled=True)
    )
    config.assets.append(
        AssetConfig(id="plug", name="Plug", kind=AssetKind.SMART_PLUG, adapter="sim", enabled=True)
    )
    config.ev.mode = "fast"
    config.safety.emergency_release_s = 10.0
    config.safety.recovery_ev_min_s = 10.0
    config.safety.recovery_ev_step_s = 5.0
    controller = SafetyController(config)
    now = datetime.now(UTC)

    def meter(current: float, at: datetime | None = None):
        return MeterReading(
            ts=at or now,
            power_import_w=current * 230.0 * 3,
            current_l1_a=current,
            current_l2_a=current,
            current_l3_a=current,
            phases=3,
        )

    ev = EvState(asset_id="ev_charger", connected=True, current_a=16.0, phases=3, soc_pct=50)
    states = [
        AssetState(asset_id="heat_pump", kind=AssetKind.HEAT_PUMP, power_w=3000.0),
        AssetState(asset_id="plug", kind=AssetKind.SMART_PLUG, power_w=500.0),
        AssetState(asset_id="battery", kind=AssetKind.BATTERY, power_w=2000.0),
    ]
    trigger = meter(28.0)
    status, _ = controller.evaluate(trigger, ev, None, states, now=now)
    assert status.emergency_active is True

    t = now + timedelta(seconds=1)
    status, _ = controller.evaluate(meter(20.0, t), ev, None, states, now=t)
    assert status.recovery_phase == "wait"
    t = t + timedelta(seconds=11)
    status, commands = controller.evaluate(meter(20.0, t), ev, None, states, now=t)
    assert status.recovery_phase == "ev_min"
    assert not any(command.action is CommandAction.SET_ON_OFF for command in commands)
    ev_cmds = [command for command in commands if command.asset_id == "ev_charger"]
    assert ev_cmds and ev_cmds[0].value == 6.0
    ev = ev.model_copy(update={"current_a": 6.0})

    t = t + timedelta(seconds=11)
    status, _ = controller.evaluate(meter(20.0, t), ev, None, states, now=t)
    assert status.recovery_phase == "ev_ramp"
    t = t + timedelta(seconds=11)
    status, commands = controller.evaluate(meter(20.0, t), ev, None, states, now=t)
    ev_cmds = [command for command in commands if command.asset_id == "ev_charger"]
    assert ev_cmds and ev_cmds[0].value == 7.0


def test_effective_grid_limit_uses_provider_fuse() -> None:
    from hems.core.limits import effective_grid_limit_a
    from hems.runtime.safety import SafetyController

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.grid.fuse_a = 25
    config.grid.safety_margin_a = 1
    assert effective_grid_limit_a(config) == 24

    controller = SafetyController(config)
    meter = MeterReading(
        ts=datetime.now(UTC),
        power_import_w=5000.0,
        current_l1_a=23.0,
        current_l2_a=10.0,
        current_l3_a=10.0,
        phases=3,
    )
    status, _ = controller.evaluate(meter, None, None, now=meter.ts)
    assert status.fuse_limit_a == 24
    assert status.effective_limit_a == 25.5
    assert status.dlb_start_a == 25.5
    assert status.emergency_cutoff_a == 27.0


def _grid_meter(
    source: str,
    *,
    currents: tuple[float, float, float],
    at: datetime,
    power_w: float = 700.0,
) -> MeterReading:
    return MeterReading(
        ts=at,
        received_ts=at,
        power_import_w=power_w,
        power_export_w=0.0,
        current_l1_a=currents[0],
        current_l2_a=currents[1],
        current_l3_a=currents[2],
        phases=3,
        source=source,
    )


def test_select_meter_prefers_fresh_p1_and_falls_back_to_deye() -> None:
    from hems.runtime.manager import select_meter

    now = datetime.now(UTC)
    p1 = _grid_meter("homewizard_p1", currents=(0.4, 1.4, 1.7), at=now)
    deye = _grid_meter("deye_ct", currents=(1.7, 0.4, 1.4), at=now)

    selected, warnings = select_meter([(100, "deye_10010200", deye), (110, "hw_100205", p1)], now)

    assert selected is not None
    assert selected.source == "homewizard_p1"
    assert not any("verouderd" in warning for warning in warnings)

    stale_p1 = _grid_meter("homewizard_p1", currents=(0.4, 1.4, 1.7), at=now - timedelta(seconds=30))
    selected, warnings = select_meter(
        [(100, "deye_10010200", deye), (110, "hw_100205", stale_p1)], now
    )
    assert selected is not None
    assert selected.source == "deye_ct"
    assert any("verouderd" in warning for warning in warnings)


def test_select_meter_uses_higher_current_for_safety_and_warns() -> None:
    from hems.runtime.manager import select_meter

    now = datetime.now(UTC)
    p1 = _grid_meter("homewizard_p1", currents=(10.0, 10.0, 10.0), at=now)
    deye = _grid_meter("deye_ct", currents=(14.0, 10.0, 10.0), at=now)

    selected, warnings = select_meter([(100, "deye_10010200", deye), (110, "hw_100205", p1)], now)

    assert selected is not None
    assert selected.source == "deye_ct"
    assert any("verschillen" in warning for warning in warnings)


def test_select_meter_warns_when_all_meters_are_stale() -> None:
    from hems.runtime.manager import select_meter

    now = datetime.now(UTC)
    stale = _grid_meter("homewizard_p1", currents=(1.0, 1.0, 1.0), at=now - timedelta(seconds=30))
    selected, warnings = select_meter([(110, "hw_100205", stale)], now)
    assert selected is not None
    assert any("Geen verse netmeting" in warning for warning in warnings)


def test_homewizard_p1_is_primary_above_deye_ct() -> None:
    from hems.plugins.deye.adapter import DeyeAdapter
    from hems.plugins.homewizard_p1.adapter import HomeWizardP1Adapter

    assert HomeWizardP1Adapter.meter_priority > DeyeAdapter.meter_priority


@pytest.mark.asyncio
async def test_read_only_battery_is_not_planned(tmp_path) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'gate-battery.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.setup_completed = True
    battery_asset = next(asset for asset in config.assets if asset.kind is AssetKind.BATTERY)
    battery_asset.capabilities = [Capability.MEASURE_POWER, Capability.READ_SOC]
    runtime = HemsRuntime(settings, config, store)
    await runtime.adapters.start_all()
    try:
        await runtime.refresh_house(force=True)
        assert runtime.house.battery is not None
        params = runtime._optimizer_params(runtime.house.ev)
        assert params.battery_enabled is False
        runtime.house.battery = runtime.house.battery.model_copy(update={"online": False})
        params = runtime._optimizer_params(runtime.house.ev)
        assert params.battery_enabled is False
    finally:
        await runtime.adapters.stop_all()


@pytest.mark.asyncio
async def test_thermal_state_works_for_read_only_heat_pump(tmp_path) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'thermal.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = APP_DEFAULT_CONFIG.model_copy(deep=True)
    config.heat_pump.enabled = True
    config.assets.append(
        AssetConfig(
            id="heat_pump",
            name="Weheat",
            kind=AssetKind.HEAT_PUMP,
            adapter="ha_bridge_x",
            capabilities=[Capability.MEASURE_POWER, Capability.READ_TEMPERATURE],
        )
    )
    runtime = HemsRuntime(settings, config, store)
    state = AssetState(
        asset_id="heat_pump",
        kind=AssetKind.HEAT_PUMP,
        power_w=900.0,
        extra={
            "indoor_temp_c": 20.5,
            "outdoor_temp_c": 4.0,
            "buffer_temp_c": 38.0,
            "dhw_temp_c": 50.0,
            "setpoint_c": 21.0,
            "on": True,
        },
    )
    thermal = runtime._thermal_state([state])
    assert thermal is not None
    assert thermal.power_w == 900.0
    assert thermal.indoor_temp_c == 20.5
    assert thermal.outdoor_temp_c == 4.0

    # Alleen meten: de optimizer mag de pomp niet inplannen zonder schrijfcapability.
    params = runtime._optimizer_params(None)
    assert params.heat_pump_enabled is False



@pytest.mark.asyncio
async def test_quarter_dispatcher_applies_new_slot_without_waiting_for_mpc(
    tmp_path, monkeypatch
) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'dispatch.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.optimizer.dry_run = False
    runtime = HemsRuntime(settings, config, store)
    start = floor_to(datetime.now(UTC), 15)
    plan = Plan(
        plan_id="a" * 32,
        horizon_start=start,
        horizon_end=start + timedelta(minutes=30),
        slots=[
            PlanSlot(start=start, end=start + timedelta(minutes=15)),
            PlanSlot(
                start=start + timedelta(minutes=15),
                end=start + timedelta(minutes=30),
            ),
        ],
    )
    runtime.plan = plan
    applied: list[datetime] = []

    async def fake_apply(_plan: Plan, slot: PlanSlot, *, force: bool = False) -> None:
        applied.append(slot.start)

    monkeypatch.setattr(runtime, "_apply_slot", fake_apply)
    await runtime._dispatch_quarter(start + timedelta(seconds=5))
    await runtime._dispatch_quarter(start + timedelta(seconds=20))
    assert applied == [start]
    await runtime._dispatch_quarter(start + timedelta(minutes=16))
    assert applied == [start, start + timedelta(minutes=15)]



def test_dynamic_target_picks_most_expensive_window(tmp_path) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'target.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.battery.dynamic_target = True
    config.battery.target_window_h = 4.0
    config.battery.target_margin_pct = 15.0
    runtime = HemsRuntime(settings, config, store)
    start = floor_to(datetime.now(UTC), 15)
    slots = [
        TimeSlot(start=start + timedelta(minutes=15 * index), end=start + timedelta(minutes=15 * (index + 1)))
        for index in range(96)
    ]
    prices = [
        PriceSlot(
            start=slot.start,
            end=slot.end,
            import_eur_kwh=0.50 if 68 <= index < 84 else 0.10,
            export_eur_kwh=0.05,
        )
        for index, slot in enumerate(slots)
    ]
    data = OptimizationInput(
        now=start,
        slots=slots,
        prices=prices,
        pv_w=[0.0] * 96,
        baseload_w=[500.0] * 96,
        battery=BatteryState(soc_pct=50.0, capacity_kwh=10.0, efficiency=0.95),
        params=OptimizationParams(battery_allow_grid_charge=True, battery_grid_charge_tax_ack=True),
    )
    runtime._apply_dynamic_target(data)
    assert data.params.battery_target_index == 68
    assert data.params.battery_target_kwh > 3.0
    assert data.params.battery_target_hard is True
    assert runtime._battery_target_info is not None
    assert runtime._battery_target_info["feasible"] is True
    assert runtime._battery_target_info["start_label"] == slots[68].start.astimezone(runtime.tz).strftime("%H:%M")



def test_safe_mode_blocks_all_adapter_writes() -> None:
    import asyncio

    manager = AdapterManager(DEFAULT_CONFIG.model_copy(deep=True))
    manager.set_safe_mode(True)
    result = asyncio.run(
        manager.apply(
            ControlCommand(
                asset_id="battery",
                action=CommandAction.SET_POWER,
                value=0.0,
                source=ControlSource.OPTIMIZER,
            )
        )
    )
    assert result.ok is False
    assert "Veilige modus" in result.message


def test_horizon_stops_at_last_known_price(tmp_path) -> None:
    from hems.core.domain import PriceSeries, PriceSource

    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'horizon.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    runtime = HemsRuntime(settings, DEFAULT_CONFIG.model_copy(deep=True), store)
    start = floor_to(datetime.now(UTC), 15)
    slots = []
    for index in range(96):
        slot_start = start + timedelta(minutes=15 * index)
        slots.append(
            PriceSlot(
                start=slot_start,
                end=slot_start + timedelta(minutes=15),
                import_eur_kwh=0.20,
                export_eur_kwh=0.05,
                source=PriceSource.EPEXPRIJZEN if index < 8 else PriceSource.FALLBACK,
            )
        )
    runtime.prices = PriceSeries(slots=slots)
    horizon = runtime._horizon_slots(start)
    assert len(horizon) == 8
    assert horizon[-1].end == slots[7].end


def test_grid_margin_zero_uses_full_fuse(tmp_path) -> None:
    from hems.core.limits import effective_grid_limit_a
    from hems.runtime.safety import SafetyController

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.grid.fuse_a = 25
    config.grid.safety_margin_a = 0
    assert effective_grid_limit_a(config) == 25
    controller = SafetyController(config)
    assert controller.fuse_limit_a == 25
    assert controller.effective_limit_a == 25


def test_planned_battery_charge_pre_throttles_ev(tmp_path) -> None:
    from hems.core.domain import EvState

    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'guard.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.grid.fuse_a = 25
    config.grid.safety_margin_a = 0
    config.ev.enabled = True
    config.ev.max_current_a = 16
    config.ev.phases = 3
    config.ev.pv_priority = "battery_first"
    runtime = HemsRuntime(settings, config, store)
    runtime.house.ev = EvState(asset_id="ev_charger", connected=True, current_a=16, phases=3)
    slot = PlanSlot(
        start=datetime.now(UTC),
        end=datetime.now(UTC) + timedelta(minutes=15),
        ev_current_a=16,
        ev_power_w=11040,
        battery_charge_w=11000,
        baseload_w=1000,
    )
    limited = runtime._fuse_guard_values(slot)[0]
    assert 0 < limited < 16

    config.ev.pv_priority = "ev_first"
    runtime.config = config
    limited_ev, limited_battery = runtime._fuse_guard_values(slot)
    assert limited_ev == 16
    assert 0 < limited_battery < 11000


def test_dlb_holds_throttle_before_restoring_ev() -> None:
    from hems.core.domain import EvState
    from hems.runtime.safety import SafetyController

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.grid.fuse_a = 25
    config.grid.safety_margin_a = 0
    config.safety.dlb_recovery_s = 30.0
    config.safety.dlb_overload_delay_s = 0.0
    controller = SafetyController(config)
    now = datetime.now(UTC)
    ev = EvState(asset_id="ev_charger", connected=True, current_a=16.0, phases=3, soc_pct=50)
    plan = Plan(
        plan_id="dlb-test",
        horizon_start=now,
        horizon_end=now + timedelta(hours=1),
        slots=[PlanSlot(start=now, end=now + timedelta(minutes=15), ev_current_a=16.0)],
    )
    over = MeterReading(
        ts=now,
        power_import_w=18000.0,
        current_l1_a=26.6,
        current_l2_a=16.0,
        current_l3_a=16.0,
        phases=3,
    )
    status, commands = controller.evaluate(over, ev, plan, now=now)
    assert status.dlb_active is True
    assert commands

    safe = MeterReading(
        ts=now + timedelta(seconds=2),
        power_import_w=6000.0,
        current_l1_a=20.0,
        current_l2_a=10.0,
        current_l3_a=10.0,
        phases=3,
    )
    status_hold, commands_hold = controller.evaluate(safe, ev, plan, now=now + timedelta(seconds=2))
    assert status_hold.dlb_active is True
    assert not commands_hold

    status_after, _ = controller.evaluate(safe, ev, plan, now=now + timedelta(seconds=40))
    assert status_after.dlb_active is False


def test_dynamic_target_lowers_unreachable_target(tmp_path) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'target-unreachable.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.battery.dynamic_target = True
    config.battery.target_window_h = 4.0
    config.battery.target_margin_pct = 15.0
    runtime = HemsRuntime(settings, config, store)
    start = floor_to(datetime.now(UTC), 15)
    slots = [
        TimeSlot(start=start + timedelta(minutes=15 * index), end=start + timedelta(minutes=15 * (index + 1)))
        for index in range(40)
    ]
    prices = [
        PriceSlot(start=slot.start, end=slot.end, import_eur_kwh=0.60 if 24 <= index < 40 else 0.10, export_eur_kwh=0.05)
        for index, slot in enumerate(slots)
    ]
    data = OptimizationInput(
        now=start,
        slots=slots,
        prices=prices,
        pv_w=[0.0] * 40,
        baseload_w=[2000.0] * 40,
        battery=BatteryState(soc_pct=50.0, capacity_kwh=10.0, efficiency=0.95),
        params=OptimizationParams(battery_allow_grid_charge=False, battery_grid_charge_tax_ack=False),
    )
    runtime._apply_dynamic_target(data)
    info = runtime._battery_target_info
    assert info is not None
    assert info["feasible"] is False
    assert info["shortfall_kwh"] > 0.0
    assert data.params.battery_target_hard is True
    assert data.params.battery_target_kwh == pytest.approx(5.0, abs=0.01)


def test_fast_ev_has_no_optimizer_reservation(tmp_path) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'fast-ev.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.ev.enabled = True
    config.ev.mode = "fast"
    config.ev.min_current_a = 6.0
    config.ev.max_current_a = 16.0
    runtime = HemsRuntime(settings, config, store)
    ev = EvState(
        connected=True,
        soc_pct=50.0,
        target_soc_pct=80.0,
        power_w=0.0,
        battery_capacity_kwh=60.0,
    )
    params = runtime._optimizer_params(ev)
    assert params.ev_enabled is False



def test_energy_priority_ev_minimum_overrides_battery_first(tmp_path) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'priority-min.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.ev.enabled = True
    config.ev.mode = "fast"
    config.ev.pv_priority = "battery_first"
    runtime = HemsRuntime(settings, config, store)
    now = datetime.now(UTC)
    ev = EvState(
        connected=True,
        charging=True,
        soc_pct=10.0,
        target_soc_pct=80.0,
        minimum_soc_pct=10.0,
        power_w=7000.0,
        current_a=10.0,
    )
    priority, reason = runtime._effective_energy_priority(now, ev)
    assert priority == "ev_first"
    assert "minimum-SoC" in reason



def test_dynamic_target_does_not_force_topup_at_high_soc(tmp_path) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'target-units.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.battery.dynamic_target = True
    config.battery.target_window_h = 3.0
    config.battery.target_margin_pct = 15.0
    runtime = HemsRuntime(settings, config, store)
    start = floor_to(datetime.now(UTC), 15)
    slots = [
        TimeSlot(start=start + timedelta(minutes=15 * index), end=start + timedelta(minutes=15 * (index + 1)))
        for index in range(96)
    ]
    prices = [
        PriceSlot(
            start=slot.start,
            end=slot.end,
            import_eur_kwh=0.50 if 68 <= index < 80 else 0.10,
            export_eur_kwh=0.05,
        )
        for index, slot in enumerate(slots)
    ]
    battery = BatteryState(soc_pct=89.0, capacity_kwh=32.0, efficiency=0.95)
    data = OptimizationInput(
        now=start,
        slots=slots,
        prices=prices,
        pv_w=[0.0] * 96,
        baseload_w=[1000.0] * 96,
        battery=battery,
        params=OptimizationParams(battery_allow_grid_charge=True, battery_grid_charge_tax_ack=True),
    )

    runtime._apply_dynamic_target(data)

    stored_kwh = 0.89 * 32.0
    assert data.params.battery_target_kwh <= stored_kwh + 0.01
    assert runtime._battery_target_info is not None
    assert runtime._battery_target_info["requested_kwh"] < 10.0


@pytest.mark.asyncio
async def test_local_self_consumption_does_not_release_planned_discharge(tmp_path, monkeypatch) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'local-mode.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.battery.enabled = True
    config.battery.local_self_consumption = True
    config.assets = [
        AssetConfig(
            id=config.battery.asset_id,
            name="Accu",
            kind=AssetKind.BATTERY,
            adapter="test",
            capabilities=[Capability.SET_POWER],
        )
    ]
    runtime = HemsRuntime(settings, config, store)
    now = datetime.now(UTC)
    slot = PlanSlot(
        start=now,
        end=now + timedelta(minutes=15),
        battery_discharge_w=1000.0,
        grid_import_w=0.0,
        grid_export_w=0.0,
        ev_power_w=0.0,
        battery_charge_w=0.0,
    )
    plan = Plan(
        plan_id="local-mode",
        horizon_start=now,
        horizon_end=now + timedelta(minutes=15),
        slots=[slot],
    )
    runtime.house = runtime.house.model_copy(
        update={"battery": BatteryState(online=True, soc_pct=60.0, power_w=0.0)}
    )
    commands = []

    async def fake_apply(command):
        commands.append(command)
        return CommandResult(asset_id=command.asset_id, command_id="test", ok=True, message="ok")

    monkeypatch.setattr(runtime, "_apply_control", fake_apply)
    await runtime._apply_slot(plan, slot, force=True)

    battery = next(command for command in commands if command.asset_id == config.battery.asset_id)
    assert battery.mode == "setpoint"
    assert battery.value == pytest.approx(-1000.0)


@pytest.mark.asyncio
async def test_local_self_consumption_only_on_explicit_self_consumption(tmp_path, monkeypatch) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'explicit-local.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.battery.enabled = True
    config.battery.local_self_consumption = True
    config.assets = [
        AssetConfig(
            id=config.battery.asset_id,
            name="Accu",
            kind=AssetKind.BATTERY,
            adapter="test",
            capabilities=[Capability.SET_POWER],
        )
    ]
    runtime = HemsRuntime(settings, config, store)
    runtime.house = runtime.house.model_copy(
        update={"battery": BatteryState(online=True, soc_pct=60.0, power_w=0.0)}
    )
    commands = []

    async def fake_apply(command):
        commands.append(command)
        return CommandResult(asset_id=command.asset_id, command_id="test", ok=True, message="ok")

    monkeypatch.setattr(runtime, "_apply_control", fake_apply)
    now = datetime.now(UTC)
    for reason, expected_mode in [("idle", "setpoint"), ("self_consumption", "self_consumption")]:
        slot = PlanSlot(
            start=now,
            end=now + timedelta(minutes=15),
            battery_charge_w=0.0,
            battery_discharge_w=0.0,
            grid_import_w=0.0,
            grid_export_w=0.0,
            ev_power_w=0.0,
            reason=reason,
        )
        plan = Plan(plan_id=f"local-{reason}", horizon_start=now, horizon_end=slot.end, slots=[slot])
        commands.clear()
        await runtime._apply_slot(plan, slot, force=True)
        battery = next(command for command in commands if command.asset_id == config.battery.asset_id)
        assert battery.mode == expected_mode


@pytest.mark.asyncio
async def test_thermal_state_tolerates_null_heat_pump_fields(tmp_path) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'thermal-null.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = APP_DEFAULT_CONFIG.model_copy(deep=True)
    config.heat_pump.enabled = True
    config.assets.append(
        AssetConfig(
            id="heat_pump",
            name="Weheat",
            kind=AssetKind.HEAT_PUMP,
            adapter="ha_bridge_x",
            capabilities=[Capability.MEASURE_POWER, Capability.READ_TEMPERATURE],
        )
    )
    runtime = HemsRuntime(settings, config, store)
    state = AssetState(
        asset_id="heat_pump",
        kind=AssetKind.HEAT_PUMP,
        power_w=0.0,
        extra={
            "setpoint_c": None,
            "buffer_setpoint_c": None,
            "dhw_setpoint_c": None,
            "sg_ready_state": None,
        },
    )
    thermal = runtime._thermal_state([state])
    assert thermal is not None
    assert thermal.setpoint_c == 20.0
    assert thermal.buffer_setpoint_c == 45.0
    assert thermal.dhw_setpoint_c == 55.0
    assert thermal.sg_ready_state == 2


def test_safety_waits_for_feedback_after_ev_command() -> None:
    from hems.runtime.safety import SafetyController
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.grid.fuse_a = 25.0
    config.grid.safety_margin_a = 1.0
    config.safety.ev_feedback_settle_s = 5.0
    config.safety.dlb_overload_delay_s = 0.0
    controller = SafetyController(config)
    now = datetime.now(UTC)
    meter = MeterReading(
        ts=now,
        power_import_w=14000.0,
        current_l1_a=26.5,
        current_l2_a=10.0,
        current_l3_a=10.0,
        phases=3,
    )
    ev = EvState(
        asset_id=config.ev.asset_id,
        connected=True,
        charging=True,
        current_a=16.0,
        power_w=11000.0,
        phases=3,
    )
    first_status, first_commands = controller.evaluate(meter, ev, None, now=now)
    assert first_status.dlb_active is True
    assert any(command.action is CommandAction.SET_CURRENT for command in first_commands)

    second_status, second_commands = controller.evaluate(
        meter, ev, None, now=now + timedelta(seconds=1)
    )
    assert second_status.dlb_active is True
    assert second_commands == []
    assert any("Wacht" in action for action in second_status.actions)


def test_safety_does_not_stop_ev_on_empty_plan_in_fast_mode() -> None:
    from hems.runtime.safety import SafetyController
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.ev.mode = "fast"
    config.grid.fuse_a = 25.0
    config.grid.safety_margin_a = 1.0
    controller = SafetyController(config)
    now = datetime.now(UTC)
    meter = MeterReading(
        ts=now,
        power_import_w=3000.0,
        current_l1_a=10.0,
        current_l2_a=10.0,
        current_l3_a=10.0,
        phases=3,
    )
    ev = EvState(
        asset_id=config.ev.asset_id,
        connected=True,
        charging=True,
        current_a=6.0,
        power_w=4140.0,
        phases=3,
    )
    plan = Plan(
        plan_id="fast-empty-ev",
        horizon_start=now,
        horizon_end=now + timedelta(minutes=15),
        slots=[
            PlanSlot(
                start=now,
                end=now + timedelta(minutes=15),
                ev_power_w=0.0,
                ev_current_a=0.0,
            )
        ],
    )
    controller._ev_limit = 0.0
    _, commands = controller.evaluate(meter, ev, plan, now=now)
    assert not any(
        command.reason == "Plan vraagt geen EV-lading" for command in commands
    )



def test_dlb_waits_for_confirmation_before_small_overload_action() -> None:
    from hems.runtime.safety import SafetyController

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.grid.fuse_a = 25.0
    config.grid.safety_margin_a = 0.0
    config.safety.dlb_overload_delay_s = 5.0
    config.safety.dlb_emergency_extra_a = 5.0
    controller = SafetyController(config)
    now = datetime.now(UTC)
    ev = EvState(asset_id="ev_charger", connected=True, current_a=16.0, phases=3, soc_pct=50)
    meter = MeterReading(
        ts=now,
        power_import_w=18000.0,
        current_l1_a=26.6,
        current_l2_a=16.0,
        current_l3_a=16.0,
        phases=3,
    )
    status, commands = controller.evaluate(meter, ev, None, now=now)
    assert status.dlb_active is True
    assert commands == []
    assert any("Wacht" in action for action in status.actions)

    _, commands_after = controller.evaluate(
        meter, ev, None, now=now + timedelta(seconds=5)
    )
    assert commands_after


def test_dlb_emergency_overload_bypasses_confirmation_delay() -> None:
    from hems.runtime.safety import SafetyController

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.grid.fuse_a = 25.0
    config.grid.safety_margin_a = 0.0
    config.safety.dlb_overload_delay_s = 30.0
    config.safety.dlb_emergency_extra_a = 5.0
    controller = SafetyController(config)
    now = datetime.now(UTC)
    ev = EvState(asset_id="ev_charger", connected=True, current_a=16.0, phases=3, soc_pct=50)
    meter = MeterReading(
        ts=now,
        power_import_w=22000.0,
        current_l1_a=31.0,
        current_l2_a=16.0,
        current_l3_a=16.0,
        phases=3,
    )
    status, commands = controller.evaluate(meter, ev, None, now=now)
    assert status.dlb_active is True
    assert commands


def test_data_health_stale_meter_skips_dlb_wait_when_enabled() -> None:
    from hems.runtime.safety import SafetyController

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.grid.fuse_a = 25.0
    config.grid.safety_margin_a = 0.0
    config.safety.dlb_overload_delay_s = 30.0
    controller = SafetyController(config)
    now = datetime.now(UTC)
    # Eerst een verse meting, zodat de startup-guard niet meer actief is.
    fresh = MeterReading(
        ts=now - timedelta(seconds=1),
        received_ts=now - timedelta(seconds=1),
        source_ts=now - timedelta(seconds=1),
        quality="good",
        current_l1_a=10.0,
        current_l2_a=10.0,
        current_l3_a=10.0,
        phases=3,
    )
    ev = EvState(asset_id=config.ev.asset_id, connected=True, current_a=16.0, phases=3)
    controller.evaluate(fresh, ev, None, now=now - timedelta(seconds=1))
    meter = MeterReading(
        ts=now - timedelta(seconds=30),
        received_ts=now - timedelta(seconds=30),
        source_ts=now - timedelta(seconds=30),
        quality="stale",
        current_l1_a=26.6,
        current_l2_a=16.0,
        current_l3_a=16.0,
        phases=3,
    )
    status, commands = controller.evaluate(meter, ev, None, now=now)
    assert status.dlb_active is True
    assert commands
    assert any("verouderd" in action for action in status.actions)


def test_data_health_fresh_reading_still_uses_confirmation_delay() -> None:
    from hems.runtime.safety import SafetyController

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.grid.fuse_a = 25.0
    config.grid.safety_margin_a = 0.0
    config.safety.dlb_overload_delay_s = 30.0
    controller = SafetyController(config)
    now = datetime.now(UTC)
    meter = MeterReading(
        ts=now,
        received_ts=now,
        source_ts=now,
        quality="good",
        current_l1_a=26.6,
        current_l2_a=16.0,
        current_l3_a=16.0,
        phases=3,
    )
    ev = EvState(asset_id=config.ev.asset_id, connected=True, current_a=16.0, phases=3)
    status, commands = controller.evaluate(meter, ev, None, now=now)
    assert status.dlb_active is True
    assert commands == []
    assert any("Wacht" in action for action in status.actions)


def test_dlb_curtails_battery_charge_when_no_ev_is_present() -> None:
    from hems.runtime.safety import SafetyController

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.grid.fuse_a = 6.0
    config.grid.safety_margin_a = 1.0
    config.ev.enabled = False
    config.safety.dlb_overload_delay_s = 0.0
    config.safety.dlb_overload_max_s = 30.0
    config.assets = [
        AssetConfig(
            id="battery",
            name="Batterij",
            kind=AssetKind.BATTERY,
            adapter="deye",
            capabilities=[Capability.SET_POWER],
        )
    ]
    controller = SafetyController(config)
    now = datetime.now(UTC)
    meter = MeterReading(
        ts=now,
        current_l1_a=7.6,
        current_l2_a=0.8,
        current_l3_a=0.8,
        phases=3,
    )
    battery = AssetState(
        asset_id="battery",
        kind=AssetKind.BATTERY,
        power_w=2500.0,
        soc_pct=50.0,
    )
    status, commands = controller.evaluate(meter, None, None, [battery], now=now)
    assert status.dlb_active is True
    assert commands
    battery_commands = [command for command in commands if command.asset_id == "battery"]
    assert battery_commands
    assert battery_commands[0].source.value == "safety"
    assert battery_commands[0].value < 2500.0


def test_fast_ev_mode_does_not_force_restart_without_dlb() -> None:
    from hems.runtime.safety import SafetyController

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.ev.enabled = True
    config.ev.mode = "fast"
    config.ev.asset_id = "ev_charger"
    config.ev.min_current_a = 6.0
    config.ev.max_current_a = 16.0
    controller = SafetyController(config)
    now = datetime.now(UTC)
    meter = MeterReading(ts=now, current_l1_a=1.2, current_l2_a=1.0, current_l3_a=0.8, phases=3)
    ev = EvState(asset_id="ev_charger", connected=True, current_a=0.0, phases=3)
    status, commands = controller.evaluate(meter, ev, None, now=now)
    assert commands == []
    assert not any("hersteld" in action for action in status.actions)


def test_safety_never_restarts_a_stopped_ev_after_dlb() -> None:
    from hems.runtime.safety import SafetyController

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.ev.enabled = True
    config.ev.mode = "fast"
    config.ev.asset_id = "ev_charger"
    config.grid.fuse_a = 25.0
    controller = SafetyController(config)
    now = datetime.now(UTC)
    controller._dlb_active = True
    controller._dlb_recovered_since = now - timedelta(seconds=31)
    controller._ev_restart_after_dlb = True
    meter = MeterReading(
        ts=now,
        current_l1_a=1.0,
        current_l2_a=1.0,
        current_l3_a=1.0,
        phases=3,
    )
    ev = EvState(asset_id="ev_charger", connected=True, current_a=0.0, phases=3)
    _, commands = controller.evaluate(meter, ev, None, now=now)
    assert not any(command.action is CommandAction.SET_CURRENT for command in commands)


def test_stale_ct_does_not_hammer_ev_with_new_commands() -> None:
    from hems.runtime.safety import SafetyController

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.ev.enabled = True
    config.ev.mode = "fast"
    config.ev.asset_id = "ev_charger"
    config.grid.fuse_a = 18.0
    config.safety.ev_feedback_settle_s = 5.0
    controller = SafetyController(config)
    now = datetime.now(UTC)
    ev = EvState(asset_id="ev_charger", connected=True, current_a=15.6, phases=3)
    fresh = MeterReading(
        ts=now - timedelta(seconds=1),
        received_ts=now - timedelta(seconds=1),
        current_l1_a=10.0,
        current_l2_a=10.0,
        current_l3_a=10.0,
        phases=3,
        quality="good",
    )
    controller.evaluate(fresh, ev, None, now=now - timedelta(seconds=1))
    controller._ev_command_at = now - timedelta(seconds=1)
    meter = MeterReading(
        ts=now - timedelta(seconds=10),
        current_l1_a=20.6,
        current_l2_a=10.0,
        current_l3_a=8.0,
        phases=3,
        quality="stale",
    )
    status, commands = controller.evaluate(meter, ev, None, now=now)
    assert commands == []
    assert any("Wacht" in action for action in status.actions)


def test_safety_commands_always_bypass_write_throttle() -> None:
    from hems.runtime.engine import _safety_command_urgent

    now = datetime.now(UTC)
    for reason in (
        "DLB: hoofdzekering ontlasten",
        "DLB: noodafschakeling",
        "DLB: herstel EV",
    ):
        command = ControlCommand(
            asset_id="battery",
            action=CommandAction.SET_POWER,
            value=0.0,
            source=ControlSource.SAFETY,
            reason=reason,
            created_at=now,
        )
        assert _safety_command_urgent(command) is True
    planner = ControlCommand(
        asset_id="battery",
        action=CommandAction.SET_POWER,
        value=0.0,
        source=ControlSource.OPTIMIZER,
        reason="MPC cost_minimization",
        created_at=now,
    )
    assert _safety_command_urgent(planner) is False
    task = ControlCommand(
        asset_id="battery",
        action=CommandAction.SET_POWER,
        value=0.0,
        source=ControlSource.TASK,
        reason="Taak",
        created_at=now,
    )
    assert _safety_command_urgent(task) is False


def test_dlb_activation_has_dead_band() -> None:
    from hems.runtime.safety import SafetyController

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.grid.fuse_a = 25.0
    config.ev.enabled = False
    config.safety.dlb_overload_delay_s = 0.0
    controller = SafetyController(config)
    now = datetime.now(UTC)
    # DLB-grens = 25,5 A; met de dode band wordt pas boven 26,0 A ingegrepen.
    below = MeterReading(
        ts=now, current_l1_a=25.8, current_l2_a=1.0, current_l3_a=1.0, phases=3
    )
    status, commands = controller.evaluate(below, None, None, [], now=now)
    assert status.dlb_active is False
    assert commands == []
    above = MeterReading(
        ts=now + timedelta(seconds=1),
        current_l1_a=26.2,
        current_l2_a=1.0,
        current_l3_a=1.0,
        phases=3,
    )
    status, _ = controller.evaluate(above, None, None, [], now=now + timedelta(seconds=1))
    assert status.dlb_active is True


def test_emergency_counter_resets_after_clean_recovery() -> None:
    from hems.runtime.safety import SafetyController

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.grid.fuse_a = 25.0
    config.ev.enabled = False
    config.safety.emergency_release_s = 0.0
    config.safety.recovery_loads_stable_s = 0.0
    config.safety.recovery_ev_min_s = 0.0
    controller = SafetyController(config)
    now = datetime.now(UTC)
    high = MeterReading(
        ts=now, current_l1_a=30.0, current_l2_a=1.0, current_l3_a=1.0, phases=3
    )
    status, _ = controller.evaluate(high, None, None, [], now=now)
    assert status.emergency_active is True
    assert controller._emergency_count == 1
    low = MeterReading(
        ts=now + timedelta(seconds=1),
        current_l1_a=1.0,
        current_l2_a=1.0,
        current_l3_a=1.0,
        phases=3,
    )
    # Het gefaseerde herstel doorloopt per evaluate-aanroep één fase.
    status = None
    for step in range(6):
        status, _ = controller.evaluate(
            low, None, None, [], now=now + timedelta(seconds=2 + step)
        )
        if not status.emergency_active:
            break
    assert status is not None
    assert status.emergency_active is False
    assert controller._emergency_count == 0
    # Een volgende noodsituatie begint weer met de basiswachttijd.
    status, _ = controller.evaluate(high, None, None, [], now=now + timedelta(seconds=2))
    assert status.emergency_active is True
    assert controller._emergency_count == 1
    assert controller._recovery_wait_s <= 1e-6


@pytest.mark.asyncio
async def test_fast_mode_always_offers_max_current(tmp_path, monkeypatch) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'fast-start.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.ev.enabled = True
    config.ev.mode = "fast"
    config.assets = [
        AssetConfig(
            id="ev_charger",
            name="Laadpaal",
            kind=AssetKind.EV_CHARGER,
            adapter="raedian",
            capabilities=[Capability.SET_CURRENT],
        )
    ]
    runtime = HemsRuntime(settings, config, store)
    runtime.house = runtime.house.model_copy(
        update={"ev": EvState(asset_id="ev_charger", connected=True, charging=False, current_a=0.0)}
    )
    calls: list[float] = []

    async def fake_apply(command):
        calls.append(float(command.value or 0.0))
        return CommandResult(
            asset_id=command.asset_id,
            command_id=command.command_id or "test",
            ok=True,
            applied=True,
        )

    monkeypatch.setattr(runtime.adapters, "apply", fake_apply)
    await runtime._ev_control_step()
    await runtime._ev_control_step()
    assert calls == [6.0, 16.0]
    assert "maximaal" in runtime._ev_status_reason


def test_safety_ignores_stale_first_meter_after_restart() -> None:
    from hems.runtime.safety import SafetyController

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.ev.enabled = True
    config.ev.mode = "fast"
    config.ev.asset_id = "ev_charger"
    config.grid.fuse_a = 18.0
    config.grid.safety_margin_a = 0.0
    config.safety.dlb_overload_delay_s = 0.0
    controller = SafetyController(config)
    now = datetime.now(UTC)
    stale = MeterReading(
        ts=now - timedelta(seconds=10),
        current_l1_a=20.2,
        current_l2_a=10.0,
        current_l3_a=8.0,
        phases=3,
        quality="stale",
    )
    ev = EvState(asset_id="ev_charger", connected=True, charging=True, current_a=15.6, phases=3)
    status, commands = controller.evaluate(stale, ev, None, now=now)
    assert commands == []
    assert status.dlb_active is False
    assert "eerste verse" in status.last_action

    fresh = MeterReading(
        ts=now,
        received_ts=now,
        current_l1_a=20.2,
        current_l2_a=10.0,
        current_l3_a=8.0,
        phases=3,
        quality="good",
    )
    _, commands = controller.evaluate(fresh, ev, None, now=now + timedelta(seconds=1))
    assert any(command.action is CommandAction.SET_CURRENT for command in commands)


@pytest.mark.asyncio
async def test_graceful_fast_restart_keeps_ev_on_minimum(tmp_path, monkeypatch) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'restart.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.ev.enabled = True
    config.ev.mode = "fast"
    config.ev.min_current_a = 6.0
    runtime = HemsRuntime(settings, config, store)
    runtime.house = runtime.house.model_copy(
        update={
            "ev": EvState(
                asset_id="ev_charger",
                connected=True,
                charging=True,
                current_a=15.0,
                phases=3,
            )
        }
    )
    calls: list[dict[str, Any]] = []

    async def fake_safe_defaults(**kwargs: Any) -> list[CommandResult]:
        calls.append(kwargs)
        return []

    monkeypatch.setattr(runtime.adapters, "safe_defaults", fake_safe_defaults)
    await runtime._safe_defaults_for_restart()
    assert calls == [{"ev_current": 6.0}]


@pytest.mark.asyncio
async def test_ev_charging_forces_battery_to_plan_target(tmp_path, monkeypatch) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'ev-battery.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.ev.enabled = True
    config.ev.mode = "fast"
    config.battery.enabled = True
    config.battery.local_self_consumption = True
    config.assets = [
        AssetConfig(
            id="ev_charger",
            name="Laadpaal",
            kind=AssetKind.EV_CHARGER,
            adapter="raedian",
            capabilities=[Capability.SET_CURRENT],
        ),
        AssetConfig(
            id=config.battery.asset_id,
            name="Batterij",
            kind=AssetKind.BATTERY,
            adapter="deye",
            capabilities=[Capability.SET_POWER],
        ),
    ]
    runtime = HemsRuntime(settings, config, store)
    runtime.house = runtime.house.model_copy(
        update={
            "ev": EvState(asset_id="ev_charger", connected=True, charging=True, current_a=10.0, phases=3),
            "battery": BatteryState(soc_pct=50.0, power_w=0.0, online=True),
        }
    )
    now = datetime.now(UTC)
    plan = Plan(
        plan_id="ev-battery",
        horizon_start=now,
        horizon_end=now + timedelta(minutes=15),
        slots=[
            PlanSlot(
                start=now,
                end=now + timedelta(minutes=15),
                battery_charge_w=3000.0,
                ev_power_w=0.0,
                reason="idle",
            )
        ],
    )
    captured: list[ControlCommand] = []

    async def fake_apply(command: ControlCommand) -> CommandResult:
        captured.append(command)
        return CommandResult(
            asset_id=command.asset_id,
            command_id=command.command_id,
            ok=True,
            applied=True,
        )

    monkeypatch.setattr(runtime, "_command_supported", lambda command: True)
    monkeypatch.setattr(runtime.gate, "allow", lambda *args, **kwargs: True)
    monkeypatch.setattr(runtime, "_apply_control", fake_apply)
    await runtime._apply_slot(plan, plan.slots[0], force=True)
    battery_commands = [command for command in captured if command.asset_id == config.battery.asset_id]
    assert battery_commands
    assert battery_commands[0].value == 3000.0
    assert battery_commands[0].mode == "setpoint"
    assert "EV actief" in battery_commands[0].reason


@pytest.mark.asyncio
async def test_pv_mode_sends_pv_surplus_to_ev_instead_of_battery(tmp_path, monkeypatch) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'ev-pv-battery.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.ev.enabled = True
    config.ev.mode = "pv"
    config.battery.enabled = True
    config.assets = [
        AssetConfig(id="ev_charger", name="Laadpaal", kind=AssetKind.EV_CHARGER, adapter="raedian", capabilities=[Capability.SET_CURRENT]),
        AssetConfig(id=config.battery.asset_id, name="Batterij", kind=AssetKind.BATTERY, adapter="deye", capabilities=[Capability.SET_POWER]),
    ]
    runtime = HemsRuntime(settings, config, store)
    runtime.house = runtime.house.model_copy(
        update={
            "ev": EvState(asset_id="ev_charger", connected=True, charging=True, current_a=6.0, phases=3),
            "battery": BatteryState(soc_pct=50.0, power_w=0.0, online=True),
        }
    )
    now = datetime.now(UTC)
    plan = Plan(
        plan_id="ev-pv-battery",
        horizon_start=now,
        horizon_end=now + timedelta(minutes=15),
        slots=[
            PlanSlot(
                start=now,
                end=now + timedelta(minutes=15),
                battery_charge_w=3000.0,
                ev_power_w=0.0,
                reason="idle",
            )
        ],
    )
    captured: list[ControlCommand] = []

    async def fake_apply(command: ControlCommand) -> CommandResult:
        captured.append(command)
        return CommandResult(asset_id=command.asset_id, command_id=command.command_id, ok=True, applied=True)

    monkeypatch.setattr(runtime, "_command_supported", lambda command: True)
    monkeypatch.setattr(runtime.gate, "allow", lambda *args, **kwargs: True)
    monkeypatch.setattr(runtime, "_apply_control", fake_apply)
    await runtime._apply_slot(plan, plan.slots[0], force=True)
    battery_commands = [command for command in captured if command.asset_id == config.battery.asset_id]
    assert battery_commands
    assert battery_commands[0].value == 0.0
    assert battery_commands[0].mode == "hold"
    assert "PV" in battery_commands[0].reason


@pytest.mark.asyncio
async def test_ev_session_start_and_stop_reapply_plan(tmp_path, monkeypatch) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'ev-transition.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.ev.enabled = True
    config.ev.mode = "fast"
    runtime = HemsRuntime(settings, config, store)
    now = datetime.now(UTC)
    plan = Plan(
        plan_id="transition",
        horizon_start=now,
        horizon_end=now + timedelta(minutes=15),
        slots=[PlanSlot(start=now, end=now + timedelta(minutes=15), battery_charge_w=0.0)],
    )
    runtime.plan = plan
    calls: list[bool] = []

    async def fake_apply_slot(plan_value: Plan, slot: PlanSlot, *, force: bool = False) -> None:
        calls.append(force)

    async def fake_apply(command):
        return CommandResult(
            asset_id=command.asset_id,
            command_id=command.command_id or "test",
            ok=True,
            applied=True,
        )

    monkeypatch.setattr(runtime, "_apply_slot", fake_apply_slot)
    monkeypatch.setattr(runtime.adapters, "apply", fake_apply)
    runtime.house = runtime.house.model_copy(
        update={"ev": EvState(asset_id="ev_charger", connected=True, charging=True, current_a=10.0)}
    )
    await runtime._ev_control_step()
    assert calls == [True]
    assert runtime._ev_battery_guard_active is True

    runtime.house = runtime.house.model_copy(
        update={"ev": EvState(asset_id="ev_charger", connected=True, charging=False, current_a=0.0)}
    )
    await runtime._ev_control_step()
    assert calls == [True, True]
    assert runtime._ev_battery_guard_active is False


def _self_consumption_runtime(tmp_path, monkeypatch, *, max_charge_price=0.10):
    settings = Settings(
        data_dir=tmp_path,
        database_url=f"sqlite:///{tmp_path / 'self-consumption.db'}",
    )
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.optimizer.strategy = StrategyName.SELF_CONSUMPTION
    config.battery.enabled = True
    config.battery.local_self_consumption = True
    config.battery.max_charge_price_eur_kwh = max_charge_price
    config.assets = [
        AssetConfig(
            id=config.battery.asset_id,
            name="Accu",
            kind=AssetKind.BATTERY,
            adapter="test",
            capabilities=[Capability.SET_POWER],
        )
    ]
    runtime = HemsRuntime(settings, config, store)
    runtime.house = runtime.house.model_copy(
        update={"battery": BatteryState(online=True, soc_pct=60.0, power_w=0.0)}
    )
    commands = []

    async def fake_apply(command):
        commands.append(command)
        return CommandResult(asset_id=command.asset_id, command_id="test", ok=True, message="ok")

    monkeypatch.setattr(runtime, "_apply_control", fake_apply)
    return runtime, commands, config


@pytest.mark.asyncio
async def test_self_consumption_executes_local_ct_mode(tmp_path, monkeypatch) -> None:
    runtime, commands, config = _self_consumption_runtime(tmp_path, monkeypatch)
    now = datetime.now(UTC)
    slot = PlanSlot(
        start=now,
        end=now + timedelta(minutes=15),
        battery_discharge_w=1000.0,
        price_import_eur_kwh=0.30,
        battery_mode="self_consumption",
        battery_reason="lokaal eigen verbruik",
    )
    plan = Plan(
        plan_id="self-consumption-ct",
        strategy=StrategyName.SELF_CONSUMPTION,
        horizon_start=now,
        horizon_end=slot.end,
        slots=[slot],
    )
    await runtime._apply_slot(plan, slot, force=True)
    battery = next(command for command in commands if command.asset_id == config.battery.asset_id)
    assert battery.mode == "self_consumption"
    assert battery.value == pytest.approx(0.0)
    assert "lokaal eigen verbruik" in battery.reason


@pytest.mark.asyncio
async def test_self_consumption_executes_a_planned_charge_as_setpoint(tmp_path, monkeypatch) -> None:
    runtime, commands, config = _self_consumption_runtime(tmp_path, monkeypatch)
    now = datetime.now(UTC)
    slot = PlanSlot(
        start=now,
        end=now + timedelta(minutes=15),
        battery_charge_w=2000.0,
        price_import_eur_kwh=0.05,
        reason="grid_charge",
        battery_mode="setpoint",
        battery_reason="laadplan",
    )
    plan = Plan(
        plan_id="self-consumption-charge",
        strategy=StrategyName.SELF_CONSUMPTION,
        horizon_start=now,
        horizon_end=slot.end,
        slots=[slot],
    )
    await runtime._apply_slot(plan, slot, force=True)
    battery = next(command for command in commands if command.asset_id == config.battery.asset_id)
    assert battery.mode == "setpoint"
    assert battery.value == pytest.approx(2000.0)


@pytest.mark.asyncio
async def test_self_consumption_executes_a_planned_hold(tmp_path, monkeypatch) -> None:
    runtime, commands, config = _self_consumption_runtime(tmp_path, monkeypatch)
    now = datetime.now(UTC)
    slot = PlanSlot(
        start=now,
        end=now + timedelta(minutes=15),
        battery_discharge_w=1000.0,
        price_import_eur_kwh=0.10,
        battery_mode="hold",
        battery_reason="prijs 10.0 ct < 23.1 ct",
    )
    plan = Plan(
        plan_id="self-consumption-hold",
        strategy=StrategyName.SELF_CONSUMPTION,
        horizon_start=now,
        horizon_end=slot.end,
        slots=[slot],
    )
    await runtime._apply_slot(plan, slot, force=True)
    battery = next(command for command in commands if command.asset_id == config.battery.asset_id)
    assert battery.mode == "hold"
    assert battery.value == pytest.approx(0.0)


@pytest.mark.asyncio
async def test_self_consumption_delegates_reserve_to_the_inverter(tmp_path, monkeypatch) -> None:
    runtime, commands, config = _self_consumption_runtime(tmp_path, monkeypatch)
    runtime.house = runtime.house.model_copy(
        update={"battery": BatteryState(online=True, soc_pct=9.0, power_w=0.0)}
    )
    now = datetime.now(UTC)
    slot = PlanSlot(
        start=now,
        end=now + timedelta(minutes=15),
        battery_discharge_w=1000.0,
        price_import_eur_kwh=0.30,
        battery_mode="self_consumption",
        battery_reason="lokaal eigen verbruik",
    )
    plan = Plan(
        plan_id="self-consumption-reserve",
        strategy=StrategyName.SELF_CONSUMPTION,
        horizon_start=now,
        horizon_end=slot.end,
        slots=[slot],
    )
    await runtime._apply_slot(plan, slot, force=True)
    battery = next(command for command in commands if command.asset_id == config.battery.asset_id)
    # De reserve wordt niet meer door de HEMS afgedwongen; de omvormer regelt.
    assert battery.mode == "self_consumption"
    assert battery.value == pytest.approx(0.0)


@pytest.mark.asyncio
async def test_self_consumption_yields_to_a_battery_hold_task(tmp_path, monkeypatch) -> None:
    from hems.core.tasks.evaluator import TaskOverrides

    runtime, commands, config = _self_consumption_runtime(tmp_path, monkeypatch)
    runtime.tasks.step.overrides = TaskOverrides(battery_mode="hold")
    now = datetime.now(UTC)
    slot = PlanSlot(
        start=now,
        end=now + timedelta(minutes=15),
        price_import_eur_kwh=0.30,
        battery_mode="self_consumption",
        battery_reason="lokaal eigen verbruik",
    )
    plan = Plan(
        plan_id="self-consumption-task",
        strategy=StrategyName.SELF_CONSUMPTION,
        horizon_start=now,
        horizon_end=slot.end,
        slots=[slot],
    )
    await runtime._apply_slot(plan, slot, force=True)
    battery = next(command for command in commands if command.asset_id == config.battery.asset_id)
    assert battery.mode == "hold"
    assert battery.value == pytest.approx(0.0)


def test_deye_self_consumption_reminder(tmp_path) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'deye-reminder.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.battery.enabled = True
    config.adapters = [AdapterConfig(id="deye", type="deye", enabled=True, options={})]
    config.assets = [
        AssetConfig(id=config.battery.asset_id, name="Accu", kind=AssetKind.BATTERY, adapter="deye")
    ]
    runtime = HemsRuntime(settings, config, store)
    assert runtime._deye_self_consumption_reminder() is not None
    config.battery.deye_self_consumption_ack = True
    runtime.config = config
    assert runtime._deye_self_consumption_reminder() is None


def test_lfp_calibration_manual_scheduling(tmp_path) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'calib.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.battery.enabled = True
    config.battery.max_soc_pct = 90.0
    config.battery.calibration_enabled = True
    config.battery.calibration_day = 0  # maandag
    runtime = HemsRuntime(settings, config, store)
    monday = datetime(2026, 6, 15, 10, 0, tzinfo=UTC)
    assert runtime._calibration_active(monday) is True
    assert runtime._effective_max_soc_pct(monday) == 100.0
    tuesday = monday + timedelta(days=1)
    assert runtime._calibration_active(tuesday) is False
    assert runtime._effective_max_soc_pct(tuesday) == 90.0


def test_lfp_calibration_completes_after_hold(tmp_path) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'calib-hold.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.battery.enabled = True
    config.battery.calibration_enabled = True
    config.battery.calibration_day = 0
    config.battery.calibration_hold_h = 2.0
    runtime = HemsRuntime(settings, config, store)
    runtime.house = runtime.house.model_copy(
        update={"battery": BatteryState(online=True, soc_pct=100.0, power_w=0.0)}
    )
    monday = datetime(2026, 6, 15, 10, 0, tzinfo=UTC)
    runtime._check_calibration_complete(monday)
    assert runtime._calibration_hold_since is not None
    runtime._check_calibration_complete(monday + timedelta(hours=3))
    assert runtime.store.get_setting("calibration_last") is not None
    assert runtime._calibration_active(monday + timedelta(hours=3)) is False


def test_lfp_calibration_target_enforces_post_hold_max_soc(tmp_path) -> None:
    from hems.core.optimizer import optimize

    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'calib-target.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.battery.enabled = True
    config.battery.capacity_kwh = 32.0
    config.battery.max_soc_pct = 90.0
    config.battery.max_charge_w = 10000.0
    config.battery.max_discharge_w = 10000.0
    config.battery.efficiency = 0.9
    config.battery.calibration_enabled = True
    config.battery.calibration_day = 0
    config.battery.calibration_hold_h = 2.0
    runtime = HemsRuntime(settings, config, store)
    monday = datetime(2026, 6, 15, 0, 0, tzinfo=UTC)
    slots = [
        TimeSlot(
            start=monday + timedelta(minutes=15 * index),
            end=monday + timedelta(minutes=15 * (index + 1)),
        )
        for index in range(96)
    ]
    prices = [
        PriceSlot(
            start=slot.start,
            end=slot.end,
            import_eur_kwh=0.10 if slot.start.hour < 7 else 0.35,
            export_eur_kwh=0.06,
        )
        for slot in slots
    ]
    data = OptimizationInput(
        now=monday,
        slots=slots,
        prices=prices,
        pv_w=[0.0] * 96,
        baseload_w=[500.0] * 96,
        battery=BatteryState(
            soc_pct=10.0,
            capacity_kwh=32.0,
            max_charge_w=10000.0,
            max_discharge_w=10000.0,
            efficiency=0.9,
        ),
        params=OptimizationParams(
            strategy=runtime.config.optimizer.strategy,
            battery_allow_grid_charge=True,
            battery_grid_charge_tax_ack=True,
        ),
    )

    assert runtime._apply_calibration_target(data, monday) is True

    assert data.params.battery_max_soc_pct == 100.0
    assert data.params.battery_target_kwh == pytest.approx(32.0)
    assert data.params.battery_target_index == 21
    assert data.params.battery_post_target_max_soc_pct == 90.0
    assert data.params.battery_post_target_grace_slots == 2
    info = runtime._battery_target_info
    assert info is not None
    assert info["target_soc_pct"] == 100.0
    assert info["end"] == "2026-06-15T05:15:00+00:00"

    # Het dynamische doel mag het kalibratiedoel en de statusinfo niet wissen.
    runtime._apply_dynamic_target(data)
    assert runtime._battery_target_info is not None
    assert runtime._battery_target_info["target_soc_pct"] == 100.0

    plan = optimize(data)
    assert plan.feasible
    assert plan.solver == "cvxpy-HIGHS"
    assert plan.slots[20].soc_pct >= 99.5
    assert plan.slots[22].soc_pct <= 90.0 + 0.2
    assert all(
        slot.soc_pct is None or slot.soc_pct <= 90.0 + 0.2
        for slot in plan.slots[22:]
    )


def test_lfp_calibration_completes_after_planned_discharge(tmp_path) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'calib-discharge.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.battery.enabled = True
    config.battery.max_soc_pct = 90.0
    config.battery.calibration_enabled = True
    config.battery.calibration_day = 0
    config.battery.calibration_hold_h = 2.0
    runtime = HemsRuntime(settings, config, store)
    monday = datetime(2026, 6, 15, 10, 0, tzinfo=UTC)
    runtime.house = runtime.house.model_copy(
        update={"battery": BatteryState(online=True, soc_pct=100.0, power_w=0.0)}
    )
    runtime._check_calibration_complete(monday)
    assert runtime._calibration_hold_since is not None

    # De geplande ontlading na de hold laat de SoC zakken; de hold was al
    # voltooid, dus de kalibratie moet alsnog worden afgerond.
    runtime.house = runtime.house.model_copy(
        update={"battery": BatteryState(online=True, soc_pct=91.0, power_w=-10000.0)}
    )
    runtime._check_calibration_complete(monday + timedelta(hours=2))
    assert runtime.store.get_setting("calibration_last") is not None
    assert runtime._calibration_active(monday + timedelta(hours=2)) is False


def test_lfp_calibration_deep_soc_dip_resets_hold(tmp_path) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'calib-dip.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.battery.enabled = True
    config.battery.max_soc_pct = 90.0
    config.battery.calibration_enabled = True
    config.battery.calibration_day = 0
    config.battery.calibration_hold_h = 2.0
    runtime = HemsRuntime(settings, config, store)
    monday = datetime(2026, 6, 15, 10, 0, tzinfo=UTC)
    runtime.house = runtime.house.model_copy(
        update={"battery": BatteryState(online=True, soc_pct=100.0, power_w=0.0)}
    )
    runtime._check_calibration_complete(monday)
    assert runtime._calibration_hold_since is not None

    runtime.house = runtime.house.model_copy(
        update={"battery": BatteryState(online=True, soc_pct=80.0, power_w=-10000.0)}
    )
    runtime._check_calibration_complete(monday + timedelta(minutes=30))
    assert runtime._calibration_hold_since is None
    assert runtime.store.get_setting("calibration_last") is None


def test_battery_temperature_blocks_charge_and_warns(tmp_path) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'temp.db'}")
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.battery.enabled = True
    runtime = HemsRuntime(settings, config, store)
    runtime.house = runtime.house.model_copy(
        update={"battery": BatteryState(online=True, soc_pct=50.0, power_w=0.0, temperature_c=-1.0)}
    )
    assert runtime._temp_blocks_charge() is True
    assert any("geblokkeerd" in warning for warning in runtime._battery_temperature_warnings())
    runtime.house = runtime.house.model_copy(
        update={"battery": BatteryState(online=True, soc_pct=50.0, power_w=0.0, temperature_c=51.0)}
    )
    assert runtime._temp_blocks_charge() is True
    runtime.house = runtime.house.model_copy(
        update={"battery": BatteryState(online=True, soc_pct=50.0, power_w=0.0, temperature_c=46.0)}
    )
    assert runtime._temp_blocks_charge() is False
    assert any("warm" in warning for warning in runtime._battery_temperature_warnings())


def _planner_off_runtime(tmp_path, monkeypatch, *, adapter_type: str = "deye"):
    settings = Settings(
        data_dir=tmp_path,
        database_url=f"sqlite:///{tmp_path / 'planner-off.db'}",
    )
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.optimizer.strategy = StrategyName.OFF
    config.setup_completed = True
    config.battery.enabled = True
    config.adapters = [AdapterConfig(id="accu-adapter", type=adapter_type, enabled=True)]
    config.assets = [
        AssetConfig(
            id=config.battery.asset_id,
            name="Accu",
            kind=AssetKind.BATTERY,
            adapter="accu-adapter",
            capabilities=[Capability.SET_POWER],
        )
    ]
    runtime = HemsRuntime(settings, config, store)
    runtime.house = runtime.house.model_copy(
        update={"battery": BatteryState(online=True, soc_pct=55.0, power_w=0.0)}
    )
    commands: list[ControlCommand] = []

    async def fake_apply(command):
        commands.append(command)
        return CommandResult(asset_id=command.asset_id, command_id="test", ok=True, message="ok")

    monkeypatch.setattr(runtime, "_apply_control", fake_apply)
    # De adapters zijn in deze test niet gestart en melden daarom geen
    # capabilities; de eindopdrachten moeten wel door de supportcheck komen.
    monkeypatch.setattr(
        runtime,
        "_asset_capabilities",
        lambda asset_id: {Capability.SET_POWER, Capability.CURTAIL, Capability.SG_READY},
    )
    return runtime, commands, config


@pytest.mark.asyncio
async def test_planner_off_hands_the_battery_to_the_inverter(tmp_path, monkeypatch) -> None:
    runtime, commands, config = _planner_off_runtime(tmp_path, monkeypatch)

    await runtime._enter_planner_off()

    battery = next(command for command in commands if command.asset_id == config.battery.asset_id)
    assert battery.action is CommandAction.SET_POWER
    assert battery.mode == "self_consumption"
    assert battery.value == pytest.approx(0.0)
    assert "omvormer" in battery.reason


@pytest.mark.asyncio
async def test_planner_off_falls_back_to_hold_without_local_ct(tmp_path, monkeypatch) -> None:
    # Marstek kent geen self_consumption-modus in het devicecontract.
    runtime, commands, config = _planner_off_runtime(tmp_path, monkeypatch, adapter_type="marstek")

    await runtime._enter_planner_off()

    battery = next(command for command in commands if command.asset_id == config.battery.asset_id)
    assert battery.mode == "hold"
    assert battery.value == pytest.approx(0.0)


@pytest.mark.asyncio
async def test_planner_off_falls_back_to_hold_when_the_release_fails(
    tmp_path, monkeypatch
) -> None:
    runtime, commands, config = _planner_off_runtime(tmp_path, monkeypatch)

    async def failing_apply(command):
        if command.mode == "self_consumption":
            return CommandResult(
                asset_id=command.asset_id,
                command_id="test",
                ok=False,
                message="Remote Mode niet bereikbaar",
            )
        commands.append(command)
        return CommandResult(asset_id=command.asset_id, command_id="test", ok=True, message="ok")

    monkeypatch.setattr(runtime, "_apply_control", failing_apply)

    await runtime._enter_planner_off()

    holds = [
        command
        for command in commands
        if command.asset_id == config.battery.asset_id and command.mode == "hold"
    ]
    assert holds
    assert holds[0].value == pytest.approx(0.0)
    assert any("0 W" in warning for warning in runtime.warnings)


@pytest.mark.asyncio
async def test_planner_off_clears_the_plan_and_hides_it(tmp_path, monkeypatch) -> None:
    runtime, _, _ = _planner_off_runtime(tmp_path, monkeypatch)
    now = datetime.now(UTC)
    runtime.plan = Plan(
        plan_id="oud",
        strategy=StrategyName.COST_MINIMIZATION,
        horizon_start=now,
        horizon_end=now + timedelta(minutes=15),
        slots=[
            PlanSlot(
                start=now,
                end=now + timedelta(minutes=15),
                battery_charge_w=2000.0,
            )
        ],
    )

    await runtime._enter_planner_off()

    assert runtime.plan is None
    assert runtime.latest_plan() is None
    assert runtime.optimizer_status.solver == "off"
    assert runtime.optimizer_status.strategy is StrategyName.OFF
    assert runtime.status().strategy is StrategyName.OFF


@pytest.mark.asyncio
async def test_run_optimizer_keeps_the_deadman_alive_when_off(tmp_path, monkeypatch) -> None:
    runtime, _, _ = _planner_off_runtime(tmp_path, monkeypatch)
    stale = datetime.now(UTC) - timedelta(seconds=runtime.deadman.timeout_s + 60)
    runtime.deadman.touch(stale)

    plan = await runtime.run_optimizer()

    assert plan is None
    triggered, status = runtime.deadman.check()
    assert triggered is False
    assert status.ok is True


@pytest.mark.asyncio
async def test_switching_to_off_through_the_config_applies_the_transition(
    tmp_path, monkeypatch
) -> None:
    runtime, commands, config = _planner_off_runtime(tmp_path, monkeypatch)
    active = config.model_copy(deep=True)
    active.optimizer.strategy = StrategyName.COST_MINIMIZATION
    runtime.config = active
    switching = active.model_copy(deep=True)
    switching.optimizer.strategy = StrategyName.OFF

    await runtime.apply_config(switching)

    battery = next(command for command in commands if command.asset_id == config.battery.asset_id)
    assert battery.mode == "self_consumption"
    assert runtime.plan is None
