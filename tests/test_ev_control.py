"""Tests voor de EV-policy, actuator en controller.

De policy is puur: elke mode wordt met een vaste tijd en een nep-snapshot
getest. De actuator/controller krijgen een nep-hardware-interface zodat er
geen echte laadpaal nodig is.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from hems.config import DEFAULT_CONFIG
from hems.core.domain import (
    CommandResult,
    EvState,
    HouseState,
    MeterReading,
    PlanSlot,
    SafetyStatus,
)
from hems.core.timeutil import UTC
from hems.runtime.ev import (
    ChargerState,
    EvActuator,
    EvController,
    EvMode,
    EvPolicy,
    EvReason,
    EvSnapshot,
    normalize_charge_state,
)
from hems.runtime.ev.actuator import PHASE_MEASURE_GUARD_S


def _config(mode: str = "smart", **overrides):
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.ev.enabled = True
    config.ev.mode = mode
    config.ev.min_current_a = 6.0
    config.ev.max_current_a = 16.0
    config.ev.phases = 3
    config.ev.enable_delay_s = 60.0
    config.ev.disable_delay_s = 180.0
    config.ev.switch_phases = True
    config.grid.fuse_a = 25.0
    config.grid.phases = 3
    config.grid.safety_margin_a = 0.0
    for key, value in overrides.items():
        if key.startswith("ev_"):
            setattr(config.ev, key[3:], value)
        elif key.startswith("grid_"):
            setattr(config.grid, key[5:], value)
    return config


def _snapshot(**overrides) -> EvSnapshot:
    values = {
        "state": ChargerState.READY,
        "connected": True,
        "charging": False,
        "current_a": 0.0,
        "power_w": 0.0,
        "phases": 3,
        "phases_measured": True,
        "soc_pct": 40.0,
        "target_soc_pct": 80.0,
    }
    values.update(overrides)
    return EvSnapshot(**values)


def _house(*, pv: float = 0.0, baseload: float = 500.0, ev: EvState | None = None) -> HouseState:
    return HouseState(
        now=datetime.now(UTC),
        meter=MeterReading(
            power_import_w=max(0.0, baseload - pv),
            power_export_w=max(0.0, pv - baseload),
        ),
        pv_power_w=pv,
        baseload_w=baseload,
        ev=ev,
    )


def _slot(current_a: float) -> PlanSlot:
    now = datetime.now(UTC)
    return PlanSlot(
        start=now,
        end=now + timedelta(minutes=15),
        ev_current_a=current_a,
        ev_power_w=current_a * 230 * 3,
    )


def _decide(policy: EvPolicy, config, snapshot, house, *, plan_slot=None, now=None, phases=3):
    return policy.decide(
        config=config,
        snapshot=snapshot,
        house=house,
        plan_slot=plan_slot,
        safety=SafetyStatus(),
        current_phases=phases,
        now=now or datetime.now(UTC),
    )


# ---------------------------------------------------------------------------
# Laderstatus
# ---------------------------------------------------------------------------


def test_normalize_charge_state_for_raedian_codes() -> None:
    base = EvState(asset_id="ev", connected=True, charging=False)
    assert normalize_charge_state(base) is ChargerState.READY
    pending = base.model_copy(update={"extra": {"status_code": 1, "status_label": "plugged_in_pending_auth"}})
    assert normalize_charge_state(pending) is ChargerState.AUTH_REQUIRED
    charging = base.model_copy(update={"charging": True, "extra": {"status_code": 4}})
    assert normalize_charge_state(charging) is ChargerState.CHARGING
    generic = base.model_copy(update={"extra": {"charge_state": "charging"}})
    assert normalize_charge_state(generic) is ChargerState.CHARGING
    unplugged = base.model_copy(update={"connected": False})
    assert normalize_charge_state(unplugged) is ChargerState.DISCONNECTED


def test_snapshot_uses_measured_phases_only() -> None:
    measured = EvState(
        asset_id="ev",
        connected=True,
        phases=1,
        extra={"phases_measured": True},
    )
    assert EvSnapshot.from_ev(measured).phases == 1

    fallback = EvState(asset_id="ev", connected=True, phases=3, extra={})
    snapshot = EvSnapshot.from_ev(fallback)
    assert snapshot.phases is None
    assert snapshot.phases_measured is False


# ---------------------------------------------------------------------------
# Policy per modus
# ---------------------------------------------------------------------------


def test_off_stops_charging() -> None:
    decision = _decide(EvPolicy(), _config("off"), _snapshot(), _house())
    assert decision.current_a == 0.0
    assert decision.reason is EvReason.OFF


def test_disconnected_sends_no_command() -> None:
    decision = _decide(
        EvPolicy(),
        _config("smart"),
        _snapshot(state=ChargerState.DISCONNECTED, connected=False),
        _house(),
    )
    assert decision.current_a is None
    assert decision.reason is EvReason.DISCONNECTED


def test_auth_required_does_not_block_charging_modes() -> None:
    snapshot = _snapshot(state=ChargerState.AUTH_REQUIRED)

    # PV zonder overschot blijft wachten, maar blokkeert niet.
    pv_wait = _decide(EvPolicy(), _config("pv"), snapshot, _house(pv=0.0))
    assert pv_wait.current_a == 0.0
    assert pv_wait.reason is EvReason.PV_WAIT

    # PV+min biedt altijd minimumstroom aan; de lader kan daarmee starten.
    min_pv = _decide(EvPolicy(), _config("min_pv"), snapshot, _house(pv=0.0))
    assert min_pv.current_a == 6.0
    assert min_pv.reason is EvReason.PV_MIN

    # Slim biedt stroom aan zodra het plan een laadblok heeft.
    smart = _decide(
        EvPolicy(), _config("smart"), snapshot, _house(), plan_slot=_slot(16.0)
    )
    assert smart.current_a == 16.0
    assert smart.reason is EvReason.SMART_CHARGE

    fast_decision = _decide(EvPolicy(), _config("fast"), snapshot, _house())
    assert fast_decision.current_a == 16.0
    assert fast_decision.reason is EvReason.FAST_WAIT


def test_dlb_blocks_all_modes() -> None:
    config = _config("fast")
    policy = EvPolicy()
    decision = policy.decide(
        config=config,
        snapshot=_snapshot(),
        house=_house(),
        plan_slot=None,
        safety=SafetyStatus(dlb_active=True),
        current_phases=3,
        now=datetime.now(UTC),
    )
    assert decision.current_a is None
    assert decision.reason is EvReason.DLB


def test_fast_offers_max_current_and_ignores_target_soc() -> None:
    decision = _decide(
        EvPolicy(),
        _config("fast"),
        _snapshot(soc_pct=95.0),
        _house(),
    )
    assert decision.current_a == 16.0
    assert decision.reason is EvReason.FAST


def test_target_soc_stops_other_modes() -> None:
    for mode in ("pv", "min_pv", "smart"):
        decision = _decide(
            EvPolicy(),
            _config(mode),
            _snapshot(soc_pct=80.0),
            _house(pv=6000.0),
            plan_slot=_slot(10.0),
        )
        assert decision.current_a == 0.0, mode
        assert decision.reason is EvReason.TARGET_REACHED, mode


def test_smart_follows_plan_slot_only() -> None:
    policy = EvPolicy()
    config = _config("smart")
    idle = _decide(policy, config, _snapshot(), _house(), plan_slot=_slot(0.0))
    assert idle.current_a == 0.0
    assert idle.reason is EvReason.SMART_IDLE

    charging = _decide(policy, config, _snapshot(), _house(), plan_slot=_slot(11.0))
    assert charging.current_a == 11.0
    assert charging.reason is EvReason.SMART_CHARGE

    # Onder de minimumstroom wordt naar de minimumstroom getild.
    minimum = _decide(policy, config, _snapshot(), _house(), plan_slot=_slot(3.0))
    assert minimum.current_a == 6.0


def test_smart_without_plan_or_slot_is_idle() -> None:
    decision = _decide(EvPolicy(), _config("smart"), _snapshot(), _house(), plan_slot=None)
    assert decision.current_a == 0.0
    assert decision.reason is EvReason.SMART_IDLE


def test_pv_starts_after_enable_delay() -> None:
    policy = EvPolicy()
    config = _config("pv")
    house = _house(pv=6000.0, baseload=0.0)
    start = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)

    first = _decide(policy, config, _snapshot(), house, now=start)
    assert first.current_a == 0.0
    assert first.reason is EvReason.PV_WAIT

    second = _decide(policy, config, _snapshot(), house, now=start + timedelta(seconds=61))
    assert second.current_a == pytest.approx(6000.0 / (230.0 * 3), abs=0.1)
    assert second.reason is EvReason.PV_CHARGE


def test_pv_stops_only_after_disable_delay() -> None:
    policy = EvPolicy()
    config = _config("pv")
    sunny = _house(pv=6000.0, baseload=0.0)
    dark = _house(pv=0.0, baseload=500.0)
    start = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)

    _decide(policy, config, _snapshot(), sunny, now=start)
    running = _decide(policy, config, _snapshot(), sunny, now=start + timedelta(seconds=61))
    assert running.reason is EvReason.PV_CHARGE

    first_dark = _decide(policy, config, _snapshot(), dark, now=start + timedelta(seconds=120))
    assert first_dark.current_a == 6.0  # blijft op minimum tijdens de delay
    stopped = _decide(policy, config, _snapshot(), dark, now=start + timedelta(seconds=320))
    assert stopped.current_a == 0.0
    assert stopped.reason is EvReason.PV_STOP


def test_min_pv_always_charges_at_least_minimum() -> None:
    decision = _decide(EvPolicy(), _config("min_pv"), _snapshot(), _house(pv=0.0, baseload=0.0))
    assert decision.current_a == 6.0
    assert decision.reason is EvReason.PV_MIN

    surplus = _decide(EvPolicy(), _config("min_pv"), _snapshot(), _house(pv=9200.0, baseload=0.0))
    assert surplus.current_a == 16.0


def test_fuse_headroom_limits_current() -> None:
    config = _config("fast")
    house = _house(baseload=16000.0)
    decision = _decide(EvPolicy(), config, _snapshot(), house)
    assert decision.current_a == 0.0
    assert decision.reason is EvReason.FUSE


def test_phase_switch_only_in_pv_modes() -> None:
    # 1-fase met veel overschot -> 3 fase in PV.
    house = _house(pv=8000.0, baseload=0.0)
    pv_decision = _decide(EvPolicy(), _config("pv"), _snapshot(phases=1), house, phases=1)
    assert pv_decision.phase == 3

    # 3-fase met weinig overschot -> 1 fase.
    low = _house(pv=1000.0, baseload=0.0)
    down = _decide(EvPolicy(), _config("pv"), _snapshot(phases=3), low, phases=3)
    assert down.phase == 1

    # Slim en Snel gebruiken de geconfigureerde fase en herstellen die.
    assert _decide(EvPolicy(), _config("smart"), _snapshot(phases=1), house, plan_slot=_slot(10.0), phases=1).phase == 3
    assert _decide(EvPolicy(), _config("fast"), _snapshot(phases=1), house, phases=1).phase == 3
    assert _decide(EvPolicy(), _config("smart"), _snapshot(phases=3), house, plan_slot=_slot(10.0), phases=3).phase is None
    assert _decide(EvPolicy(), _config("fast"), _snapshot(phases=3), house, phases=3).phase is None


def test_phase_switching_is_off_by_default() -> None:
    from hems.config import DEFAULT_CONFIG as defaults

    assert defaults.ev.switch_phases is False
    config = _config("smart", ev_switch_phases=False)
    house = _house(pv=8000.0, baseload=0.0)
    decision = _decide(
        EvPolicy(), config, _snapshot(phases=1), house, plan_slot=_slot(10.0), phases=1
    )
    assert decision.phase is None
    fast = _decide(EvPolicy(), _config("fast", ev_switch_phases=False), _snapshot(phases=1), house, phases=1)
    assert fast.phase is None


def test_phase_switch_can_be_disabled() -> None:
    config = _config("pv", ev_switch_phases=False)
    decision = _decide(
        EvPolicy(), config, _snapshot(phases=1), _house(pv=8000.0, baseload=0.0), phases=1
    )
    assert decision.phase is None


# ---------------------------------------------------------------------------
# Actuator
# ---------------------------------------------------------------------------


class FakeHardware:
    def __init__(self, *, ok: bool = True) -> None:
        self.currents: list[float] = []
        self.phases: list[int] = []
        self.ok = ok

    async def set_current(self, current_a: float, reason: str) -> CommandResult:
        self.currents.append(current_a)
        return CommandResult(asset_id="ev", command_id="c", ok=self.ok, applied=self.ok)

    async def set_phases(self, phases: int, reason: str) -> CommandResult:
        self.phases.append(phases)
        return CommandResult(asset_id="ev", command_id="p", ok=self.ok, applied=self.ok)


def _decision(current_a, phase=None, reason=EvReason.FAST):
    from hems.runtime.ev.types import EvDecision

    return EvDecision(current_a=current_a, phase=phase, reason=reason, state=ChargerState.READY)


@pytest.mark.asyncio
async def test_actuator_starts_at_minimum_then_ramps() -> None:
    hardware = FakeHardware()
    actuator = EvActuator()
    snapshot = _snapshot()
    now = 1000.0

    await actuator.apply(_decision(16.0), snapshot, hardware, min_current=6.0, max_current=16.0, now=now)
    assert hardware.currents == [6.0]
    await actuator.apply(_decision(16.0), snapshot, hardware, min_current=6.0, max_current=16.0, now=now + 5)
    assert hardware.currents == [6.0, 16.0]


@pytest.mark.asyncio
async def test_actuator_skips_unchanged_current() -> None:
    hardware = FakeHardware()
    actuator = EvActuator()
    snapshot = _snapshot(charging=True, current_a=16.0)
    await actuator.apply(_decision(16.0), snapshot, hardware, min_current=6.0, max_current=16.0, now=1.0)
    await actuator.apply(_decision(16.0), snapshot, hardware, min_current=6.0, max_current=16.0, now=2.0)
    assert hardware.currents == [16.0]


@pytest.mark.asyncio
async def test_actuator_stops_with_zero() -> None:
    hardware = FakeHardware()
    actuator = EvActuator()
    snapshot = _snapshot(charging=True, current_a=16.0)
    await actuator.apply(_decision(16.0), snapshot, hardware, min_current=6.0, max_current=16.0, now=1.0)
    await actuator.apply(_decision(0.0, reason=EvReason.PV_STOP), snapshot, hardware, min_current=6.0, max_current=16.0, now=2.0)
    assert hardware.currents == [16.0, 0.0]


@pytest.mark.asyncio
async def test_actuator_phase_switch_at_minimum_current() -> None:
    hardware = FakeHardware()
    actuator = EvActuator()
    now = 1000.0
    charging = _snapshot(charging=True, current_a=16.0, power_w=3700.0, phases=3)

    # EVCC-gedrag: eerst naar minimumstroom, dan direct wisselen; geen 0 A.
    await actuator.apply(
        _decision(16.0, phase=1), charging, hardware, min_current=6.0, max_current=16.0, now=now
    )
    assert hardware.currents == [6.0]
    assert hardware.phases == [1]

    # De sessie laadt door; de volgende regelstap schaalt weer op.
    await actuator.apply(
        _decision(16.0, phase=1), charging, hardware, min_current=6.0, max_current=16.0, now=now + 5
    )
    assert hardware.currents == [6.0, 16.0]
    assert hardware.phases == [1]


@pytest.mark.asyncio
async def test_actuator_phase_guard_blocks_measurement_and_second_switch() -> None:
    hardware = FakeHardware()
    actuator = EvActuator()
    now = 1000.0
    charging = _snapshot(charging=True, current_a=10.0, power_w=2300.0, phases=3)
    await actuator.apply(
        _decision(10.0, phase=1), charging, hardware, min_current=6.0, max_current=16.0, now=now
    )
    assert hardware.phases == [1]
    assert actuator.measurement_locked(now + 1)

    # Gemeten 3 fase is tijdens de guard onbetrouwbaar en wordt genegeerd.
    actuator.update_phases(3, now + 1)
    assert actuator.known_phases == 1

    # Een tweede wissel start niet tijdens de guard.
    await actuator.apply(
        _decision(10.0, phase=3), charging, hardware, min_current=6.0, max_current=16.0, now=now + 10
    )
    assert hardware.phases == [1]

    # Na de guard is de meting weer leidend en kan er opnieuw gewisseld worden.
    actuator.update_phases(3, now + PHASE_MEASURE_GUARD_S + 1)
    assert actuator.known_phases == 3
    await actuator.apply(
        _decision(10.0, phase=1),
        charging,
        hardware,
        min_current=6.0,
        max_current=16.0,
        now=now + PHASE_MEASURE_GUARD_S + 2,
    )
    assert hardware.phases == [1, 1]


@pytest.mark.asyncio
async def test_actuator_does_not_loop_on_unsupported_phase_switch() -> None:
    hardware = FakeHardware(ok=False)
    actuator = EvActuator()
    snapshot = _snapshot(phases=3)
    now = 1000.0
    await actuator.apply(
        _decision(10.0, phase=1), snapshot, hardware, min_current=6.0, max_current=16.0, now=now
    )
    assert hardware.phases == [1]
    # De stroomregeling gaat gewoon door (start op minimum).
    assert hardware.currents == [6.0]
    # Binnen de backoff geen nieuwe fasepoging.
    await actuator.apply(
        _decision(10.0, phase=1),
        snapshot,
        hardware,
        min_current=6.0,
        max_current=16.0,
        now=now + 1,
    )
    assert hardware.phases == [1]


@pytest.mark.asyncio
async def test_controller_offers_current_when_charger_waits_for_authorization() -> None:
    hardware = FakeHardware()
    controller = EvController(hardware)
    config = _config("smart")
    house = _house(
        ev=EvState(
            asset_id="ev",
            connected=True,
            current_a=0.0,
            extra={
                "connected": True,
                "status_label": "plugged_in_pending_auth",
                "status_code": 1,
            },
        )
    )
    now = datetime.now(UTC)
    await controller.tick(
        config=config, house=house, plan_slot=_slot(16.0), safety=SafetyStatus(), now=now
    )
    assert hardware.currents == [6.0]
    assert "wacht op auto" in controller.status_reason

    await controller.tick(
        config=config,
        house=house,
        plan_slot=_slot(16.0),
        safety=SafetyStatus(),
        now=now + timedelta(seconds=5),
    )
    assert hardware.currents == [6.0, 16.0]


# ---------------------------------------------------------------------------
# Controller
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_controller_fast_mode_writes_minimum_then_maximum() -> None:
    hardware = FakeHardware()
    controller = EvController(hardware)
    config = _config("fast")
    house = _house(ev=EvState(asset_id="ev", connected=True, charging=False, current_a=0.0))
    now = datetime.now(UTC)

    decision = await controller.tick(
        config=config, house=house, plan_slot=None, safety=SafetyStatus(), now=now
    )
    assert decision.reason is EvReason.FAST
    assert hardware.currents == [6.0]

    await controller.tick(
        config=config, house=house, plan_slot=None, safety=SafetyStatus(), now=now + timedelta(seconds=5)
    )
    assert hardware.currents == [6.0, 16.0]
    assert controller.status_reason == str(EvReason.FAST)


@pytest.mark.asyncio
async def test_controller_task_pause_and_limit() -> None:
    hardware = FakeHardware()
    controller = EvController(hardware)
    config = _config("fast")
    house = _house(ev=EvState(asset_id="ev", connected=True, current_a=0.0))
    now = datetime.now(UTC)

    paused = await controller.tick(
        config=config,
        house=house,
        plan_slot=None,
        safety=SafetyStatus(),
        task_pause=True,
        now=now,
    )
    assert paused.current_a == 0.0
    assert paused.reason is EvReason.TASK_PAUSE

    limited = await controller.tick(
        config=config,
        house=house,
        plan_slot=None,
        safety=SafetyStatus(),
        task_max_current=8.0,
        now=now + timedelta(seconds=5),
    )
    assert limited.current_a == 8.0
    assert limited.reason is EvReason.TASK_LIMIT


@pytest.mark.asyncio
async def test_controller_switches_phase_immediately_and_keeps_charging() -> None:
    hardware = FakeHardware()
    controller = EvController(hardware)
    config = _config("pv")
    house = _house(
        pv=8000.0,
        baseload=0.0,
        ev=EvState(
            asset_id="ev",
            connected=True,
            current_a=0.0,
            phases=1,
            extra={"phases_measured": True},
        ),
    )
    now = datetime.now(UTC)
    await controller.tick(
        config=config, house=house, plan_slot=None, safety=SafetyStatus(), now=now
    )
    # Fasewissel gebeurt meteen; de auto hoeft niet eerst te stoppen.
    assert hardware.phases == [3]

    # Na de enable-delay start het laden op minimumstroom, zonder extra wissel
    # (de lader meet nu 3 fase).
    house_after = _house(
        pv=8000.0,
        baseload=0.0,
        ev=EvState(
            asset_id="ev",
            connected=True,
            current_a=0.0,
            phases=3,
            extra={"phases_measured": True},
        ),
    )
    await controller.tick(
        config=config,
        house=house_after,
        plan_slot=None,
        safety=SafetyStatus(),
        now=now + timedelta(seconds=61),
    )
    assert hardware.phases == [3]
    assert 6.0 in hardware.currents


@pytest.mark.asyncio
async def test_controller_reset_clears_status() -> None:
    controller = EvController(FakeHardware())
    controller.status_reason = "iets"
    controller.reset()
    assert controller.status_reason == ""


def test_ev_mode_values() -> None:
    assert {mode.value for mode in EvMode} == {"off", "pv", "min_pv", "smart", "fast"}
