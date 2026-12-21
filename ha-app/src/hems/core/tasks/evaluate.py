"""Pure evaluatie van taalkaarten.

Geen I/O, geen tijd: alle tijd komt uit de context. Ontbrekende gegevens
leveren ``None`` (onbekend) en nooit ``False``; de aanroeper beslist wat dat
betekent.
"""

from __future__ import annotations

from typing import Any

from ..domain import PlanReason
from .cards import parse_task_time
from .context import TaskContext
from .models import TaskCard

_WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _text(card: TaskCard, key: str) -> str:
    value = card.args.get(key)
    return str(value) if value is not None else ""


def _price(ctx: TaskContext, kind: str) -> float | None:
    key = "price.now_export_ct" if kind == "export" else "price.now_import_ct"
    return _number(ctx.get(key))


def _compare(value: float | None, threshold: float | None, op: str) -> bool | None:
    if value is None or threshold is None:
        return None
    if op == "gt":
        return value > threshold
    if op == "gte":
        return value >= threshold
    if op == "lt":
        return value < threshold
    if op == "lte":
        return value <= threshold
    if op == "eq":
        return abs(value - threshold) < 1e-9
    if op == "ne":
        return abs(value - threshold) >= 1e-9
    return None


def _in_time_window(ctx: TaskContext, start: str, end: str, days: list[str] | None) -> bool | None:
    try:
        start_minute = parse_task_time(start)[0] * 60 + parse_task_time(start)[1]
        end_minute = parse_task_time(end)[0] * 60 + parse_task_time(end)[1]
    except ValueError:
        return None
    selected = days or list(_WEEKDAYS)
    if not isinstance(selected, list):
        return None
    day_name = _WEEKDAYS[ctx.local.weekday()]
    if day_name not in selected:
        return False
    current = ctx.local.hour * 60 + ctx.local.minute
    if start_minute == end_minute:
        return True
    if start_minute < end_minute:
        return start_minute <= current < end_minute
    return current >= start_minute or current < end_minute


def evaluate_condition(card: TaskCard, ctx: TaskContext) -> bool | None:
    """Evalueer één voorwaarde; ``None`` betekent onbekend."""
    kind = card.type
    if kind == "price_is_above":
        return _compare(_price(ctx, _text(card, "price_kind")), _number(card.args.get("ct")), "gt")
    if kind == "price_is_below":
        return _compare(_price(ctx, _text(card, "price_kind")), _number(card.args.get("ct")), "lt")
    if kind == "price_level_is":
        level = ctx.get("price.level")
        return None if level is None else str(level) == _text(card, "level")
    if kind == "time_window":
        days = card.args.get("days")
        return _in_time_window(
            ctx,
            _text(card, "start"),
            _text(card, "end"),
            days if isinstance(days, list) else None,
        )
    if kind == "ev_connected":
        return _bool(ctx.get("ev.connected"))
    if kind == "ev_charging":
        return _bool(ctx.get("ev.charging"))
    if kind == "ev_mode_is":
        mode = ctx.get("ev.mode")
        return None if mode is None else str(mode) == _text(card, "mode")
    if kind == "ev_soc_above":
        return _compare(_number(ctx.get("ev.soc_pct")), _number(card.args.get("pct")), "gt")
    if kind == "ev_soc_below":
        return _compare(_number(ctx.get("ev.soc_pct")), _number(card.args.get("pct")), "lt")
    if kind == "battery_soc_above":
        return _compare(_number(ctx.get("battery.soc_pct")), _number(card.args.get("pct")), "gt")
    if kind == "battery_soc_below":
        return _compare(_number(ctx.get("battery.soc_pct")), _number(card.args.get("pct")), "lt")
    if kind == "battery_reserve_reached":
        return _bool(ctx.get("battery.reserve_reached"))
    if kind == "grid_phase_current_above":
        return _compare(_number(ctx.get("grid.max_phase_a")), _number(card.args.get("a")), "gt")
    if kind == "grid_dlb_active":
        return _bool(ctx.get("grid.dlb_active"))
    if kind == "grid_emergency_active":
        return _bool(ctx.get("grid.emergency_active"))
    if kind == "grid_headroom_below":
        return _compare(_number(ctx.get("grid.headroom_a")), _number(card.args.get("a")), "lt")
    if kind == "pv_above":
        return _compare(_number(ctx.get("house.pv_w")), _number(card.args.get("w")), "gt")
    if kind == "plan_says":
        return _plan_says(ctx, _text(card, "state"))
    if kind == "asset_online":
        state = ctx.asset(_text(card, "asset"))
        return None if state is None else bool(state.online)
    if kind == "asset_power_above":
        state = ctx.asset(_text(card, "asset"))
        if state is None:
            return None
        return _compare(_number(state.power_w), _number(card.args.get("w")), "gt")
    if kind == "charging_active":
        return _charging_active(ctx, _text(card, "mode"))
    return None


