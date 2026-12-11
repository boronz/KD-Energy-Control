"""EV-laadpuntregeling met één expliciete toestandsmachine.

Deze module bevat geen hardware-I/O. Zij beslist alleen welke laadstroom
gewenst is op basis van de actuele EV-toestand, het plan en de veiligheidsstatus.
De engine voert de beslissing uit via de adapter/control-plane.

Verantwoordelijkheden:

* ``off``     : HEMS stopt de sessie.
* ``pv``      : HEMS laadt op PV-overschot (start/stopt zelf).
* ``min_pv``  : HEMS laadt op minimum + PV-overschot (start/stopt zelf).
* ``fast``    : HEMS maakt maximaal vermogen beschikbaar; Tibber/auto bepalen
  wanneer er wordt geladen. HEMS start of stopt hier geen sessie.
* ``smart``   : HEMS volgt de laadblokken van de planner.

De Deye-batterij wordt tijdens een EV-sessie apart door de engine op het
planner-target gehouden; deze module doet geen batterij-I/O.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from ..config import HemsConfig
from ..core.domain import EvState, HouseState, Plan, SafetyStatus

EV_MODES = ("off", "pv", "min_pv", "fast", "smart")
START_MARGIN_A = 0.5
STOP_MARGIN_A = 0.5
DWELL_CYCLES = 2
RAMP_A_PER_CYCLE = 2.0


class EvChargeState(StrEnum):
    DISCONNECTED = "disconnected"
    AUTH_REQUIRED = "auth_required"
    READY = "ready"
    CHARGING = "charging"
    PAUSED = "paused"
    FAULT = "fault"


@dataclass(frozen=True)
class EvDecision:
    state: EvChargeState
    #: None betekent: geen stroomcommando. 0.0 betekent: expliciet stoppen.
    current_a: float | None
    reason: str
    #: Gewenste 1/3-fase-modus; None = huidige fase laten staan.
    phase_mode: int | None = None


class EvChargeController:
    """Pure state machine voor één EV-laadpunt."""

    def __init__(self) -> None:
        self._mode = ""
        self._running = False
        self._start_streak = 0
        self._stop_streak = 0
        self._last_current = 0.0

    def reset(self) -> None:
        self._mode = ""
        self._running = False
        self._start_streak = 0
        self._stop_streak = 0
        self._last_current = 0.0

    @staticmethod
    def _fast_phases(config: HemsConfig, ev: EvState) -> int | None:
        desired = 3 if int(config.ev.phases) >= 3 else 1
        current = int(ev.phases) if ev.phases in (1, 3) else None
        return desired if current != desired else None

    def decide(
        self,
        *,
        config: HemsConfig,
        house: HouseState,
        plan: Plan | None,
        safety: SafetyStatus,
        now=None,
    ) -> EvDecision:
        del now  # bewust geen tijdafhankelijke hardware-logica in deze module
        mode = config.ev.mode
        if mode != self._mode:
            # Een mode-wissel is geen sessie-start; reset alleen de policy.
            self._mode = mode
            self._running = False
            self._start_streak = 0
            self._stop_streak = 0
            self._last_current = 0.0

        ev = house.ev
        state = self._state(ev)
        if not config.ev.enabled or ev is None or not ev.connected:
            self._running = False
            return EvDecision(state, None, "niet aangesloten")
        if state is EvChargeState.FAULT:
            self._running = False
            return EvDecision(state, None, "laadpaal niet beschikbaar")
        if mode == "off":
            self._running = False
            return EvDecision(state, 0.0, "uit")

        if safety.dlb_active:
            # De veiligheidslus is tijdelijk eigenaar van de EV-stroom.
            return EvDecision(state, None, "DLB actief")

        min_current = max(0.0, float(config.ev.min_current_a))
        max_current = max(min_current, float(config.ev.max_current_a))
        if state is EvChargeState.AUTH_REQUIRED:
            # In fast is de stroomlimiet altijd beschikbaar. De auto/laadpaal
            # bepaalt of en wanneer de sessie na autorisatie start.
            if mode == "fast":
                return EvDecision(
                    state,
                    max_current,
                    "snel laden: maximaal beschikbaar; wacht op auto",
                    phase_mode=self._fast_phases(config, ev),
                )
            self._running = False
            return EvDecision(state, None, "laadpaal wacht op autorisatie")
        target_soc = float(ev.target_soc_pct or config.ev.target_soc_pct)
        at_target = ev.soc_pct is not None and float(ev.soc_pct) >= target_soc - 0.5

        if mode == "fast":
            # Fast is een limiet, geen sessiemanager: altijd maximaal
            # beschikbaar maken. Tibber/auto bepalen start en stop.
            self._running = state is EvChargeState.CHARGING
            return EvDecision(
                state,
                max_current,
                "snel laden: maximaal beschikbaar",
                phase_mode=self._fast_phases(config, ev),
            )

        if mode == "smart":
            slot = plan.first_slot if plan is not None else None
            if at_target:
                self._running = False
                return EvDecision(state, 0.0, "doel-SoC bereikt")
            desired = max(0.0, float(slot.ev_current_a)) if slot is not None else 0.0
            if desired <= 0.0:
                self._running = False
                return EvDecision(state, 0.0, "planner: geen laadblok")
            # Start een nieuwe sessie altijd op minimumstroom; daarna mag de
            # planner naar het geplande target opschalen.
            if not ev.charging or float(ev.current_a or 0.0) <= 0.1:
                desired = min_current
            self._running = True
            return EvDecision(
                state,
                min(max_current, max(min_current, desired)),
                "planner: laadblok",
                phase_mode=self._fast_phases(config, ev),
            )

        if at_target:
            self._running = False
            return EvDecision(state, 0.0, "doel-SoC bereikt")

        surplus_w = self._surplus_w(config, house)
        phases = max(1, int(ev.phases or config.ev.phases))
        voltage = max(1.0, float(config.ev.voltage_v))
        fuse_a = max(
            1.0,
            float(safety.effective_limit_a or config.grid.fuse_a)
            - float(config.grid.safety_margin_a),
        )
        fuse_w = fuse_a * max(1, int(config.grid.phases)) * max(1.0, float(config.grid.voltage_v))
        headroom_w = max(0.0, fuse_w - max(0.0, float(house.baseload_w)))
        max_by_fuse = headroom_w / (voltage * phases)
        max_current = min(max_current, max_by_fuse)
        if max_current + 1e-6 < min_current:
            self._running = False
            return EvDecision(state, 0.0, "geen ruimte onder de hoofdzekering")

        surplus_a = max(0.0, surplus_w / (voltage * phases))
        desired_phases = 3 if int(config.ev.phases) >= 3 else 1
        if desired_phases == 3:
            threshold = min_current * voltage * 3.0
            current_phases = int(ev.phases) if ev.phases in (1, 3) else None
            if current_phases == 1 and surplus_w < threshold * 0.7:
                desired_phases = 1
            elif current_phases == 3 and surplus_w >= threshold * 0.7:
                desired_phases = 3
            elif current_phases is None and surplus_w < threshold:
                desired_phases = 1
        phase_mode = desired_phases if int(ev.phases or 0) != desired_phases else None
        if mode == "min_pv":
            target = min(max_current, min_current + surplus_a)
            return EvDecision(state, self._ramp(max(min_current, target)), "minimum + PV-overschot", phase_mode)
        if mode == "pv":
            return EvDecision(state, self._pv_decision(min_current, max_current, surplus_a), "PV-overschot", phase_mode)
        return EvDecision(state, 0.0, "onbekende modus")

    @staticmethod
    def _state(ev: EvState | None) -> EvChargeState:
        if ev is None or not ev.connected:
            return EvChargeState.DISCONNECTED
        extra = getattr(ev, "extra", {}) or {}
        label = str(extra.get("status_label", "")).lower()
        if "pending_auth" in label or int(extra.get("status_code") or 0) == 1:
            return EvChargeState.AUTH_REQUIRED
        if ev.charging:
            return EvChargeState.CHARGING
        return EvChargeState.READY

    def _surplus_w(self, config: HemsConfig, house: HouseState) -> float:
        pv = max(0.0, float(house.pv_power_w))
        baseload = max(0.0, float(house.baseload_w))
        if pv > 0.0:
            available = pv - baseload
            if config.ev.pv_priority == "battery_first" and house.battery is not None:
                available -= max(0.0, float(house.battery.power_w))
            return max(0.0, available)
        if house.meter is not None:
            export = max(0.0, -float(house.meter.net_power_w))
            discharge = (
                max(0.0, -float(house.battery.power_w))
                if house.battery is not None
                else 0.0
            )
            return max(0.0, export - discharge)
        return 0.0

    def _pv_decision(self, min_current: float, max_current: float, surplus_a: float) -> float:
        if not self._running:
            if surplus_a >= min_current + START_MARGIN_A:
                self._start_streak += 1
                if self._start_streak >= DWELL_CYCLES:
                    self._running = True
                    self._start_streak = 0
                    self._stop_streak = 0
                    return round(min_current, 1)
                return 0.0
            self._start_streak = 0
            return 0.0
        if surplus_a < min_current - STOP_MARGIN_A:
            self._stop_streak += 1
            if self._stop_streak >= DWELL_CYCLES:
                self._running = False
                self._last_current = 0.0
                return 0.0
            return self._last_current
        self._stop_streak = 0
        return self._ramp(min(max_current, max(min_current, surplus_a)))

    def _ramp(self, target: float) -> float:
        target = max(0.0, target)
        if target <= 0.0:
            self._running = False
            self._last_current = 0.0
            return 0.0
        if self._last_current <= 0.0:
            self._last_current = target
            self._running = True
            return round(target, 1)
        delta = target - self._last_current
        if abs(delta) > RAMP_A_PER_CYCLE:
            target = self._last_current + (RAMP_A_PER_CYCLE if delta > 0 else -RAMP_A_PER_CYCLE)
        self._last_current = max(0.0, target)
        self._running = self._last_current > 0.0
        return round(self._last_current, 1)


__all__ = ["EV_MODES", "EvChargeController", "EvChargeState", "EvDecision"]
