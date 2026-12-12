"""Uitvoering van een EV-beslissing: ramp, dode zone en fasewissel.

De actuator is de enige plek die de EV-stroom schrijft. Hij voorkomt:

* onnodige commando's (dode zone van 0,4 A);
* een te hoge startstroom (eerst de minimumstroom, daarna pas opschalen);
* een onderbroken laadsessie bij een fasewissel.

De fasewissel volgt EVCC: de stroom gaat eerst terug naar de minimumstroom
(nooit naar 0 A) en de laadpaal schakelt terwijl de sessie doorloopt. Daarna
geldt een meet-guard van 60 s: de gemeten fasen worden niet gebruikt en er
start geen tweede wissel, maar er wordt gewoon geladen.
"""

from __future__ import annotations

from dataclasses import dataclass

from ...core.domain import CommandResult
from .types import EvDecision, EvHardware, EvReason, EvSnapshot

CURRENT_DEADBAND_A = 0.4
#: Na een fasewissel 60 s de gemeten fasen niet vertrouwen (EVCC: meet-guard).
PHASE_MEASURE_GUARD_S = 60.0
PHASE_RETRY_S = 60.0
#: Als de laadpaal de fasewissel niet kan uitvoeren, lang niet opnieuw proberen.
PHASE_FAILURE_BACKOFF_S = 600.0


@dataclass
class EvActuator:
    """Stateful actuator met eigen guard-timers."""

    _last_current: float | None = None
    _known_phases: int | None = None
    _phase_guard_until: float = 0.0
    _phase_retry_at: float = 0.0

    def reset(self) -> None:
        self._last_current = None
        self._known_phases = None
        self._phase_guard_until = 0.0
        self._phase_retry_at = 0.0

    @property
    def known_phases(self) -> int | None:
        return self._known_phases

    def measurement_locked(self, now: float) -> bool:
        """True zolang de fasemeting na een wissel niet betrouwbaar is."""

        return now < self._phase_guard_until

    def update_phases(self, phases: int | None, now: float) -> None:
        """Neem een gemeten 1/3-fase-aantal over als de meting betrouwbaar is."""

        if phases in (1, 3) and not self.measurement_locked(now):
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

        if decision.phase is not None and not self.measurement_locked(now):
            switched = await self._switch_phase(
                decision.phase, snapshot, hardware, min_current, now
            )
            if switched is not None:
                return switched

        target = decision.current_a
        if target is None:
            # Veiligheid (DLB) is eigenaar; volgende ronde opnieuw synchroniseren.
            self._last_current = None
            return None
        if float(target) <= 0.0:
            if self._last_current is None or self._last_current > 0.1:
                await hardware.set_current(0.0, str(decision.reason))
                self._last_current = 0.0
            return 0.0
        target = self._normalize(target, min_current, max_current)
        actual = max(0.0, float(snapshot.current_a or 0.0))

        if (self._last_current is None or self._last_current <= 0.1) and actual <= 0.1 and target > min_current:
            # Laat een sessie altijd op de minimumstroom beginnen; de
            # volgende ronde schaalt pas op naar het doel.
            result = await hardware.set_current(min_current, str(decision.reason))
            if result.ok:
                self._last_current = min_current
            return min_current

        if self._last_current is None or abs(target - self._last_current) >= CURRENT_DEADBAND_A:
            result = await hardware.set_current(target, str(decision.reason))
            if result.ok:
                self._last_current = target
            return target
        return self._last_current

    # -- fasewissel ---------------------------------------------------------

    async def _switch_phase(
        self,
        target_phase: int,
        snapshot: EvSnapshot,
        hardware: EvHardware,
        min_current: float,
        now: float,
    ) -> float | None:
        """Wissel 1↔3 fase op minimumstroom, zonder de sessie te stoppen."""

        target_phase = 3 if target_phase >= 3 else 1
        current = snapshot.phases if snapshot.phases in (1, 3) else self._known_phases
        if current == target_phase:
            self._known_phases = target_phase
            return None
        if now < self._phase_retry_at:
            return None

        active = max(
            float(self._last_current or 0.0),
            float(snapshot.current_a or 0.0),
        )
        if active > min_current + 0.1:
            # Eerst terug naar minimumstroom; nooit naar 0 A (EVCC-gedrag).
            result = await hardware.set_current(min_current, self._phase_reason(target_phase))
            if not result.ok:
                self._phase_retry_at = now + PHASE_FAILURE_BACKOFF_S
                return None
            self._last_current = min_current

        phase_result: CommandResult = await hardware.set_phases(
            target_phase, self._phase_reason(target_phase)
        )
        if phase_result.ok:
            self._known_phases = target_phase
            self._phase_guard_until = now + PHASE_MEASURE_GUARD_S
            self._phase_retry_at = now + PHASE_RETRY_S
            if self._last_current is not None and self._last_current > 0.0:
                return self._last_current
            return None
        # Fasekeuze niet ondersteund of mislukt: niet blijven proberen en
        # gewoon de stroom volgen.
        self._known_phases = None
        self._phase_retry_at = now + PHASE_FAILURE_BACKOFF_S
        return None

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
    "PHASE_FAILURE_BACKOFF_S",
    "PHASE_MEASURE_GUARD_S",
    "PHASE_RETRY_S",
    "EvActuator",
]
