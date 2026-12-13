"""Verbindt de pure policy met de actuator en de hardware-interface."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from ...config import HemsConfig
from ...core.domain import HouseState, PlanSlot, SafetyStatus
from .actuator import EvActuator
from .policy import EvPolicy
from .types import ChargerState, EvDecision, EvHardware, EvReason, EvSnapshot


class EvController:
    """Eén controller per laadpunt; bezit policy- en actuatorstatus."""

    def __init__(self, hardware: EvHardware | None = None) -> None:
        self.hardware = hardware
        self.policy = EvPolicy()
        self.actuator = EvActuator()
        self.status_reason = ""

    def set_hardware(self, hardware: EvHardware | None) -> None:
        self.hardware = hardware

    def reset(self) -> None:
        self.policy.reset()
        self.actuator.reset()
        self.status_reason = ""

    async def tick(
        self,
        *,
        config: HemsConfig,
        house: HouseState,
        plan_slot: PlanSlot | None,
        safety: SafetyStatus,
        task_pause: bool = False,
        task_max_current: float | None = None,
        now: datetime,
    ) -> EvDecision:
        """Bereken en schrijf één regelstap."""

        snapshot = EvSnapshot.from_ev(house.ev)
        timestamp = now.timestamp()
        self.actuator.update_phases(snapshot.phases, timestamp)
        configured_phases = max(1, min(3, int(config.ev.phases)))
        if self.actuator.measurement_locked(timestamp):
            # Net gewisseld: de meting is nog niet betrouwbaar. Blijf bij de
            # aangenomen fase, zodat de policy niet terug wisselt.
            current_phases = int(self.actuator.known_phases or configured_phases)
        else:
            current_phases = int(
                snapshot.phases
                or self.actuator.known_phases
                or configured_phases
            )
        decision = self.policy.decide(
            config=config,
            snapshot=snapshot,
            house=house,
            plan_slot=plan_slot,
            safety=safety,
            current_phases=current_phases,
            now=now,
        )
        decision = self._apply_task_overrides(config, decision, task_pause, task_max_current)
        await self.actuator.apply(
            decision,
            snapshot,
            self.hardware,
            min_current=max(0.0, float(config.ev.min_current_a)),
            max_current=max(0.0, float(config.ev.max_current_a)),
            now=now.timestamp(),
        )
        self.status_reason = self._status_reason(decision)
        return decision

    @staticmethod
    def _status_reason(decision: EvDecision) -> str:
        reason = str(decision.reason)
        if (
            decision.state is ChargerState.AUTH_REQUIRED
            and decision.current_a is not None
            and float(decision.current_a) > 0.0
            and "wacht op auto" not in reason
        ):
            # We bieden stroom aan, maar de lader/auto moet nog starten.
            return f"{reason}; wacht op auto"
        return reason

    def _apply_task_overrides(
        self,
        config: HemsConfig,
        decision: EvDecision,
        pause: bool,
        max_current: float | None,
    ) -> EvDecision:
        """Taak-overrides op één plek; de policy blijft puur."""

        if decision.current_a is None:
            return decision
        if pause:
            return replace(decision, current_a=0.0, reason=EvReason.TASK_PAUSE)
        if max_current is not None:
            limited = min(decision.current_a, max(0.0, float(max_current)))
            minimum = max(0.0, float(config.ev.min_current_a))
            if limited < minimum - 1e-9:
                limited = 0.0
            if limited < decision.current_a - 1e-9:
                return replace(decision, current_a=limited, reason=EvReason.TASK_LIMIT)
        return decision


__all__ = ["EvController"]
