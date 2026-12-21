"""Tests voor de takenfunctie: catalogus, context, evaluatie en resolutie."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from hems.config import DEFAULT_CONFIG
from hems.core.domain import (
    AssetConfig,
    AssetKind,
    BatteryState,
    Capability,
    EvState,
    HouseState,
    MeterReading,
    Plan,
    PlanReason,
    PlanSlot,
    PriceSeries,
    PriceSlot,
    SafetyStatus,
    StrategyName,
)
from hems.core.tasks import (
    CATALOG,
    TEMPLATES,
    Task,
    TaskCard,
    TaskContext,
    TaskKind,
    TaskLimits,
    TaskStateStore,
    build_context,
    classify_price,
    explain_task,
    validate_task,
)
from hems.core.tasks.cards import get_card, next_occurrence
from hems.core.tasks.evaluate import (
    changed_edge,
    evaluate_condition,
    falling_edge,
    rising_edge,
    trigger_signal,
)
from hems.core.timeutil import UTC

TZ = ZoneInfo("Europe/Amsterdam")
NOW = datetime(2026, 6, 15, 10, 0, tzinfo=UTC)  # lokaal 12:00, maandag
LIMITS = TaskLimits(ev_min_current_a=6.0, ev_max_current_a=16.0)


def price_slot(start: datetime, import_ct: float = 20.0, export_ct: float = 5.0) -> PriceSlot:
    return PriceSlot(
        start=start,
        end=start + timedelta(minutes=15),
        import_eur_kwh=import_ct / 100.0,
        export_eur_kwh=export_ct / 100.0,
    )


def make_context(
    *,
    now: datetime = NOW,
    prices_ct: list[float] | None = None,
    ev: EvState | None = None,
    battery: BatteryState | None = None,
    meter: MeterReading | None = None,
    plan: Plan | None = None,
    pv_w: float = 0.0,
    ev_mode: str = "fast",
    safety: SafetyStatus | None = None,
) -> TaskContext:
    values = prices_ct if prices_ct is not None else [20.0]
    slots = [price_slot(now + index * timedelta(minutes=15), value) for index, value in enumerate(values)]
    return build_context(
        now=now,
        tz=TZ,
        house=HouseState(
            now=now,
            ev=ev,
            battery=battery,
            meter=meter,
            pv_power_w=pv_w,
            baseload_w=500.0,
        ),
        plan=plan,
        prices=PriceSeries(slots=slots),
        safety=safety or SafetyStatus(),
        ev_mode=ev_mode,
        fuse_a=25.0,
        grid_phases=3,
    )


def policy(
    *,
    task_id: str = "policy",
    conditions: list[TaskCard] | None = None,
    actions: list[TaskCard] | None = None,
    priority: int = 50,
) -> Task:
    return Task(
        id=task_id,
        name=task_id,
        kind=TaskKind.POLICY,
        priority=priority,
        conditions=conditions or [],
        actions=actions or [TaskCard(id="a1", type="ev_pause")],
    )


def event_task(
    *,
    task_id: str = "event",
    trigger: TaskCard | None = None,
    conditions: list[TaskCard] | None = None,
    actions: list[TaskCard] | None = None,
    cooldown_s: float = 0.0,
) -> Task:
    return Task(
        id=task_id,
        name=task_id,
        kind=TaskKind.EVENT,
        cooldown_s=cooldown_s,
        triggers=[trigger or TaskCard(id="t1", type="price_above", args={"ct": 15, "price_kind": "import"})],
        conditions=conditions or [],
        actions=actions
        or [TaskCard(id="a1", type="notify", args={"message": "test", "level": "info"})],
    )


# ---------------------------------------------------------------------------
# Catalogus en validatie
# ---------------------------------------------------------------------------


def test_catalog_is_consistent_and_complete() -> None:
    assert len(CATALOG) >= 40
    for card_type, spec in CATALOG.items():
        assert card_type == spec.type
        assert spec.label
        if spec.kind.value == "action":
            assert spec.effect is not None, spec.type
        else:
            assert spec.effect is None, spec.type
        for arg in spec.args:
            assert arg.name and arg.label
            if arg.type == "enum":
                assert arg.options


def test_all_templates_are_valid() -> None:
    assert len(TEMPLATES) == 5
    for template in TEMPLATES:
        assert validate_task(template.task, DEFAULT_CONFIG.assets) == [], template.id


def test_validate_task_rejects_card_in_wrong_column() -> None:
    task = policy(conditions=[TaskCard(id="c1", type="ev_set_current", args={"a": 10})])
    errors = validate_task(task, DEFAULT_CONFIG.assets)
    assert any("hoort bij Dan" in error for error in errors)


def test_validate_task_rejects_unknown_and_invalid_args() -> None:
    task = policy(
        conditions=[
            TaskCard(id="c1", type="price_is_above", args={"ct": 22, "bogus": True}),
            TaskCard(id="c2", type="price_is_below", args={"ct": "duur"}),
            TaskCard(id="c3", type="price_level_is", args={"level": "onbekend"}),
        ]
    )
    errors = validate_task(task, DEFAULT_CONFIG.assets)
    assert any("onbekende instelling" in error for error in errors)
    assert any("moet een getal zijn" in error for error in errors)
    assert any("ongeldige waarde" in error for error in errors)


def test_validate_task_checks_asset_capability() -> None:
    assets = [
        AssetConfig(
            id="plug",
            name="Stekker",
            kind=AssetKind.SMART_PLUG,
            adapter="zigbee2mqtt",
            capabilities=[Capability.SET_ON_OFF],
        )
    ]
    task = event_task(
        actions=[
            TaskCard(id="a1", type="plug_set_on", args={"asset": "plug", "on": "on"}),
            TaskCard(id="a2", type="plug_set_on", args={"asset": "onbekend", "on": "on"}),
        ]
    )
    errors = validate_task(task, assets)
    assert any("onbekend apparaat" in error for error in errors)


def test_task_model_rejects_for_s_on_action_and_duplicate_ids() -> None:
    with pytest.raises(ValidationError):
        Task(
            id="x",
            name="X",
            kind=TaskKind.POLICY,
            conditions=[],
            actions=[TaskCard(id="a1", type="ev_pause", for_s=300)],
        )
    with pytest.raises(ValidationError):
        Task(
            id="x",
            name="X",
            kind=TaskKind.POLICY,
            conditions=[TaskCard(id="c1", type="ev_connected")],
            actions=[TaskCard(id="c1", type="ev_pause")],
        )


def test_event_task_requires_exactly_one_trigger() -> None:
    with pytest.raises(ValidationError):
        Task(id="x", name="X", kind=TaskKind.EVENT, triggers=[], actions=[TaskCard(id="a1", type="notify", args={"message": "x"})])
    with pytest.raises(ValidationError):
        Task(
            id="x",
            name="X",
            kind=TaskKind.EVENT,
            triggers=[
                TaskCard(id="t1", type="price_above", args={"ct": 10}),
                TaskCard(id="t2", type="price_below", args={"ct": 10}),
            ],
            actions=[TaskCard(id="a1", type="notify", args={"message": "x"})],
        )


def test_next_occurrence_moves_to_tomorrow() -> None:
    local = NOW.astimezone(TZ)
    assert next_occurrence(local, "21:00").date() == local.date()
    assert next_occurrence(local, "09:00").date() == (local + timedelta(days=1)).date()


# ---------------------------------------------------------------------------
# Context
# ---------------------------------------------------------------------------


def test_classify_price_levels() -> None:
    assert classify_price(0.10, 0.10, 0.50) == "very_cheap"
    assert classify_price(0.22, 0.10, 0.50) == "cheap"
    assert classify_price(0.30, 0.10, 0.50) == "normal"
    assert classify_price(0.42, 0.10, 0.50) == "expensive"
    assert classify_price(0.50, 0.10, 0.50) == "very_expensive"
    assert classify_price(0.30, 0.30, 0.31) == "normal"


def test_context_price_metrics() -> None:
    ctx = make_context(prices_ct=[10, 20, 30, 40])
    assert ctx.get("price.now_import_ct") == pytest.approx(10.0)
    assert ctx.get("price.min_24h_ct") == pytest.approx(10.0)
    assert ctx.get("price.max_24h_ct") == pytest.approx(40.0)
    assert ctx.get("price.level") == "very_cheap"
    assert ctx.get("price.rank_pct_24h") == pytest.approx(25.0)
    assert ctx.get("price.is_cheapest_quarter") is True


def test_context_unknown_values_are_none() -> None:
    ctx = make_context(prices_ct=[20])
    assert ctx.get("battery.soc_pct") is None
    assert ctx.get("ev.connected") is None
    assert ctx.get("grid.import_w") is None
    assert ctx.get("plan.available") is False


def test_context_reads_ev_battery_meter_and_plan() -> None:
    ev = EvState(connected=True, charging=True, soc_pct=42.0, target_soc_pct=80.0, power_w=7000.0)
    battery = BatteryState(soc_pct=55.0, reserve_soc_pct=15.0, power_w=-1200.0)
    meter = MeterReading(ts=NOW, power_import_w=2500.0, current_l1_a=18.0, current_l2_a=5.0, current_l3_a=4.0)
    plan = Plan(
        plan_id="plan-1",
        horizon_start=NOW,
        horizon_end=NOW + timedelta(hours=1),
        strategy=StrategyName.COST_MINIMIZATION,
        slots=[
            PlanSlot(
                start=NOW,
                end=NOW + timedelta(minutes=15),
                ev_current_a=10.0,
                battery_discharge_w=800.0,
                reason=PlanReason.PRICE,
            )
        ],
    )
    ctx = make_context(ev=ev, battery=battery, meter=meter, plan=plan)
    assert ctx.get("ev.connected") is True
    assert ctx.get("ev.soc_pct") == 42.0
    assert ctx.get("battery.soc_pct") == 55.0
    assert ctx.get("battery.discharging") is True
    assert ctx.get("grid.import_w") == pytest.approx(2500.0)
    assert ctx.get("grid.max_phase_a") == pytest.approx(18.0)
    assert ctx.get("plan.ev_current_a") == pytest.approx(10.0)
    assert ctx.get("plan.battery_w") == pytest.approx(-800.0)
    assert ctx.get("plan.reason") == "price"


# ---------------------------------------------------------------------------
# Voorwaarden
# ---------------------------------------------------------------------------


def test_condition_price_comparison_and_negate() -> None:
    ctx = make_context(prices_ct=[30])
    card = TaskCard(id="c1", type="price_is_above", args={"ct": 22, "price_kind": "import"})
    assert evaluate_condition(card, ctx) is True
    negated = TaskCard(
        id="c1",
        type="price_is_above",
        args={"ct": 22, "price_kind": "import"},
        negate=True,
    )
    task = policy(conditions=[negated], actions=[TaskCard(id="a1", type="ev_pause")])
    assert TaskStateStore().step([task], ctx, LIMITS, TZ).traces[0].matched is False
    unknown = make_context(prices_ct=[])
    assert evaluate_condition(card, unknown) is None


def test_condition_time_window_overnight_and_days() -> None:
    night = datetime(2026, 6, 15, 21, 0, tzinfo=UTC)  # lokaal 23:00
    ctx = make_context(now=night, prices_ct=[20])
    card = TaskCard(
        id="c1",
        type="time_window",
        args={"start": "22:00", "end": "06:00", "days": ["mon"]},
    )
    assert evaluate_condition(card, ctx) is True
    card.args["days"] = ["tue"]
    assert evaluate_condition(card, ctx) is False
    day = make_context(now=datetime(2026, 6, 15, 10, 0, tzinfo=UTC), prices_ct=[20])
    card.args["days"] = ["mon"]
    assert evaluate_condition(card, day) is False


def test_condition_ev_and_battery_values() -> None:
    ev = EvState(connected=True, charging=False, soc_pct=35.0)
    battery = BatteryState(soc_pct=20.0, reserve_soc_pct=20.0)
    ctx = make_context(ev=ev, battery=battery)
    assert evaluate_condition(TaskCard(id="c1", type="ev_connected"), ctx) is True
    assert evaluate_condition(TaskCard(id="c2", type="ev_charging"), ctx) is False
    assert evaluate_condition(TaskCard(id="c3", type="ev_soc_below", args={"pct": 50}), ctx) is True
    assert evaluate_condition(TaskCard(id="c4", type="battery_reserve_reached"), ctx) is True
    assert evaluate_condition(TaskCard(id="c5", type="battery_soc_above", args={"pct": 50}), ctx) is False


def test_plan_says_requires_a_plan() -> None:
    card = TaskCard(id="c1", type="plan_says", args={"state": "ev_charge"})
    assert evaluate_condition(card, make_context()) is None
    plan = Plan(
        plan_id="p",
        horizon_start=NOW,
        horizon_end=NOW + timedelta(hours=1),
        slots=[PlanSlot(start=NOW, end=NOW + timedelta(minutes=15), ev_current_a=8.0)],
    )
    assert evaluate_condition(card, make_context(plan=plan)) is True


def test_three_valued_logic_blocks_action() -> None:
    task = policy(
        conditions=[
            TaskCard(id="c1", type="ev_connected"),
            TaskCard(id="c2", type="price_is_above", args={"ct": 22}),
        ],
        actions=[TaskCard(id="a1", type="ev_pause")],
    )
    store = TaskStateStore()
    step = store.step([task], make_context(prices_ct=[30]), LIMITS, TZ)
    assert step.traces[0].matched is None
    assert any("onbekend" in failure for failure in step.traces[0].failed)
    assert step.overrides.ev_pause is False


def test_for_s_requires_dwell_and_resets() -> None:
    task = policy(
        conditions=[
            TaskCard(
                id="c1",
                type="price_is_below",
                args={"ct": 15, "price_kind": "import"},
                for_s=300,
            )
        ],
        actions=[TaskCard(id="a1", type="ev_pause")],
    )
    store = TaskStateStore()
    start = NOW
    assert store.step([task], make_context(now=start, prices_ct=[10]), LIMITS, TZ).traces[0].matched is False
    later = start + timedelta(seconds=301)
    assert store.step([task], make_context(now=later, prices_ct=[10]), LIMITS, TZ).traces[0].matched is True
    drop = start + timedelta(seconds=302)
    assert store.step([task], make_context(now=drop, prices_ct=[20]), LIMITS, TZ).traces[0].matched is False
    again = start + timedelta(seconds=303)
    assert store.step([task], make_context(now=again, prices_ct=[10]), LIMITS, TZ).traces[0].matched is False


# ---------------------------------------------------------------------------
# Triggers
# ---------------------------------------------------------------------------


def test_price_trigger_fires_once_per_rising_edge() -> None:
    task = event_task()
    store = TaskStateStore()
    assert not store.step([task], make_context(prices_ct=[10]), LIMITS, TZ).events
    fired = store.step([task], make_context(prices_ct=[20]), LIMITS, TZ)
    assert len(fired.events) == 1
    assert fired.traces[0].fired is True
    assert not store.step([task], make_context(prices_ct=[25]), LIMITS, TZ).events
    assert not store.step([task], make_context(prices_ct=[10]), LIMITS, TZ).events
    assert len(store.step([task], make_context(prices_ct=[30]), LIMITS, TZ).events) == 1


def test_charging_stopped_uses_falling_edge() -> None:
    task = event_task(trigger=TaskCard(id="t1", type="ev_charging_stopped"))
    store = TaskStateStore()
    charging = EvState(connected=True, charging=True, soc_pct=50.0)
    stopped = EvState(connected=True, charging=False, soc_pct=50.0)
    assert not store.step([task], make_context(ev=charging), LIMITS, TZ).events
    assert len(store.step([task], make_context(ev=stopped), LIMITS, TZ).events) == 1


def test_price_level_changed_respects_target() -> None:
    task = event_task(trigger=TaskCard(id="t1", type="price_level_changed", args={"level": "very_expensive"}))
    store = TaskStateStore()
    cheap = make_context(prices_ct=[10, 50, 50, 50])
    assert not store.step([task], cheap, LIMITS, TZ).events
    expensive = make_context(prices_ct=[50, 50, 10, 10])
    assert len(store.step([task], expensive, LIMITS, TZ).events) == 1


def test_schedule_daily_fires_once_at_target_time() -> None:
    task = event_task(trigger=TaskCard(id="t1", type="schedule_daily", args={"time": "07:00"}))
    store = TaskStateStore()
    before = datetime(2026, 6, 15, 4, 59, tzinfo=UTC)  # lokaal 06:59
    assert not store.step([task], make_context(now=before), LIMITS, TZ).events
    at = datetime(2026, 6, 15, 5, 0, tzinfo=UTC)
    assert len(store.step([task], make_context(now=at), LIMITS, TZ).events) == 1
    assert not store.step([task], make_context(now=at + timedelta(minutes=1)), LIMITS, TZ).events
    next_day = at + timedelta(days=1)
    assert len(store.step([task], make_context(now=next_day), LIMITS, TZ).events) == 1


def test_schedule_interval_fires_on_slot_change() -> None:
    task = event_task(trigger=TaskCard(id="t1", type="schedule_interval", args={"minutes": 15}))
    store = TaskStateStore()
    assert not store.step([task], make_context(now=NOW), LIMITS, TZ).events
    assert len(store.step([task], make_context(now=NOW + timedelta(minutes=15)), LIMITS, TZ).events) == 1
    assert not store.step([task], make_context(now=NOW + timedelta(minutes=16)), LIMITS, TZ).events


def test_event_cooldown_blocks_second_fire() -> None:
    task = event_task(cooldown_s=600)
    store = TaskStateStore()
    assert not store.step([task], make_context(now=NOW, prices_ct=[10]), LIMITS, TZ).events
    assert len(store.step([task], make_context(now=NOW + timedelta(seconds=1), prices_ct=[20]), LIMITS, TZ).events) == 1
    store.step([task], make_context(now=NOW + timedelta(seconds=2), prices_ct=[10]), LIMITS, TZ)
    blocked = store.step([task], make_context(now=NOW + timedelta(seconds=3), prices_ct=[20]), LIMITS, TZ)
    assert not blocked.events
    store.step([task], make_context(now=NOW + timedelta(seconds=700), prices_ct=[10]), LIMITS, TZ)
    assert len(store.step([task], make_context(now=NOW + timedelta(seconds=701), prices_ct=[20]), LIMITS, TZ).events) == 1


# ---------------------------------------------------------------------------
# Acties en conflictresolutie
# ---------------------------------------------------------------------------


def test_stacking_current_limits_takes_strictest() -> None:
    first = policy(
        task_id="a",
        conditions=[TaskCard(id="c1", type="ev_connected")],
        actions=[TaskCard(id="a1", type="ev_set_current", args={"a": 12})],
    )
    second = policy(
        task_id="b",
        conditions=[TaskCard(id="c1", type="ev_connected")],
        actions=[TaskCard(id="a1", type="ev_set_current", args={"a": 8})],
    )
    ev = EvState(connected=True, soc_pct=40.0)
    step = TaskStateStore().step([first, second], make_context(ev=ev), LIMITS, TZ)
    assert step.overrides.ev_max_current_a == pytest.approx(8.0)


def test_pause_composes_with_or() -> None:
    pause = policy(
        task_id="a",
        conditions=[TaskCard(id="c1", type="ev_connected")],
        actions=[TaskCard(id="a1", type="ev_pause")],
    )
    limit = policy(
        task_id="b",
        conditions=[TaskCard(id="c1", type="ev_connected")],
        actions=[TaskCard(id="a1", type="ev_set_current", args={"a": 10})],
    )
    step = TaskStateStore().step([pause, limit], make_context(ev=EvState(connected=True)), LIMITS, TZ)
    assert step.overrides.ev_pause is True
    assert step.overrides.ev_max_current_a == pytest.approx(10.0)


def test_conflicting_battery_modes_use_priority() -> None:
    hold = policy(
        task_id="hold",
        priority=60,
        conditions=[TaskCard(id="c1", type="ev_connected")],
        actions=[TaskCard(id="a1", type="battery_hold")],
    )
    setpoint = policy(
        task_id="setpoint",
        priority=40,
        conditions=[TaskCard(id="c1", type="ev_connected")],
        actions=[TaskCard(id="a1", type="battery_set_power", args={"w": 1500})],
    )
    step = TaskStateStore().step([hold, setpoint], make_context(ev=EvState(connected=True)), LIMITS, TZ)
    assert step.overrides.battery_mode == "hold"
    assert step.overrides.battery_power_w == 0.0
    assert step.trace("setpoint").overruled


def test_block_discharge_and_hp_override() -> None:
    task = policy(
        conditions=[TaskCard(id="c1", type="ev_connected")],
        actions=[
            TaskCard(id="a1", type="battery_no_discharge"),
            TaskCard(id="a2", type="hp_set_on", args={"on": "off"}),
        ],
    )
    step = TaskStateStore().step([task], make_context(ev=EvState(connected=True)), LIMITS, TZ)
    assert step.overrides.battery_block_discharge is True
    assert step.overrides.hp_on is False


def test_charging_active_condition_modes() -> None:
    both = TaskCard(id="c", type="charging_active", args={"mode": "both"})
    ctx_both = make_context(
        battery=BatteryState(power_w=5000.0),
        ev=EvState(charging=True),
    )
    assert evaluate_condition(both, ctx_both) is True

    ctx_ev = make_context(battery=BatteryState(power_w=0.0), ev=EvState(charging=True))
    assert evaluate_condition(both, ctx_ev) is False
    assert evaluate_condition(TaskCard(id="c", type="charging_active", args={"mode": "ev"}), ctx_ev) is True
    assert evaluate_condition(TaskCard(id="c", type="charging_active", args={"mode": "battery"}), ctx_ev) is False
    assert evaluate_condition(TaskCard(id="c", type="charging_active", args={"mode": "either"}), ctx_ev) is True

    ctx_battery = make_context(battery=BatteryState(power_w=3000.0), ev=EvState(charging=False))
    assert evaluate_condition(TaskCard(id="c", type="charging_active", args={"mode": "battery"}), ctx_battery) is True
    assert evaluate_condition(TaskCard(id="c", type="charging_active", args={"mode": "both"}), ctx_battery) is False
    # Ontbrekende accu = onbekend; de voorwaarde blokkeert.
    ctx_unknown = make_context(ev=EvState(charging=True))
    assert evaluate_condition(both, ctx_unknown) is None


def test_charging_active_release_grace_prevents_short_flapping() -> None:
    task = policy(
        task_id="quooker",
        priority=50,
        conditions=[TaskCard(id="c1", type="charging_active", args={"mode": "both"})],
        actions=[TaskCard(id="a1", type="plug_hold", args={"asset": "plug1", "on": "off"})],
    )
    store = TaskStateStore()
    t0 = NOW
    both = make_context(
        now=t0,
        ev=EvState(charging=True),
        battery=BatteryState(power_w=5000.0),
    )
    assert store.step([task], both, LIMITS, TZ).overrides.plug_holds == {"plug1": False}

    # Een korte dip van 60 s is nog geen einde van het laadmoment.
    dip = make_context(
        now=t0 + timedelta(seconds=60),
        ev=EvState(charging=True),
        battery=BatteryState(power_w=0.0),
    )
    assert store.step([task], dip, LIMITS, TZ).overrides.plug_holds == {"plug1": False}

    # Herstel wist de release-timer.
    recovered = make_context(
        now=t0 + timedelta(seconds=70),
        ev=EvState(charging=True),
        battery=BatteryState(power_w=5000.0),
    )
    assert store.step([task], recovered, LIMITS, TZ).overrides.plug_holds == {"plug1": False}

    # Ook een kort ontbrekende batterijmeting houdt de actie vast.
    unknown = make_context(
        now=t0 + timedelta(seconds=130),
        ev=EvState(charging=True),
        battery=None,
    )
    assert store.step([task], unknown, LIMITS, TZ).overrides.plug_holds == {"plug1": False}

    # Na 120 s onafgebroken onwaar/onbekend vervalt de voorwaarde alsnog.
    gone = make_context(
        now=t0 + timedelta(seconds=260),
        ev=EvState(charging=True),
        battery=BatteryState(power_w=0.0),
    )
    step = store.step([task], gone, LIMITS, TZ)
    assert step.overrides.plug_holds == {}
    trace = step.trace("quooker")
    assert trace is not None
    assert trace.matched is False


def test_plug_hold_override_and_conflict() -> None:
    task = policy(
        task_id="uit",
        priority=60,
        conditions=[TaskCard(id="c1", type="ev_connected")],
        actions=[TaskCard(id="a1", type="plug_hold", args={"asset": "plug1", "on": "off"})],
    )
    step = TaskStateStore().step([task], make_context(ev=EvState(connected=True)), LIMITS, TZ)
    assert step.overrides.plug_holds == {"plug1": False}
    assert step.overrides.active is True

    loser = policy(
        task_id="aan",
        priority=40,
        conditions=[TaskCard(id="c1", type="ev_connected")],
        actions=[TaskCard(id="a1", type="plug_hold", args={"asset": "plug1", "on": "on"})],
    )
    step2 = TaskStateStore().step([task, loser], make_context(ev=EvState(connected=True)), LIMITS, TZ)
    assert step2.overrides.plug_holds == {"plug1": False}
    assert step2.trace("aan").overruled


def test_charging_active_and_plug_hold_in_catalog() -> None:
    from hems.core.tasks.models import CardEffect, CardKind, TaskKind

    cond = CATALOG["charging_active"]
    assert cond.kind is CardKind.CONDITION
    assert cond.supports_for is True
    action = CATALOG["plug_hold"]
    assert action.kind is CardKind.ACTION
    assert action.effect is CardEffect.SUSTAINED
    assert action.task_kinds == [TaskKind.POLICY]


def test_planner_permissions_stack_restrictively() -> None:
    allow = policy(
        task_id="allow",
        priority=70,
        conditions=[TaskCard(id="c1", type="ev_connected")],
        actions=[TaskCard(id="a1", type="ev_battery_support", args={"allowed": "yes"})],
    )
    deny = policy(
        task_id="deny",
        priority=10,
        conditions=[TaskCard(id="c1", type="ev_connected")],
        actions=[TaskCard(id="a1", type="ev_battery_support", args={"allowed": "no"})],
    )
    step = TaskStateStore().step([allow, deny], make_context(ev=EvState(connected=True)), LIMITS, TZ)
    assert step.planner.ev_battery_support is False


def test_planner_max_price_follows_priority() -> None:
    high = policy(
        task_id="high",
        priority=60,
        conditions=[TaskCard(id="c1", type="ev_connected")],
        actions=[TaskCard(id="a1", type="battery_max_charge_price", args={"ct": 20})],
    )
    low = policy(
        task_id="low",
        priority=40,
        conditions=[TaskCard(id="c1", type="ev_connected")],
        actions=[TaskCard(id="a1", type="battery_max_charge_price", args={"ct": 10})],
    )
    step = TaskStateStore().step([high, low], make_context(ev=EvState(connected=True)), LIMITS, TZ)
    assert step.planner.battery_max_charge_price_eur_kwh == pytest.approx(0.20)
    assert step.trace("low").overruled


def test_reserve_until_moves_to_next_day() -> None:
    task = policy(
        conditions=[TaskCard(id="c1", type="battery_soc_below", args={"pct": 50})],
        actions=[TaskCard(id="a1", type="battery_reserve_until", args={"pct": 30, "time": "09:00"})],
    )
    battery = BatteryState(soc_pct=20.0)
    step = TaskStateStore().step([task], make_context(battery=battery), LIMITS, TZ)
    assert step.planner.battery_reserve_pct == pytest.approx(30.0)
    until = step.planner.battery_reserve_until
    assert until is not None
    assert until.astimezone(TZ).date() == (NOW + timedelta(days=1)).astimezone(TZ).date()


def test_disabled_policy_releases_immediately() -> None:
    task = policy(
        conditions=[TaskCard(id="c1", type="ev_connected")],
        actions=[TaskCard(id="a1", type="ev_pause")],
    )
    store = TaskStateStore()
    ev = EvState(connected=True)
    assert store.step([task], make_context(ev=ev), LIMITS, TZ).overrides.ev_pause is True
    task.enabled = False
    assert store.step([task], make_context(ev=ev), LIMITS, TZ).overrides.ev_pause is False


def test_event_requires_conditions_true() -> None:
    task = event_task(conditions=[TaskCard(id="c1", type="ev_connected")])
    store = TaskStateStore()
    assert not store.step([task], make_context(prices_ct=[10]), LIMITS, TZ).events
    fired = store.step([task], make_context(prices_ct=[20]), LIMITS, TZ)
    assert not fired.events
    assert any("onbekend" in failure for failure in fired.traces[0].failed)


def test_explain_task_reports_conditions_and_actions() -> None:
    task = policy(
        conditions=[TaskCard(id="c1", type="price_is_above", args={"ct": 22})],
        actions=[TaskCard(id="a1", type="ev_pause")],
    )
    explanation = explain_task(task, make_context(prices_ct=[30]))
    assert explanation["matched"] is True
    assert explanation["conditions"][0]["result"] is True
    assert "EV pauzeren" in explanation["actions"]


# ---------------------------------------------------------------------------
# Kleine pure hulpfuncties
# ---------------------------------------------------------------------------


def test_edge_helpers() -> None:
    assert rising_edge(False, True) is True
    assert rising_edge(True, True) is False
    assert rising_edge(None, True) is False
    assert falling_edge(True, False) is True
    assert changed_edge("a", "b") is True
    assert changed_edge(None, "b") is False


def test_trigger_signal_for_plan_and_dlb() -> None:
    plan = Plan(
        plan_id="p",
        horizon_start=NOW,
        horizon_end=NOW + timedelta(hours=1),
        feasible=False,
        slots=[PlanSlot(start=NOW, end=NOW + timedelta(minutes=15))],
    )
    ctx = make_context(plan=plan, safety=SafetyStatus(dlb_active=True))
    assert trigger_signal(TaskCard(id="t", type="plan_infeasible"), ctx) is True
    assert trigger_signal(TaskCard(id="t", type="dlb_active"), ctx) is True
    assert trigger_signal(TaskCard(id="t", type="new_plan"), ctx) == "p"


def test_grid_dlb_and_emergency_conditions() -> None:
    dlb_ctx = make_context(safety=SafetyStatus(dlb_active=True, emergency_active=False))
    assert evaluate_condition(TaskCard(id="c", type="grid_dlb_active"), dlb_ctx) is True
    assert evaluate_condition(TaskCard(id="c", type="grid_emergency_active"), dlb_ctx) is False

    emergency_ctx = make_context(safety=SafetyStatus(dlb_active=True, emergency_active=True))
    assert evaluate_condition(TaskCard(id="c", type="grid_dlb_active"), emergency_ctx) is True
    assert evaluate_condition(TaskCard(id="c", type="grid_emergency_active"), emergency_ctx) is True

    idle_ctx = make_context(safety=SafetyStatus(dlb_active=False, emergency_active=False))
    assert evaluate_condition(TaskCard(id="c", type="grid_dlb_active"), idle_ctx) is False
    assert evaluate_condition(TaskCard(id="c", type="grid_emergency_active"), idle_ctx) is False


def test_emergency_condition_only_holds_plug_during_nood() -> None:
    task = policy(
        task_id="nood",
        conditions=[TaskCard(id="c1", type="grid_emergency_active")],
        actions=[TaskCard(id="a1", type="plug_hold", args={"asset": "plug1", "on": "off"})],
    )
    store = TaskStateStore()
    normal = make_context(safety=SafetyStatus(dlb_active=True, emergency_active=False))
    assert store.step([task], normal, LIMITS, TZ).overrides.plug_holds == {}

    emergency = make_context(
        now=NOW + timedelta(seconds=10),
        safety=SafetyStatus(dlb_active=True, emergency_active=True),
    )
    assert store.step([task], emergency, LIMITS, TZ).overrides.plug_holds == {"plug1": False}

    recovered = make_context(
        now=NOW + timedelta(seconds=20),
        safety=SafetyStatus(dlb_active=False, emergency_active=False),
    )
    assert store.step([task], recovered, LIMITS, TZ).overrides.plug_holds == {}


def test_task_capabilities_and_availability() -> None:
    from hems.core.tasks.cards import is_available
    from hems.core.tasks.evaluator import task_capabilities

    caps = task_capabilities([], ev=False, battery=False, heat_pump=False)
    assert caps.ev is False
    assert caps.battery is False
    assert get_card("ev_pause") is not None
    assert get_card("bestaat_niet") is None
    hp_asset = AssetConfig(
        id="heat_pump",
        name="WP",
        kind=AssetKind.HEAT_PUMP,
        adapter="ha",
        capabilities=[Capability.SET_ON_OFF],
    )
    hp_caps = task_capabilities([hp_asset], ev=False, battery=False, heat_pump=True)
    assert hp_caps.heat_pump_control is True
    assert is_available(get_card("hp_set_on"), hp_caps) is True
    read_only_hp = hp_asset.model_copy(update={"capabilities": [Capability.MEASURE_POWER]})
    read_only_caps = task_capabilities([read_only_hp], ev=False, battery=False, heat_pump=True)
    assert read_only_caps.heat_pump_control is False
    assert is_available(get_card("hp_set_on"), read_only_caps) is False
