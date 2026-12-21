"""Evaluatie en omzetting van taken naar besturing.

Deze module is de kern van de takenfunctie. Zij is deterministisch en doet geen
I/O: de runtime levert een :class:`TaskContext`, krijgt een :class:`TaskStep`
terug en past die toe.

Belangrijke regels:

* Een beleidstaak wordt elke ronde opnieuw geëvalueerd; vervalt de voorwaarde,
  dan vervalt de actie automatisch.
* Grenzen (stroom, prijs, vermogen) stapelen: de strengste wint.
* Tegenstrijdige standen (hold versus setpoint, aan versus uit) worden door
  prioriteit beslist; de verliezer staat als "overruled" in de trace.
* Ontbrekende data blokkeert een actie; er wordt nooit op een aanname
  ingegrepen.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from ..domain import AssetConfig, AssetKind, Capability
from ..timeutil import UTC
from .cards import TaskCapabilities, get_card, parse_task_time
from .context import TaskContext
from .evaluate import (
    changed_edge,
    evaluate_condition,
    falling_edge,
    rising_edge,
    trigger_signal,
)
from .models import CardEffect, Port, Task, TaskCard, TaskKind, TaskNode

#: Laadmoment-actief blijft minimaal deze tijd actief nadat de meting wegvalt.
#: Zo veroorzaken korte dips in batterijvermogen of EV-status geen aan/uit-fladdering.
CHARGING_RELEASE_GRACE_S = 120.0


@dataclass(slots=True)
class TaskLimits:
    """Harde grenzen waarbinnen taken mogen sturen."""

    ev_min_current_a: float = 6.0
    ev_max_current_a: float = 16.0
    battery_max_charge_w: float = 5000.0
    battery_max_discharge_w: float = 5000.0


@dataclass(slots=True)
class TaskOverrides:
    """Aangehouden besturing die de engine moet respecteren."""

    ev_max_current_a: float | None = None
    ev_pause: bool = False
    battery_mode: Literal["hold", "setpoint"] | None = None
    battery_power_w: float | None = None
    battery_block_discharge: bool = False
    hp_on: bool | None = None
    #: Aangehouden stekkerstanden: asset_id -> aan (True) / uit (False).
    plug_holds: dict[str, bool] = field(default_factory=dict)
    sources: dict[str, list[str]] = field(default_factory=dict)

    @property
    def active(self) -> bool:
        return bool(
            self.ev_max_current_a is not None
            or self.ev_pause
            or self.battery_mode is not None
            or self.battery_block_discharge
            or self.hp_on is not None
            or self.plug_holds
        )

    def signature(self) -> tuple[Any, ...]:
        """Stabiele sleutel om wijzigingen te detecteren."""
        return (
            self.ev_max_current_a,
            self.ev_pause,
            self.battery_mode,
            self.battery_power_w,
            self.battery_block_discharge,
            self.hp_on,
            tuple(sorted(self.plug_holds.items())),
        )


@dataclass(slots=True)
class PlannerIntents:
    """Randvoorwaarden voor de volgende planner-solve."""

    ev_battery_support: bool | None = None
    battery_grid_charge: bool | None = None
    battery_max_charge_price_eur_kwh: float | None = None
    battery_reserve_pct: float | None = None
    battery_reserve_until: datetime | None = None
    sources: dict[str, list[str]] = field(default_factory=dict)

    @property
    def active(self) -> bool:
        return bool(
            self.ev_battery_support is not None
            or self.battery_grid_charge is not None
            or self.battery_max_charge_price_eur_kwh is not None
            or self.battery_reserve_pct is not None
        )

    def signature(self) -> tuple[Any, ...]:
        return (
            self.ev_battery_support,
            self.battery_grid_charge,
            self.battery_max_charge_price_eur_kwh,
            self.battery_reserve_pct,
            self.battery_reserve_until,
        )


@dataclass(slots=True)
class TaskEvent:
    """Eenmalige actie die de runtime direct uitvoert."""

    task_id: str
    task_name: str
    card: TaskCard


@dataclass(slots=True)
class TaskTrace:
    task_id: str
    name: str
    kind: TaskKind
    matched: bool | None = None
    trigger: str = ""
    fired: bool = False
    failed: list[str] = field(default_factory=list)
    applied: list[str] = field(default_factory=list)
    overruled: list[str] = field(default_factory=list)
    path: list[dict[str, Any]] = field(default_factory=list)
    reached_action: bool = False
    unknown: bool = False
    error: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "name": self.name,
            "kind": self.kind.value,
            "matched": self.matched,
            "trigger": self.trigger,
            "fired": self.fired,
            "failed": list(self.failed),
            "applied": list(self.applied),
            "overruled": list(self.overruled),
            "path": list(self.path),
            "reached_action": self.reached_action,
            "unknown": self.unknown,
            "error": self.error,
        }


@dataclass(slots=True)
class TaskStep:
    overrides: TaskOverrides = field(default_factory=TaskOverrides)
    planner: PlannerIntents = field(default_factory=PlannerIntents)
    events: list[TaskEvent] = field(default_factory=list)
    traces: list[TaskTrace] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    at: datetime | None = None

    @property
    def active_tasks(self) -> list[str]:
        return [trace.task_id for trace in self.traces if trace.matched is True]

    def trace(self, task_id: str) -> TaskTrace | None:
        return next((trace for trace in self.traces if trace.task_id == task_id), None)


@dataclass(slots=True)
class _TriggerState:
    initialized: bool = False
    signal: Any = None
    last_interval: int | None = None
    fired_on: date | None = None


def _num(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _arg_text(card: TaskCard, key: str) -> str:
    value = card.args.get(key)
    return str(value) if value is not None else ""


def describe_action(card: TaskCard) -> str:
    """Korte Nederlandse omschrijving van een actie voor de trace."""
    kind = card.type
    if kind == "ev_set_current":
        return f"EV-stroom ≤ {_num(card.args.get('a')) or 0:g} A"
    if kind == "ev_pause":
        return "EV pauzeren"
    if kind == "battery_hold":
        return "accu op 0 W"
    if kind == "battery_set_power":
        return f"accu naar {_num(card.args.get('w')) or 0:g} W"
    if kind == "battery_no_discharge":
        return "accu mag niet ontladen"
    if kind == "hp_set_on":
        return f"warmtepomp {_arg_text(card, 'on')}"
    if kind == "ev_battery_support":
        allowed = _arg_text(card, "allowed") == "yes"
        return "accu mag auto ondersteunen" if allowed else "accu mag auto niet ondersteunen"
    if kind == "battery_grid_charge":
        allowed = _arg_text(card, "allowed") == "yes"
        return "netladen accu toe" if allowed else "netladen accu uit"
    if kind == "battery_max_charge_price":
        return f"max. acculaadprijs {_num(card.args.get('ct')) or 0:g} ct/kWh"
    if kind == "battery_reserve_until":
        return f"accu ≥ {_num(card.args.get('pct')) or 0:g}% tot {_arg_text(card, 'time')}"
    if kind == "notify":
        return "melding sturen"
    if kind == "plug_set_on":
        return f"stekker {_arg_text(card, 'on')}"
    if kind == "plug_hold":
        return f"apparaat {_arg_text(card, 'on')} houden"
    if kind == "asset_set_power":
        return f"apparaat naar {_num(card.args.get('w')) or 0:g} W"
    return kind


def describe_condition(card: TaskCard) -> str:
    spec = get_card(card.type)
    label = spec.label if spec is not None else card.type
    detail = ""
    if card.type in ("price_is_above", "price_is_below"):
        detail = f"{_num(card.args.get('ct')) or 0:g} ct"
    elif card.type in ("battery_soc_above", "battery_soc_below", "ev_soc_above", "ev_soc_below"):
        detail = f"{_num(card.args.get('pct')) or 0:g}%"
    elif card.type == "time_window":
        detail = f"{_arg_text(card, 'start')}-{_arg_text(card, 'end')}"
    elif card.type == "charging_active":
        modes = {"ev": "EV", "battery": "accu", "either": "EV of accu", "both": "EV én accu"}
        detail = modes.get(_arg_text(card, "mode"), _arg_text(card, "mode"))
    text = f"{label.lower()}{f' ({detail})' if detail else ''}"
    return f"niet ({text})" if card.negate else text


class TaskStateStore:
    """Houdt de minimale toestand bij die nodig is voor randen en dwell."""

    def __init__(self) -> None:
        self._triggers: dict[tuple[str, str], _TriggerState] = {}
        self._condition_since: dict[tuple[str, str], datetime] = {}
        self._condition_latched: set[tuple[str, str]] = set()
        self._condition_release_since: dict[tuple[str, str], datetime] = {}
        self._last_run: dict[str, datetime] = {}

    def reset(self) -> None:
        self._triggers.clear()
        self._condition_since.clear()
        self._condition_latched.clear()
        self._condition_release_since.clear()
        self._last_run.clear()

    def forget(self, task_id: str) -> None:
        for key in [key for key in self._triggers if key[0] == task_id]:
            self._triggers.pop(key, None)
        for key in [key for key in self._condition_since if key[0] == task_id]:
            self._condition_since.pop(key, None)
        for key in [key for key in self._condition_latched if key[0] == task_id]:
            self._condition_latched.discard(key)
        for key in [key for key in self._condition_release_since if key[0] == task_id]:
            self._condition_release_since.pop(key, None)
        self._last_run.pop(task_id, None)

    def step(
        self,
        tasks: list[Task],
        ctx: TaskContext,
        limits: TaskLimits,
        tz: ZoneInfo,
    ) -> TaskStep:
        step = TaskStep(at=ctx.now)
        ordered = sorted(
            (task for task in tasks if task.enabled),
            key=lambda task: (-task.priority, task.id),
        )
        for task in ordered:
            try:
                self._run_task(task, ctx, limits, tz, step)
            except Exception as exc:  # een kapotte taak mag de rest niet stoppen
                step.traces.append(
                    TaskTrace(
                        task_id=task.id,
                        name=task.name,
                        kind=task.kind,
                        error=f"{type(exc).__name__}: {exc}",
                    )
                )
                step.warnings.append(f"Taak {task.name!r} kon niet worden geëvalueerd: {exc}")
        step.traces.sort(key=lambda trace: trace.name.lower())
        return step

    # -- per taak ---------------------------------------------------------

    def _run_task(
        self,
        task: Task,
        ctx: TaskContext,
        limits: TaskLimits,
        tz: ZoneInfo,
        step: TaskStep,
    ) -> None:
        trace = TaskTrace(task_id=task.id, name=task.name, kind=task.kind)
        if task.kind is TaskKind.EVENT:
            trigger = task.trigger_node()
            if trigger is None:
                trace.error = "geen 'Als'-kaart"
                step.traces.append(trace)
                return
            fired, trigger_text = self._trigger(task, trigger, ctx, tz)
            trace.trigger = trigger_text
            trace.fired = fired
            if not fired:
                step.traces.append(trace)
                return
            last = self._last_run.get(task.id)
            if last is not None and (ctx.now - last).total_seconds() < task.cooldown_s:
                trace.fired = False
                trace.failed.append("cooldown actief")
                step.traces.append(trace)
                return
            self._walk(task, trigger, ctx, limits, trace, step)
            trace.matched = True if trace.reached_action else (None if trace.unknown else False)
            if trace.reached_action:
                self._last_run[task.id] = ctx.now
            step.traces.append(trace)
            return

        for root in task.roots:
            self._walk(task, root, ctx, limits, trace, step)
        trace.matched = True if trace.reached_action else (None if trace.unknown else False)
        step.traces.append(trace)

    # -- grafiek ------------------------------------------------------------

    def _walk(
        self,
        task: Task,
        start: TaskNode,
        ctx: TaskContext,
        limits: TaskLimits,
        trace: TaskTrace,
        step: TaskStep,
    ) -> None:
        """Loop de graaf af vanaf één startpunt en voer bereikte acties uit."""
        node: TaskNode | None = start
        visited: set[str] = set()
        while node is not None and node.id not in visited:
            visited.add(node.id)
            spec = get_card(node.type)
            role = spec.kind.value if spec is not None else "unknown"
            label = spec.label if spec is not None else node.type
            if role == "trigger":
                trace.path.append(
                    {"node_id": node.id, "type": node.type, "label": label, "role": "trigger"}
                )
                node = task.outgoing(node.id, Port.NEXT)
                continue
            if role == "condition":
                result = self._evaluate_condition(task, node, ctx)
                port = Port.TRUE if result is True else Port.FALSE if result is False else Port.ERROR
                trace.path.append(
                    {
                        "node_id": node.id,
                        "type": node.type,
                        "label": describe_condition(node),
                        "role": "condition",
                        "result": result,
                        "port": port.value,
                    }
                )
                target = task.outgoing(node.id, port)
                if result is None:
                    trace.unknown = True
                if target is None:
                    if result is False:
                        trace.failed.append(f"niet waar: {describe_condition(node)}")
                    elif result is None:
                        trace.failed.append(f"onbekend: {describe_condition(node)}")
                node = target
                continue
            if role == "action":
                trace.reached_action = True
                trace.path.append(
                    {
                        "node_id": node.id,
                        "type": node.type,
                        "label": label,
                        "role": "action",
                    }
                )
                if task.kind is TaskKind.EVENT:
                    if spec is not None and spec.effect is CardEffect.EVENT:
                        step.events.append(TaskEvent(task.id, task.name, node))
                        trace.applied.append(describe_action(node))
                    else:
                        trace.failed.append(f"actie {node.type!r} hoort niet in een gebeurtenistaak")
                elif spec is not None and spec.effect is CardEffect.SUSTAINED:
                    self._apply_sustained(task, node, trace, step.overrides, limits)
                elif spec is not None and spec.effect is CardEffect.PLANNER:
                    self._apply_planner(task, node, trace, step.planner, ctx)
                else:
                    trace.failed.append(f"actie {node.type!r} hoort niet in een beleidstaak")
                node = task.outgoing(node.id, Port.NEXT)
                continue
            trace.failed.append(f"onbekende kaart {node.type!r}")
            node = None

    def _evaluate_condition(self, task: Task, node: TaskNode, ctx: TaskContext) -> bool | None:
        raw = evaluate_condition(node, ctx)
        if node.negate and raw is not None:
            raw = not raw
        key = (task.id, node.id)
        dwell = max(0.0, float(node.for_s or 0.0))
        grace = CHARGING_RELEASE_GRACE_S if node.type == "charging_active" else 0.0
        if raw is True:
            self._condition_release_since.pop(key, None)
            since = self._condition_since.get(key)
            if since is None:
                since = ctx.now
                self._condition_since[key] = since
            elapsed = max(0.0, (ctx.now - since).total_seconds())
            if elapsed + 1e-6 >= dwell:
                self._condition_latched.add(key)
                return True
            return False
        if grace > 0.0 and key in self._condition_latched:
            # Houd een actieve voorwaarde vast bij een korte dip of ontbrekende
            # meting. Na de grace-periode vervalt hij alsnog (of blijft onbekend).
            release_since = self._condition_release_since.get(key)
            if release_since is None:
                release_since = ctx.now
                self._condition_release_since[key] = release_since
            if (ctx.now - release_since).total_seconds() + 1e-6 < grace:
                return True
            self._condition_latched.discard(key)
            self._condition_release_since.pop(key, None)
            self._condition_since.pop(key, None)
            return raw
        self._condition_since.pop(key, None)
        self._condition_release_since.pop(key, None)
        return raw

    # -- triggers -----------------------------------------------------------

    def _trigger(self, task: Task, node: TaskNode, ctx: TaskContext, tz: ZoneInfo) -> tuple[bool, str]:
        state = self._triggers.setdefault((task.id, node.id), _TriggerState())
        if node.type == "schedule_daily":
            return self._schedule_daily(node, ctx, state)
        if node.type == "schedule_interval":
            return self._schedule_interval(node, ctx, state)
        current = trigger_signal(node, ctx)
        previous = state.signal
        fired = False
        if state.initialized:
            if node.type in ("ev_disconnected", "ev_charging_stopped"):
                fired = falling_edge(previous, current)
            elif node.type in ("new_plan", "price_level_changed"):
                fired = changed_edge(previous, current)
                if node.type == "price_level_changed":
                    target = _arg_text(node, "level")
                    fired = fired and (target == "any" or current == target)
            else:
                fired = rising_edge(previous, current)
        state.signal = current
        state.initialized = True
        return fired, _trigger_text(node)

    @staticmethod
    def _schedule_daily(card: TaskCard, ctx: TaskContext, state: _TriggerState) -> tuple[bool, str]:
        try:
            hour, minute = parse_task_time(_arg_text(card, "time"))
        except ValueError:
            return False, "ongeldige tijd"
        target = ctx.local.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if state.fired_on is None:
            # Na een herstart dezelfde dag niet opnieuw vuren.
            state.fired_on = ctx.local.date() if ctx.local >= target else ctx.local.date() - timedelta(days=1)
        if ctx.local >= target and state.fired_on < ctx.local.date():
            state.fired_on = ctx.local.date()
            return True, f"elke dag om {_arg_text(card, 'time')}"
        return False, f"elke dag om {_arg_text(card, 'time')}"

    @staticmethod
    def _schedule_interval(card: TaskCard, ctx: TaskContext, state: _TriggerState) -> tuple[bool, str]:
        minutes = max(1, int(_num(card.args.get("minutes")) or 15))
        interval = minutes * 60
        slot = int(ctx.now.timestamp() // interval)
        if state.last_interval is None:
            state.last_interval = slot
            return False, f"elke {minutes} minuten"
        if slot != state.last_interval:
            state.last_interval = slot
            return True, f"elke {minutes} minuten"
        return False, f"elke {minutes} minuten"

    # -- acties -------------------------------------------------------------

    def _apply_sustained(
        self,
        task: Task,
        card: TaskCard,
        trace: TaskTrace,
        overrides: TaskOverrides,
        limits: TaskLimits,
    ) -> None:
        kind = card.type
        if kind == "ev_set_current":
            value = _num(card.args.get("a"))
            if value is None:
                trace.failed.append("EV-stroom ontbreekt")
                return
            value = min(max(0.0, value), max(0.0, limits.ev_max_current_a))
            if 0.0 < value < limits.ev_min_current_a:
                value = limits.ev_min_current_a
            if overrides.ev_max_current_a is None or value < overrides.ev_max_current_a:
                overrides.ev_max_current_a = value
            overrides.sources.setdefault("ev_max_current_a", []).append(task.name)
            trace.applied.append(describe_action(card))
            return
        if kind == "ev_pause":
            overrides.ev_pause = True
            overrides.sources.setdefault("ev_pause", []).append(task.name)
            trace.applied.append(describe_action(card))
            return
        if kind == "battery_hold":
            if overrides.battery_mode is None:
                overrides.battery_mode = "hold"
                overrides.battery_power_w = 0.0
                overrides.sources.setdefault("battery_mode", []).append(task.name)
                trace.applied.append(describe_action(card))
            else:
                trace.overruled.append(f"accu-stand al door {_source(overrides.sources, 'battery_mode')}")
            return
        if kind == "battery_set_power":
            value = _num(card.args.get("w"))
            if value is None:
                trace.failed.append("accuvermogen ontbreekt")
                return
            value = max(-abs(limits.battery_max_discharge_w), min(abs(limits.battery_max_charge_w), value))
            if overrides.battery_mode is None:
                overrides.battery_mode = "setpoint"
                overrides.battery_power_w = value
                overrides.sources.setdefault("battery_mode", []).append(task.name)
                trace.applied.append(describe_action(card))
            else:
                trace.overruled.append(f"accu-stand al door {_source(overrides.sources, 'battery_mode')}")
            return
        if kind == "battery_no_discharge":
            overrides.battery_block_discharge = True
            overrides.sources.setdefault("battery_block_discharge", []).append(task.name)
            trace.applied.append(describe_action(card))
            return
        if kind == "hp_set_on":
            value = _arg_text(card, "on") == "on"
            if overrides.hp_on is None:
                overrides.hp_on = value
                overrides.sources.setdefault("hp_on", []).append(task.name)
                trace.applied.append(describe_action(card))
            else:
                trace.overruled.append(f"warmtepompstand al door {_source(overrides.sources, 'hp_on')}")
            return
        if kind == "plug_hold":
            asset = _arg_text(card, "asset")
            if not asset:
                trace.failed.append("apparaat ontbreekt")
                return
            value = _arg_text(card, "on") == "on"
            key = f"plug:{asset}"
            if asset not in overrides.plug_holds:
                overrides.plug_holds[asset] = value
                overrides.sources.setdefault(key, []).append(task.name)
                trace.applied.append(describe_action(card))
            else:
                trace.overruled.append(f"stand al door {_source(overrides.sources, key)}")
            return
        trace.failed.append(f"onbekende aangehouden actie {kind!r}")

    def _apply_planner(
        self,
        task: Task,
        card: TaskCard,
        trace: TaskTrace,
        planner: PlannerIntents,
        ctx: TaskContext,
    ) -> None:
        kind = card.type
        if kind == "ev_battery_support":
            allowed = _arg_text(card, "allowed") == "yes"
            # Verboden stapelt: één taak die het verbiedt, wint.
            if planner.ev_battery_support is None:
                planner.ev_battery_support = allowed
            else:
                planner.ev_battery_support = planner.ev_battery_support and allowed
            planner.sources.setdefault("ev_battery_support", []).append(task.name)
            trace.applied.append(describe_action(card))
            return
        if kind == "battery_grid_charge":
            allowed = _arg_text(card, "allowed") == "yes"
            if planner.battery_grid_charge is None:
                planner.battery_grid_charge = allowed
            else:
                planner.battery_grid_charge = planner.battery_grid_charge and allowed
            planner.sources.setdefault("battery_grid_charge", []).append(task.name)
            trace.applied.append(describe_action(card))
            return
        if kind == "battery_max_charge_price":
            value = _num(card.args.get("ct"))
            if value is None:
                trace.failed.append("laadprijs ontbreekt")
                return
            value = max(0.0, value) / 100.0
            if planner.battery_max_charge_price_eur_kwh is None:
                planner.battery_max_charge_price_eur_kwh = value
                planner.sources.setdefault("battery_max_charge_price", []).append(task.name)
                trace.applied.append(describe_action(card))
            else:
                trace.overruled.append(
                    f"laadprijs al door {_source(planner.sources, 'battery_max_charge_price')}"
                )
            return
        if kind == "battery_reserve_until":
            pct = _num(card.args.get("pct"))
            if pct is None:
                trace.failed.append("reserve ontbreekt")
                return
            try:
                hour, minute = parse_task_time(_arg_text(card, "time"))
            except ValueError:
                trace.failed.append("ongeldige tijd")
                return
            target = ctx.local.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if target <= ctx.local:
                target += timedelta(days=1)
            if planner.battery_reserve_pct is None:
                planner.battery_reserve_pct = max(0.0, min(100.0, pct))
                planner.battery_reserve_until = target.astimezone(UTC)
                planner.sources.setdefault("battery_reserve", []).append(task.name)
                trace.applied.append(describe_action(card))
            else:
                trace.overruled.append(f"reserve al door {_source(planner.sources, 'battery_reserve')}")
            return
        trace.failed.append(f"onbekende planneractie {kind!r}")


def _source(sources: dict[str, list[str]], key: str) -> str:
    names = sources.get(key) or []
    return names[0] if names else "een andere taak"


def _trigger_text(card: TaskCard) -> str:
    spec = get_card(card.type)
    return spec.label.lower() if spec is not None else card.type


def explain_task(task: Task, ctx: TaskContext) -> dict[str, Any]:
    """Leg uit welke route een taak nu zou lopen, zonder iets toe te passen."""
    nodes: list[dict[str, Any]] = []
    actions: list[str] = []
    trigger_info: dict[str, Any] | None = None

    def walk(start: TaskNode) -> None:
        nonlocal trigger_info
        node: TaskNode | None = start
        visited: set[str] = set()
        while node is not None and node.id not in visited:
            visited.add(node.id)
            spec = get_card(node.type)
            role = spec.kind.value if spec is not None else "unknown"
            label = spec.label if spec is not None else node.type
            if role == "trigger":
                signal = trigger_signal(node, ctx)
                trigger_info = {
                    "card_id": node.id,
                    "type": node.type,
                    "label": _trigger_text(node),
                    "signal": signal if isinstance(signal, (bool, int, float, str)) else str(signal),
                }
                nodes.append(
                    {"node_id": node.id, "type": node.type, "label": label, "role": "trigger"}
                )
                node = task.outgoing(node.id, Port.NEXT)
                continue
            if role == "condition":
                raw = evaluate_condition(node, ctx)
                if node.negate and raw is not None:
                    raw = not raw
                port = Port.TRUE if raw is True else Port.FALSE if raw is False else Port.ERROR
                nodes.append(
                    {
                        "node_id": node.id,
                        "type": node.type,
                        "label": describe_condition(node),
                        "role": "condition",
                        "result": raw,
                        "port": port.value,
                        "for_s": node.for_s,
                    }
                )
                node = task.outgoing(node.id, port)
                continue
            if role == "action":
                actions.append(describe_action(node))
                nodes.append(
                    {"node_id": node.id, "type": node.type, "label": label, "role": "action"}
                )
                node = task.outgoing(node.id, Port.NEXT)
                continue
            nodes.append(
                {"node_id": node.id, "type": node.type, "label": label, "role": "unknown"}
            )
            node = None

    if task.kind is TaskKind.EVENT:
        trigger = task.trigger_node()
        if trigger is not None:
            walk(trigger)
    else:
        for root in task.roots:
            walk(root)
    if actions:
        matched: bool | None = True
    elif any(item.get("role") == "condition" and item.get("result") is None for item in nodes):
        matched = None
    else:
        matched = False
    return {
        "task_id": task.id,
        "name": task.name,
        "kind": task.kind.value,
        "matched": matched,
        "nodes": nodes,
        "conditions": [
            item for item in nodes if item.get("role") == "condition"
        ],
        "trigger": trigger_info,
        "actions": actions,
        "at": ctx.now.isoformat(),
    }


def task_capabilities(
    assets: list[AssetConfig],
    *,
    ev: bool,
    battery: bool,
    heat_pump: bool,
    heat_pump_control: bool = False,
) -> TaskCapabilities:
    return TaskCapabilities(
        ev=ev or any(asset.kind is AssetKind.EV_CHARGER and asset.enabled for asset in assets),
        battery=battery or any(asset.kind is AssetKind.BATTERY and asset.enabled for asset in assets),
        heat_pump=heat_pump or any(asset.kind is AssetKind.HEAT_PUMP and asset.enabled for asset in assets),
        heat_pump_control=heat_pump_control
        or any(
            asset.kind is AssetKind.HEAT_PUMP
            and asset.enabled
            and Capability.SET_ON_OFF in asset.capabilities
            for asset in assets
        ),
    )


__all__ = [
    "PlannerIntents",
    "Port",
    "TaskEvent",
    "TaskLimits",
    "TaskOverrides",
    "TaskStateStore",
    "TaskStep",
    "TaskTrace",
    "describe_action",
    "describe_condition",
    "explain_task",
    "task_capabilities",
]