def _charging_active(ctx: TaskContext, mode: str) -> bool | None:
    """Laadmoment-actief: EV/accu in drie-waardenlogica (onbekend blokkeert)."""
    ev = _bool(ctx.get("ev.charging"))
    battery = _bool(ctx.get("battery.charging"))
    if mode == "ev":
        return ev
    if mode == "battery":
        return battery
    if mode == "either":
        if ev is True or battery is True:
            return True
        if ev is None or battery is None:
            return None
        return False
    if mode == "both":
        if ev is False or battery is False:
            return False
        if ev is None or battery is None:
            return None
        return True
    return None


def _bool(value: Any) -> bool | None:
    return None if value is None else bool(value)


def _plan_says(ctx: TaskContext, state: str) -> bool | None:
    available = ctx.get("plan.available")
    if not available:
        return None
    if state == "ev_charge":
        return _compare(_number(ctx.get("plan.ev_current_a")), 0.1, "gt")
    if state == "ev_idle":
        return _compare(_number(ctx.get("plan.ev_current_a")), 0.1, "lte")
    if state == "battery_charge":
        return _compare(_number(ctx.get("plan.battery_w")), 50.0, "gt")
    if state == "battery_discharge":
        return _compare(_number(ctx.get("plan.battery_w")), -50.0, "lt")
    if state == "curtail":
        return _compare(_number(ctx.get("plan.curtail_w")), 1.0, "gt")
    return None


# ---------------------------------------------------------------------------
# Triggers (gebeurtenissen)
# ---------------------------------------------------------------------------


def trigger_signal(card: TaskCard, ctx: TaskContext) -> Any:
    """Bepaal de waarneembare signaalwaarde van een trigger.

    De aanroeper vergelijkt deze waarde met de vorige om een rand te detecteren.
    """
    kind = card.type
    if kind == "price_above":
        return _compare(_price(ctx, _text(card, "price_kind")), _number(card.args.get("ct")), "gt")
    if kind == "price_below":
        return _compare(_price(ctx, _text(card, "price_kind")), _number(card.args.get("ct")), "lt")
    if kind == "price_negative":
        return _bool(ctx.get("price.negative"))
    if kind == "price_level_changed":
        return ctx.get("price.level")
    if kind == "cheapest_quarter_start":
        return _bool(ctx.get("price.is_cheapest_quarter"))
    if kind == "ev_connected":
        return _bool(ctx.get("ev.connected"))
    if kind == "ev_disconnected":
        return _bool(ctx.get("ev.connected"))
    if kind == "ev_charging_started":
        return _bool(ctx.get("ev.charging"))
    if kind == "ev_charging_stopped":
        return _bool(ctx.get("ev.charging"))
    if kind == "battery_soc_above":
        return _compare(_number(ctx.get("battery.soc_pct")), _number(card.args.get("pct")), "gt")
    if kind == "battery_soc_below":
        return _compare(_number(ctx.get("battery.soc_pct")), _number(card.args.get("pct")), "lt")
    if kind == "grid_import_above":
        return _compare(_number(ctx.get("grid.import_w")), _number(card.args.get("w")), "gt")
    if kind == "pv_above":
        return _compare(_number(ctx.get("house.pv_w")), _number(card.args.get("w")), "gt")
    if kind == "new_plan":
        return ctx.get("plan.id")
    if kind == "plan_infeasible":
        feasible = ctx.get("plan.feasible")
        return None if feasible is None else not bool(feasible)
    if kind == "dlb_active":
        return _bool(ctx.get("grid.dlb_active"))
    return None


def rising_edge(previous: Any, current: Any) -> bool:
    """Detecteer een opgaande rand; de eerste waarneming vuurt nooit."""
    if previous is None or current is None:
        return False
    return not bool(previous) and bool(current)


def falling_edge(previous: Any, current: Any) -> bool:
    if previous is None or current is None:
        return False
    return bool(previous) and not bool(current)


def changed_edge(previous: Any, current: Any) -> bool:
    if previous is None or current is None:
        return False
    return previous != current


def plan_reason_label(reason: str | None) -> str:
    if reason is None:
        return "onbekend"
    try:
        return PlanReason(reason).value
    except ValueError:
        return str(reason)


def trigger_description(card: TaskCard) -> str:
    """Korte Nederlandse omschrijving voor de trace."""
    if card.type == "schedule_daily":
        return f"elke dag om {_text(card, 'time')}"
    if card.type == "schedule_interval":
        return f"elke {card.args.get('minutes', '?')} minuten"
    return card.type


__all__ = [
    "changed_edge",
    "evaluate_condition",
    "falling_edge",
    "plan_reason_label",
    "rising_edge",
    "trigger_description",
    "trigger_signal",
]
