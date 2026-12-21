"""Runtime voor taken: context bouwen, evalueren en status bijhouden.

Deze module voert geen hardwarecommando's uit. De engine past de resulterende
:class:`TaskStep` toe, zodat veiligheid, control-plane en throttling op één plek
blijven.
"""

from __future__ import annotations

import hashlib
import json
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

from ..core.domain import AssetKind, Capability, StrategyName
from ..core.tasks import (
    Task,
    TaskCapabilities,
    TaskContext,
    TaskLimits,
    TaskStateStore,
    TaskStep,
    TaskTrace,
    build_context,
    catalog_payload,
    explain_task,
    task_capabilities,
    template_payload,
    validate_task,
)
from ..core.tasks.cards import get_card, is_available
from ..core.tasks.evaluator import PlannerIntents, TaskOverrides
from ..core.timeutil import UTC

if TYPE_CHECKING:  # pragma: no cover - alleen voor typecontrole
    from .engine import HemsRuntime


@dataclass(slots=True)
class TasksTick:
    """Resultaat van één evaluatieronde."""

    step: TaskStep = field(default_factory=TaskStep)
    overrides_changed: bool = False
    planner_changed: bool = False
    was_disabled: bool = False


def _semantic_task(task: Task) -> dict[str, Any]:
    """Taakinhoud zonder canvasposities; slepen mag de dwell-state niet resetten."""
    data = task.model_dump(mode="json")
    for node in data.get("nodes", []):
        node.pop("x", None)
        node.pop("y", None)
    return data


