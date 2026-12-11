"""Tests voor het graafmodel en de Yep/Nope/Error-uitvoering."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from hems.core.domain import HouseState, PriceSeries, PriceSlot, SafetyStatus
from hems.core.tasks import (
    Port,
    Task,
    TaskEdge,
    TaskKind,
    TaskLimits,
    TaskNode,
    TaskStateStore,
    explain_task,
    validate_task,
)
from hems.core.tasks.context import build_context
from hems.core.timeutil import UTC

TZ = ZoneInfo("Europe/Amsterdam")
NOW = datetime(2026, 6, 15, 10, 0, tzinfo=UTC)
LIMITS = TaskLimits(ev_min_current_a=6.0, ev_max_current_a=16.0)


def context(price_ct: float | None = 30.0, ev_connected: bool = True):
    slots = (
        [
            PriceSlot(
                start=NOW,
                end=NOW + timedelta(minutes=15),
                import_eur_kwh=price_ct / 100.0,
                export_eur_kwh=0.05,
            )
        ]
        if price_ct is not None
        else []
    )
    from hems.core.domain import EvState

    return build_context(
        now=NOW,
        tz=TZ,
        house=HouseState(now=NOW, ev=EvState(connected=ev_connected)),
        plan=None,
        prices=PriceSeries(slots=slots),
        safety=SafetyStatus(),
        ev_mode="fast",
        fuse_a=25.0,
        grid_phases=3,
    )


def node(node_id: str, node_type: str, **kwargs) -> dict:
    return {"id": node_id, "type": node_type, "args": {}, "x": 0.0, "y": 0.0, **kwargs}


def edge(source: str, port: str, target: str) -> dict:
    return {"source": source, "port": port, "target": target}


def make_task(kind: TaskKind, nodes: list[dict], edges: list[dict], **kwargs) -> Task:
    return Task(
        id=kwargs.pop("id", "graph"),
        name=kwargs.pop("name", "Graph"),
        kind=kind,
        nodes=[TaskNode(**item) for item in nodes],
        edges=[TaskEdge(**item) for item in edges],
        **kwargs,
    )


def branched_policy() -> Task:
    return make_task(
        TaskKind.POLICY,
        [
            node("c1", "price_is_above", args={"ct": 22}),
            node("a_true", "ev_pause"),
            node("a_false", "ev_set_current", args={"a": 10}),
            node("a_error", "battery_hold"),
        ],
        [
            edge("c1", "true", "a_true"),
            edge("c1", "false", "a_false"),
            edge("c1", "error", "a_error"),
        ],
    )


def test_branch_true_takes_yep_only() -> None:
    step = TaskStateStore().step([branched_policy()], context(price_ct=30), LIMITS, TZ)
    assert step.overrides.ev_pause is True
    assert step.overrides.ev_max_current_a is None
    assert step.overrides.battery_mode is None
    trace = step.trace("graph")
    assert trace.matched is True
    assert trace.path[0]["port"] == "true"


def test_branch_false_takes_nope_only() -> None:
    step = TaskStateStore().step([branched_policy()], context(price_ct=10), LIMITS, TZ)
    assert step.overrides.ev_pause is False
    assert step.overrides.ev_max_current_a == pytest.approx(10.0)
    assert step.overrides.battery_mode is None
    assert step.trace("graph").path[0]["port"] == "false"


def test_branch_unknown_takes_error_only() -> None:
    step = TaskStateStore().step([branched_policy()], context(price_ct=None), LIMITS, TZ)
    assert step.overrides.ev_pause is False
    assert step.overrides.ev_max_current_a is None
    assert step.overrides.battery_mode == "hold"
    trace = step.trace("graph")
    assert trace.unknown is True
    assert trace.path[0]["port"] == "error"


def test_missing_error_branch_stops_safely() -> None:
    task = make_task(
        TaskKind.POLICY,
        [
            node("c1", "price_is_above", args={"ct": 22}),
            node("a_true", "ev_pause"),
        ],
        [edge("c1", "true", "a_true")],
    )
    step = TaskStateStore().step([task], context(price_ct=None), LIMITS, TZ)
    assert step.overrides.ev_pause is False
    trace = step.trace("graph")
    assert trace.matched is None
    assert trace.unknown is True
    assert any("onbekend" in failure for failure in trace.failed)


def test_action_chain_applies_all_actions() -> None:
    task = make_task(
        TaskKind.POLICY,
        [
            node("c1", "ev_connected"),
            node("a1", "ev_set_current", args={"a": 8}),
            node("a2", "battery_no_discharge"),
        ],
        [edge("c1", "true", "a1"), edge("a1", "next", "a2")],
    )
    step = TaskStateStore().step([task], context(), LIMITS, TZ)
    assert step.overrides.ev_max_current_a == pytest.approx(8.0)
    assert step.overrides.battery_block_discharge is True
    assert step.trace("graph").applied == ["EV-stroom ≤ 8 A", "accu mag niet ontladen"]


def test_event_branching_runs_reached_action() -> None:
    task = make_task(
        TaskKind.EVENT,
        [
            node("t1", "price_above", args={"ct": 15}),
            node("c1", "price_is_above", args={"ct": 25}),
            node("a_high", "notify", args={"message": "duur", "level": "info"}),
            node("a_low", "notify", args={"message": "normaal", "level": "info"}),
        ],
        [
            edge("t1", "next", "c1"),
            edge("c1", "true", "a_high"),
            edge("c1", "false", "a_low"),
        ],
    )
    store = TaskStateStore()
    assert not store.step([task], context(price_ct=10), LIMITS, TZ).events
    fired = store.step([task], context(price_ct=30), LIMITS, TZ)
    assert [event.card.args["message"] for event in fired.events] == ["duur"]
    assert fired.trace("graph").applied == ["melding sturen"]


def test_event_condition_false_takes_nope_branch() -> None:
    task = make_task(
        TaskKind.EVENT,
        [
            node("t1", "schedule_interval", args={"minutes": 15}),
            node("c1", "price_is_above", args={"ct": 25}),
            node("a_high", "notify", args={"message": "duur", "level": "info"}),
            node("a_low", "notify", args={"message": "normaal", "level": "info"}),
        ],
        [
            edge("t1", "next", "c1"),
            edge("c1", "true", "a_high"),
            edge("c1", "false", "a_low"),
        ],
    )
    store = TaskStateStore()
    assert not store.step([task], _ctx_at(NOW, 10), LIMITS, TZ).events  # initialisatie
    fired = store.step([task], _ctx_at(NOW + timedelta(minutes=15), 10), LIMITS, TZ)
    assert [event.card.args["message"] for event in fired.events] == ["normaal"]


def test_policy_multiple_roots_apply_all() -> None:
    task = make_task(
        TaskKind.POLICY,
        [
            node("a1", "ev_pause", x=0.0),
            node("a2", "battery_hold", x=0.0),
        ],
        [],
    )
    step = TaskStateStore().step([task], context(), LIMITS, TZ)
    assert step.overrides.ev_pause is True
    assert step.overrides.battery_mode == "hold"
    assert step.trace("graph").matched is True


def test_condition_negate_and_dwell_on_graph() -> None:
    task = make_task(
        TaskKind.POLICY,
        [
            node("c1", "price_is_above", args={"ct": 22}, negate=True, for_s=300),
            node("a1", "ev_pause"),
        ],
        [edge("c1", "true", "a1")],
    )
    store = TaskStateStore()
    first = store.step([task], _ctx_at(NOW, 10), LIMITS, TZ)
    assert first.overrides.ev_pause is False
    step = store.step([task], _ctx_at(NOW + timedelta(seconds=301), 10), LIMITS, TZ)
    assert step.overrides.ev_pause is True


def _ctx_at(now: datetime, price_ct: float):
    from hems.core.domain import EvState

    slot = PriceSlot(
        start=now,
        end=now + timedelta(minutes=15),
        import_eur_kwh=price_ct / 100.0,
        export_eur_kwh=0.05,
    )
    return build_context(
        now=now,
        tz=TZ,
        house=HouseState(now=now, ev=EvState(connected=True)),
        plan=None,
        prices=PriceSeries(slots=[slot]),
        safety=SafetyStatus(),
        ev_mode="fast",
        fuse_a=25.0,
        grid_phases=3,
    )


def test_positions_and_roundtrip() -> None:
    task = make_task(
        TaskKind.POLICY,
        [node("c1", "ev_connected", x=120.0, y=240.0), node("a1", "ev_pause", x=520.0, y=240.0)],
        [edge("c1", "true", "a1")],
    )
    dumped = task.model_dump(mode="json")
    restored = Task.model_validate(dumped)
    assert restored.nodes[0].x == pytest.approx(120.0)
    assert restored.nodes[0].y == pytest.approx(240.0)
    assert restored.edges[0].port is Port.TRUE


def test_migration_from_columns() -> None:
    task = Task.from_columns(
        id="oud",
        name="Oud",
        kind=TaskKind.EVENT,
        triggers=[{"id": "t1", "type": "price_above", "args": {"ct": 15}}],
        conditions=[{"id": "c1", "type": "ev_connected"}],
        actions=[{"id": "a1", "type": "notify", "args": {"message": "x"}}],
    )
    assert [item.id for item in task.nodes] == ["t1", "c1", "a1"]
    assert [(item.source, item.port.value, item.target) for item in task.edges] == [
        ("t1", "next", "c1"),
        ("c1", "true", "a1"),
    ]


def test_validation_rejects_cycle() -> None:
    with pytest.raises(ValidationError, match="niet bereikbaar"):
        make_task(
            TaskKind.POLICY,
            [node("c1", "ev_connected"), node("a1", "ev_pause")],
            [edge("c1", "true", "a1"), edge("a1", "next", "c1")],
        )


def test_validation_rejects_duplicate_incoming() -> None:
    with pytest.raises(ValidationError, match="één inkomende"):
        make_task(
            TaskKind.POLICY,
            [
                node("c1", "ev_connected"),
                node("c2", "ev_charging"),
                node("a1", "ev_pause"),
            ],
            [edge("c1", "true", "a1"), edge("c2", "true", "a1")],
        )


def test_validation_rejects_two_edges_from_same_port() -> None:
    with pytest.raises(ValidationError, match="één kaart"):
        make_task(
            TaskKind.POLICY,
            [
                node("c1", "ev_connected"),
                node("a1", "ev_pause"),
                node("a2", "battery_hold"),
            ],
            [edge("c1", "true", "a1"), edge("c1", "true", "a2")],
        )


def test_event_rejects_extra_root() -> None:
    with pytest.raises(ValidationError, match="losse kaarten"):
        make_task(
            TaskKind.EVENT,
            [
                node("t1", "price_above", args={"ct": 15}),
                node("a1", "notify", args={"message": "x"}),
                node("a2", "notify", args={"message": "y"}),
            ],
            [edge("t1", "next", "a1")],
        )


def test_validate_task_rejects_wrong_port() -> None:
    task = make_task(
        TaskKind.POLICY,
        [node("c1", "ev_connected"), node("a1", "ev_pause")],
        [edge("c1", "next", "a1")],
    )
    errors = validate_task(task, [])
    assert any("hoort bij En" in error for error in errors)


def test_explain_graph_reports_path() -> None:
    explanation = explain_task(branched_policy(), context(price_ct=10))
    assert explanation["matched"] is True
    assert explanation["nodes"][0]["port"] == "false"
    assert explanation["conditions"][0]["result"] is False
    assert "EV-stroom ≤ 10 A" in explanation["actions"]


def test_migration_accepts_both_graph_and_columns() -> None:
    task = make_task(
        TaskKind.POLICY,
        [node("c1", "ev_connected"), node("a1", "ev_pause")],
        [edge("c1", "true", "a1")],
    )
    data = task.model_dump(mode="json")
    data["triggers"] = []
    data["conditions"] = []
    data["actions"] = []
    restored = Task.model_validate(data)
    assert len(restored.nodes) == 2
    assert len(restored.edges) == 1


def test_positions_do_not_change_semantic_fingerprint() -> None:
    from hems.runtime.tasks_engine import _semantic_task

    task = make_task(
        TaskKind.POLICY,
        [node("c1", "ev_connected"), node("a1", "ev_pause")],
        [edge("c1", "true", "a1")],
    )
    moved = task.model_copy(deep=True)
    moved.nodes[0].x = 999.0
    moved.nodes[1].y = 888.0
    assert _semantic_task(task) == _semantic_task(moved)
