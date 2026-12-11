from __future__ import annotations

from datetime import datetime, timedelta

from hems.config import DEFAULT_CONFIG
from hems.core.domain import EvState, HouseState, MeterReading, Plan, PlanSlot, SafetyStatus
from hems.core.timeutil import UTC
from hems.runtime.ev_control import EvChargeController, EvChargeState


def _config(mode: str):
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.ev.enabled = True
    config.ev.mode = mode
    config.ev.min_current_a = 6.0
    config.ev.max_current_a = 16.0
    config.ev.phases = 3
    config.grid.fuse_a = 25.0
    config.grid.safety_margin_a = 0.0
    return config


def _house(*, pv: float, baseload: float, ev: EvState | None) -> HouseState:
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


def _plan(current_a: float) -> Plan:
    now = datetime.now(UTC)
    return Plan(
        plan_id="test",
        horizon_start=now,
        horizon_end=now + timedelta(minutes=15),
        slots=[
            PlanSlot(
                start=now,
                end=now + timedelta(minutes=15),
                ev_current_a=current_a,
                ev_power_w=current_a * 230 * 3,
            )
        ],
    )


def test_fast_always_offers_maximum_current_even_when_idle() -> None:
    controller = EvChargeController()
    ev = EvState(asset_id="ev_charger", connected=True, charging=False, current_a=0.0, phases=3)
    decision = controller.decide(
        config=_config("fast"),
        house=_house(pv=0.0, baseload=1000.0, ev=ev),
        plan=None,
        safety=SafetyStatus(),
    )
    assert decision.state is EvChargeState.READY
    assert decision.current_a == 16.0
    assert "maximaal" in decision.reason


def test_smart_starts_on_minimum_and_follows_plan_block() -> None:
    controller = EvChargeController()
    config = _config("smart")
    ev = EvState(asset_id="ev_charger", connected=True, charging=False, current_a=0.0, phases=3)
    first = controller.decide(
        config=config,
        house=_house(pv=0.0, baseload=1000.0, ev=ev),
        plan=_plan(12.0),
        safety=SafetyStatus(),
    )
    assert first.current_a == 6.0
    charging = ev.model_copy(update={"charging": True, "current_a": 6.0})
    second = controller.decide(
        config=config,
        house=_house(pv=0.0, baseload=1000.0, ev=charging),
        plan=_plan(12.0),
        safety=SafetyStatus(),
    )
    assert second.current_a == 12.0
    stopped = controller.decide(
        config=config,
        house=_house(pv=0.0, baseload=1000.0, ev=charging),
        plan=_plan(0.0),
        safety=SafetyStatus(),
    )
    assert stopped.current_a == 0.0


def test_pv_mode_starts_after_two_surplus_cycles() -> None:
    controller = EvChargeController()
    ev = EvState(asset_id="ev_charger", connected=True, charging=False, current_a=0.0, phases=3)
    house = _house(pv=6000.0, baseload=500.0, ev=ev)
    first = controller.decide(config=_config("pv"), house=house, plan=None, safety=SafetyStatus())
    second = controller.decide(config=_config("pv"), house=house, plan=None, safety=SafetyStatus())
    assert first.current_a == 0.0
    assert second.current_a == 6.0


def test_auth_required_never_writes_a_current() -> None:
    controller = EvChargeController()
    ev = EvState(
        asset_id="ev_charger",
        connected=True,
        charging=False,
        current_a=0.0,
        extra={"status_code": 1, "status_label": "plugged_in_pending_auth"},
    )
    decision = controller.decide(
        config=_config("fast"),
        house=_house(pv=0.0, baseload=1000.0, ev=ev),
        plan=None,
        safety=SafetyStatus(),
    )
    assert decision.state is EvChargeState.AUTH_REQUIRED
    assert decision.current_a == 16.0
    assert "maximaal" in decision.reason


def test_dlb_safety_owns_the_current() -> None:
    controller = EvChargeController()
    ev = EvState(asset_id="ev_charger", connected=True, charging=True, current_a=10.0)
    decision = controller.decide(
        config=_config("fast"),
        house=_house(pv=0.0, baseload=1000.0, ev=ev),
        plan=None,
        safety=SafetyStatus(dlb_active=True),
    )
    assert decision.current_a is None
    assert "DLB" in decision.reason


def test_fast_requests_three_phase_when_charger_is_one_phase() -> None:
    controller = EvChargeController()
    ev = EvState(
        asset_id="ev_charger",
        connected=True,
        charging=True,
        current_a=15.6,
        power_w=3500.0,
        phases=1,
    )
    decision = controller.decide(
        config=_config("fast"),
        house=_house(pv=0.0, baseload=1000.0, ev=ev),
        plan=None,
        safety=SafetyStatus(),
    )
    assert decision.current_a == 16.0
    assert decision.phase_mode == 3


def test_pv_requests_three_phase_when_surplus_allows_it() -> None:
    controller = EvChargeController()
    ev = EvState(asset_id="ev_charger", connected=True, charging=True, current_a=6.0, phases=1)
    decision = controller.decide(
        config=_config("pv"),
        house=_house(pv=7000.0, baseload=500.0, ev=ev),
        plan=None,
        safety=SafetyStatus(),
    )
    assert decision.phase_mode == 3