class TasksEngine:
    """Beheert de gebruikersTaken van één runtime."""

    def __init__(self, runtime: HemsRuntime) -> None:
        self.runtime = runtime
        self.state = TaskStateStore()
        self.step = TaskStep()
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.notifications: deque[dict[str, Any]] = deque(maxlen=50)
        self._tasks: list[Task] = []
        self._fingerprint = ""
        self._last_overrides: tuple[Any, ...] | None = None
        self._last_planner: tuple[Any, ...] | None = None
        self._disabled_prev = True
        self.failures: dict[str, int] = {}
        self.blocked: set[str] = set()
        self.reload()

    # -- configuratie ------------------------------------------------------

    @property
    def enabled(self) -> bool:
        return bool(self.runtime.config.features.tasks)

    @property
    def interval_s(self) -> float:
        return max(1.0, float(self.runtime.config.tasks.interval_s))

    def reload(self) -> None:
        """Valideer de taken uit de configuratie en reset toestand bij wijziging."""
        config = self.runtime.config
        items = list(config.tasks.items)
        self.errors = []
        self.warnings = []
        fingerprint = hashlib.sha256(
            json.dumps([_semantic_task(task) for task in items], sort_keys=True).encode()
        ).hexdigest()
        if fingerprint != self._fingerprint:
            self.state.reset()
            self._fingerprint = fingerprint
            self._last_overrides = None
            self._last_planner = None
            self.failures.clear()
            self.blocked.clear()
        max_tasks = max(1, int(config.tasks.max_tasks))
        if len(items) > max_tasks:
            self.errors.append(
                f"Maximaal {max_tasks} taken toegestaan; {len(items) - max_tasks} taken zijn niet geladen."
            )
            items = items[:max_tasks]
        capabilities = self.capabilities()
        valid: list[Task] = []
        for task in items:
            problems = validate_task(task, config.assets)
            unavailable = []
            for card in task.nodes:
                spec = get_card(card.type)
                if spec is None:
                    continue
                if not is_available(spec, capabilities):
                    unavailable.append(spec.label)
            if unavailable:
                problems.append(
                    "deze installatie mist de benodigde onderdelen voor: "
                    + ", ".join(sorted(set(unavailable)))
                )
            if problems:
                self.errors.append(f"Taak {task.name!r}: " + "; ".join(problems))
                continue
            valid.append(task)
        self._tasks = valid

    def capabilities(self) -> TaskCapabilities:
        config = self.runtime.config
        assets = config.assets
        return task_capabilities(
            assets,
            ev=bool(config.ev.enabled)
            or any(asset.enabled and asset.kind is AssetKind.EV_CHARGER for asset in assets),
            battery=bool(config.battery.enabled)
            or any(asset.enabled and asset.kind is AssetKind.BATTERY for asset in assets),
            heat_pump=bool(config.heat_pump.enabled)
            or any(asset.enabled and asset.kind is AssetKind.HEAT_PUMP for asset in assets),
            heat_pump_control=any(
                asset.enabled
                and asset.kind is AssetKind.HEAT_PUMP
                and Capability.SET_ON_OFF in asset.capabilities
                for asset in assets
            ),
        )

    # -- evaluatie ---------------------------------------------------------

    def build_context(self, now: datetime | None = None) -> TaskContext:
        runtime = self.runtime
        moment = now or datetime.now(UTC)
        return build_context(
            now=moment,
            tz=runtime.tz,
            house=runtime.house,
            plan=runtime.plan,
            prices=runtime.prices,
            safety=runtime.safety_status,
            ev_mode=runtime.config.ev.mode,
            fuse_a=runtime.config.grid.fuse_a,
            grid_phases=runtime.config.grid.phases,
        )

    def limits(self) -> TaskLimits:
        config = self.runtime.config
        battery = self.runtime.house.battery
        return TaskLimits(
            ev_min_current_a=max(0.0, float(config.ev.min_current_a)),
            ev_max_current_a=max(0.0, float(config.ev.max_current_a)),
            battery_max_charge_w=max(
                0.0,
                float(battery.max_charge_w if battery is not None else config.battery.max_charge_w),
            ),
            battery_max_discharge_w=max(
                0.0,
                float(
                    battery.max_discharge_w
                    if battery is not None
                    else config.battery.max_discharge_w
                ),
            ),
        )

    def tick(self, now: datetime | None = None) -> TasksTick:
        """Evalueer alle taken voor deze ronde."""
        if not self.enabled:
            was_disabled = not self._disabled_prev
            self._disabled_prev = True
            self.step = TaskStep()
            self._last_overrides = None
            self._last_planner = None
            return TasksTick(step=self.step, overrides_changed=was_disabled, was_disabled=True)
        self._disabled_prev = False
        if not self._tasks and not self.errors:
            self.reload()
        try:
            context = self.build_context(now)
            planner_off = self.runtime.config.optimizer.strategy is StrategyName.OFF
            active = [
                task
                for task in self._tasks
                if task.id not in self.blocked
                and (not planner_off or task.run_without_planner)
            ]
            step = self.state.step(active, context, self.limits(), self.runtime.tz)
        except Exception as exc:  # een evaluatiefout mag de runtime niet stoppen
            self.warnings = [f"Taken evalueren mislukt: {type(exc).__name__}: {exc}"]
            return TasksTick(step=self.step)
        overrides_signature = step.overrides.signature()
        planner_signature = step.planner.signature()
        overrides_changed = overrides_signature != self._last_overrides
        planner_changed = planner_signature != self._last_planner
        self._last_overrides = overrides_signature
        self._last_planner = planner_signature
        self.step = step
        for warning in step.warnings:
            if warning not in self.warnings:
                self.warnings.append(warning)
        if len(self.warnings) > 20:
            self.warnings = self.warnings[-20:]
        return TasksTick(
            step=step,
            overrides_changed=overrides_changed,
            planner_changed=planner_changed,
        )

    def record_failure(self, task_id: str, message: str) -> None:
        """Tel fouten per taak en stop een taak die blijft falen."""
        count = self.failures.get(task_id, 0) + 1
        self.failures[task_id] = count
        if count >= 5 and task_id not in self.blocked:
            self.blocked.add(task_id)
            task = self.task(task_id)
            name = task.name if task is not None else task_id
            self.warnings.append(
                f"Taak {name!r} is gestopt na vijf mislukte opdrachten: {message}"
            )

    def record_success(self, task_id: str) -> None:
        self.failures.pop(task_id, None)

    def notify(self, task_id: str, task_name: str, message: str, level: str) -> dict[str, Any]:
        payload = {
            "task_id": task_id,
            "task": task_name,
            "message": message,
            "level": level,
            "at": datetime.now(UTC).isoformat(),
        }
        self.notifications.appendleft(payload)
        return payload

    # -- inspectie ---------------------------------------------------------

    @property
    def overrides(self) -> TaskOverrides:
        return self.step.overrides

    @property
    def planner(self) -> PlannerIntents:
        return self.step.planner

    def trace(self, task_id: str) -> TaskTrace | None:
        return self.step.trace(task_id)

    def explain(self, task_id: str, now: datetime | None = None) -> dict[str, Any] | None:
        task = self.task(task_id)
        if task is None:
            return None
        return explain_task(task, self.build_context(now))

    def task(self, task_id: str) -> Task | None:
        return next((task for task in self.runtime.config.tasks.items if task.id == task_id), None)

    def status(self) -> dict[str, Any]:
        config = self.runtime.config
        summary = {
            "enabled": self.enabled,
            "interval_s": self.interval_s,
            "count": len(config.tasks.items),
            "valid_count": len(self._tasks),
            "active": [
                {"task_id": trace.task_id, "name": trace.name}
                for trace in self.step.traces
                if trace.matched is True and trace.kind.value == "policy"
            ],
            "overrides": {
                "ev_max_current_a": self.step.overrides.ev_max_current_a,
                "ev_pause": self.step.overrides.ev_pause,
                "battery_mode": self.step.overrides.battery_mode,
                "battery_power_w": self.step.overrides.battery_power_w,
                "battery_block_discharge": self.step.overrides.battery_block_discharge,
                "hp_on": self.step.overrides.hp_on,
                "plug_holds": self.step.overrides.plug_holds,
            },
            "planner": {
                "ev_battery_support": self.step.planner.ev_battery_support,
                "battery_grid_charge": self.step.planner.battery_grid_charge,
                "battery_max_charge_price_eur_kwh": (
                    self.step.planner.battery_max_charge_price_eur_kwh
                ),
                "battery_reserve_pct": self.step.planner.battery_reserve_pct,
                "battery_reserve_until": (
                    self.step.planner.battery_reserve_until.isoformat()
                    if self.step.planner.battery_reserve_until is not None
                    else None
                ),
            },
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "blocked": sorted(self.blocked),
            "traces": [trace.as_dict() for trace in self.step.traces],
            "notifications": list(self.notifications)[:20],
            "at": self.step.at.isoformat() if self.step.at is not None else None,
        }
        return summary

    def catalog(self) -> list[dict[str, Any]]:
        return catalog_payload(self.capabilities(), self.runtime.config.assets)

    def templates(self) -> list[dict[str, Any]]:
        return template_payload()


__all__ = ["TasksEngine", "TasksTick"]
