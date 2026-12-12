"""Uitvoering van een EV-beslissing: ramp, dode zone en fasewissel.

De actuator is de enige plek die de EV-stroom schrijft. Hij voorkomt:

* onnodige commando's (dode zone van 0,4 A);
* een te hoge startstroom (eerst de minimumstroom, daarna pas opschalen);
* een fasewissel tijdens het laden (eerst 0 A, wachten tot de auto stopt,
  dan wisselen en pas na een settle-tijd weer inschakelen).
"""

from __future__ import annotations

from dataclasses import dataclass

from ...core.domain import CommandResult
from .types import ChargerState, EvDecision, EvHardware, EvReason, EvSnapshot

CURRENT_DEADBAND_A = 0.4
PHASE_ZERO_TIMEOUT_S = 30.0
PHASE_SETTLE_S = 60.0
PHASE_RETRY_S = 60.0


@dataclass
class EvActuator:
    """Stateful actuator met eigen guard-timers."""

    _last_current: float | None = None
    _startup_pending: float | None = None
    _known_phases: int | None = None
    _phase_stage: str = "idle"
    _phase_stage_since: float = 0.0
    _phase_target: int | None = None
    _phase_settle_until: float = 0.0
    _phase_retry_at: float = 0.0

    def reset(self) -> None:
        self._last_current = None
        self._startup_pending = None
        self._known_phases = None
        self._phase_stage = "idle"
        self._phase_stage_since = 0.0
        self._phase_target = None
        self._phase_settle_until = 0.0
        self._phase_retry_at = 0.0

    @property
    def known_phases(self) -> int | None:
        return self._known_phases

    @property
    def switching(self) -> bool:
        return self._phase_stage != "idle"

    @property
    def phase_target(self) -> int | None:
        return self._phase_target

    def update_phases(self, phases: int | None) -> None:
        """Neem een gemeten 1/3-fase-aantal over als er niet gewisseld wordt."""

        if phases in (1, 3) and self._phase_stage == "idle":
            self._known_phases = int(phases)

    async def apply(
        self,
        decision: EvDecision,
        snapshot: EvSnapshot,
        hardware: EvHardware | None,
        *,
        min_current: float,
        max_current: float,
        now: float,
    ) -> float | None:
        """Schrijf de beslissing; retourneert de stroom die nu geldt."""

        if hardware is None:
            return None
        # Een lopende fasewissel gaat altijd vóór: tijdens het wachten op de
        # auto en de settle-tijd schrijft de actuator geen laadstroom.
        if self._phase_stage != "idle":
            held = await self._advance_phase_switch(snapshot, hardware, now)
            if held is not None:
                return held
            # De settle is net afgelopen; een nieuwe fasewens (bijvoorbeeld na
            # een modewissel) gaat vóór op het opnieuw inschakelen van stroom.
            if decision.phase is not None:
                held = await self._maybe_switch_phase(decision.phase, snapshot, hardware, now)
                if held is not None:
                    return held
        elif decision.phase is not None:
            held = await self._maybe_switch_phase(decision.phase, snapshot, hardware, now)
            if held is not None:
                return held
        target = decision.current_a
        if target is None:
            # Veiligheid (DLB) is eigenaar; volgende ronde opnieuw synchroniseren.
            self._last_current = None
            return None
        if float(target) <= 0.0:
            self._startup_pending = None
            if self._last_current is None or self._last_current > 0.1:
                await hardware.set_current(0.0, str(decision.reason))
                self._last_current = 0.0
            return 0.0
        target = self._normalize(target, min_current, max_current)
        actual = max(0.0, float(snapshot.current_a or 0.0))

        if (self._last_current is None or self._last_current <= 0.1) and actual <= 0.1 and target > min_current:
            # Laat een sessie altijd op de minimumstroom beginnen; de
            # volgende ronde schaalt pas op naar het doel.
            self._startup_pending = target
            result = await hardware.set_current(min_current, str(decision.reason))
            if result.ok:
                self._last_current = min_current
            return min_current

        if self._last_current is None or abs(target - self._last_current) >= CURRENT_DEADBAND_A:
            result = await hardware.set_current(target, str(decision.reason))
            if result.ok:
                self._last_current = target
                self._startup_pending = None
            return target
        return self._last_current

    # -- fasewissel ---------------------------------------------------------

    async def _maybe_switch_phase(
        self,
        target_phase: int,
        snapshot: EvSnapshot,
        hardware: EvHardware,
        now: float,
    ) -> float | None:
        """Start een fasewissel als de stroom al 0 is en de auto stopt."""

        target_phase = 3 if target_phase >= 3 else 1
        current = snapshot.phases if snapshot.phases in (1, 3) else self._known_phases
        if current == target_phase:
            return None
        if now < self._phase_retry_at:
            return None
        aktief = (
            (self._last_current is not None and self._last_current > 0.1)
            or float(snapshot.current_a or 0.0) > 0.1
            or bool(snapshot.charging)
            or abs(float(snapshot.power_w or 0.0)) > 100.0
        )
        if aktief:
            await hardware.set_current(0.0, self._phase_reason(target_phase))
            self._last_current = 0.0
        self._phase_stage = "waiting"
        self._phase_stage_since = now
        self._phase_target = target_phase
        return 0.0

    async def _advance_phase_switch(
        self,
        snapshot: EvSnapshot,
        hardware: EvHardware,
        now: float,
    ) -> float | None:
        """Werk een lopende fasewissel af; None = klaar, ga verder met stroom."""

        if snapshot.state in (ChargerState.DISCONNECTED, ChargerState.FAULT):
            self._reset_phase_switch()
            return None
        target = self._phase_target or 1
        if self._phase_stage == "waiting":
            stopped = (
                not snapshot.charging
                and abs(float(snapshot.power_w or 0.0)) < 100.0
                and float(snapshot.current_a or 0.0) <= 0.1
            )
            if not stopped and now - self._phase_stage_since < PHASE_ZERO_TIMEOUT_S:
                return 0.0
            result: CommandResult = await hardware.set_phases(
                target, self._phase_reason(target)
            )
            self._last_current = 0.0
            if result.ok:
                self._known_phases = target
                self._phase_stage = "settling"
                self._phase_stage_since = now
                self._phase_settle_until = now + PHASE_SETTLE_S
                self._phase_retry_at = now + PHASE_RETRY_S
                return 0.0
            # Fasekeuze niet ondersteund of mislukt: niet blijven proberen en
            # gewoon de stroom volgen.
            self._reset_phase_switch()
            self._known_phases = None
            self._phase_retry_at = now + PHASE_RETRY_S * 10
            return None
        if self._phase_stage == "settling":
            if now < self._phase_settle_until:
                return 0.0
            self._reset_phase_switch()
            return None
        self._reset_phase_switch()
        return None

    def _reset_phase_switch(self) -> None:
        self._phase_stage = "idle"
        self._phase_stage_since = 0.0
        self._phase_target = None
        self._phase_settle_until = 0.0

    @staticmethod
    def _phase_reason(phases: int) -> str:
        return str(EvReason.PHASE_SWITCH).format(phases=phases)

    @staticmethod
    def _normalize(target: float, min_current: float, max_current: float) -> float:
        value = min(max_current, max(min_current, float(target)))
        if 0.0 < value < min_current:
            return min_current
        return value


__all__ = [
    "CURRENT_DEADBAND_A",
    "PHASE_RETRY_S",
    "PHASE_SETTLE_S",
    "PHASE_ZERO_TIMEOUT_S",
    "EvActuator",
]
