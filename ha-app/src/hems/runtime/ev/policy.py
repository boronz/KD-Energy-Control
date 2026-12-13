"""Pure laadstrategie per mode.

De policy doet géén I/O en leest geen klok: de aanroeper geeft ``now`` mee.
Daardoor is elke mode afzonderlijk te testen met een vaste tijd.

De modes volgen de EVCC-semantiek:

* ``off``     : expliciet stoppen (0 A).
* ``pv``      : laden op PV-overschot met enable/disable-hysterese.
* ``min_pv``  : altijd minimaal de minimumstroom, aangevuld met PV-overschot.
* ``smart``   : de planner bepaalt; alleen laden in een gepland blok.
* ``fast``    : maximaal beschikbaar; de auto of Tibber bepaalt start/stop.
"""

from __future__ import annotations

from datetime import datetime

from ...config import HemsConfig
from ...core.domain import HouseState, PlanSlot, SafetyStatus
from ...core.limits import effective_grid_limit_a
from .types import (
    ChargerState,
    EvDecision,
    EvMode,
    EvReason,
    EvSnapshot,
)

START_MARGIN_A = 0.5
STOP_MARGIN_A = 0.5
#: Bovengrens voor de 1-fase-naar-3-fase drempel (3 x minimumstroom).
PHASE_UP_FACTOR = 1.1
PHASE_DOWN_FACTOR = 0.7


class EvPolicy:
    """Houdt alleen de mode-specifieke hysterese bij."""

    def __init__(self) -> None:
        self._mode: EvMode | None = None
        self._running = False
        self._enable_since: float | None = None
        self._disable_since: float | None = None

    def reset(self) -> None:
        self._mode = None
        self._running = False
        self._enable_since = None
        self._disable_since = None

    def decide(
        self,
        *,
        config: HemsConfig,
        snapshot: EvSnapshot,
        house: HouseState,
        plan_slot: PlanSlot | None,
        safety: SafetyStatus,
        current_phases: int,
        now: datetime,
    ) -> EvDecision:
        mode = EvMode(config.ev.mode)
        if mode is not self._mode:
            # Een modewissel reset alleen de PV-hysterese; de actuator houdt
            # zijn laatst geschreven stroom vast.
            self._mode = mode
            self._running = False
            self._enable_since = None
            self._disable_since = None

        if snapshot.state is ChargerState.DISCONNECTED:
            return self._decision(None, None, EvReason.DISCONNECTED, snapshot)
        if snapshot.state is ChargerState.FAULT:
            return self._decision(None, None, EvReason.FAULT, snapshot)
        if mode is EvMode.OFF:
            return self._decision(0.0, None, EvReason.OFF, snapshot)
        if safety.dlb_active:
            # De veiligheidslus is tijdelijk eigenaar van de EV-stroom.
            return self._decision(None, None, EvReason.DLB, snapshot)

        minimum = max(0.0, float(config.ev.min_current_a))
        maximum = max(minimum, float(config.ev.max_current_a))
        maximum = min(maximum, self._max_by_fuse(config, house, current_phases))

        if mode is not EvMode.FAST and self._target_reached(snapshot):
            return self._decision(0.0, None, EvReason.TARGET_REACHED, snapshot)
        if snapshot.state is ChargerState.AUTH_REQUIRED and mode is EvMode.FAST:
            return self._decision(
                round(maximum, 1),
                self._fixed_phase(config, current_phases),
                EvReason.FAST_WAIT,
                snapshot,
            )
        # In de overige modi blijft de modus leidend: als smart/PV/PV+min wil
        # laden, moet HEMS stroom blijven aanbieden ook als de lader nog op
        # autorisatie wacht. De RAEDIAN start een nieuwe transactie pas als er
        # een niet-nul stroomlimiet wordt geschreven; niets schrijven laat de
        # lader in "wacht op autorisatie" hangen (dodelijke stilstand).
        if maximum + 1e-6 < minimum:
            return self._decision(0.0, None, EvReason.FUSE, snapshot)

        surplus_w = self._surplus_w(config, house)
        surplus_a = surplus_w / (max(1.0, float(config.ev.voltage_v)) * max(1, current_phases))
        phase = self._desired_phase(config, current_phases, surplus_w, minimum)

        fixed_phase = self._fixed_phase(config, current_phases)
        if mode is EvMode.FAST:
            # Fast is een limiet, geen sessiemanager: altijd maximaal
            # beschikbaar maken, ook als de auto nog niet laadt. De fase staat
            # vast op de configuratie; wijkt de lader af, dan herstellen we dat.
            return self._decision(round(maximum, 1), fixed_phase, EvReason.FAST, snapshot)

        if mode is EvMode.SMART:
            return self._smart(snapshot, plan_slot, minimum, maximum, fixed_phase)

        if mode is EvMode.MIN_PV:
            target = min(maximum, minimum + max(0.0, surplus_a))
            return self._decision(round(max(minimum, target), 1), phase, EvReason.PV_MIN, snapshot)

        return self._pv(config, snapshot, minimum, maximum, surplus_a, phase, now)

    # -- mode-implementaties ------------------------------------------------

    def _smart(
        self,
        snapshot: EvSnapshot,
        plan_slot: PlanSlot | None,
        minimum: float,
        maximum: float,
        fixed_phase: int | None,
    ) -> EvDecision:
        if plan_slot is None:
            return self._decision(0.0, fixed_phase, EvReason.SMART_IDLE, snapshot)
        desired = max(0.0, float(plan_slot.ev_current_a))
        if desired <= 0.0:
            return self._decision(0.0, fixed_phase, EvReason.SMART_IDLE, snapshot)
        target = min(maximum, max(minimum, desired))
        return self._decision(round(target, 1), fixed_phase, EvReason.SMART_CHARGE, snapshot)

    def _pv(
        self,
        config: HemsConfig,
        snapshot: EvSnapshot,
        minimum: float,
        maximum: float,
        surplus_a: float,
        phase: int | None,
        now: datetime,
    ) -> EvDecision:
        timestamp = now.timestamp()
        if not self._running:
            if surplus_a >= minimum + START_MARGIN_A:
                if self._enable_since is None:
                    self._enable_since = timestamp
                elif timestamp - self._enable_since >= max(0.0, float(config.ev.enable_delay_s)):
                    self._running = True
                    self._enable_since = None
                    self._disable_since = None
            else:
                self._enable_since = None
            if not self._running:
                return self._decision(0.0, phase, EvReason.PV_WAIT, snapshot)
        if surplus_a < minimum - STOP_MARGIN_A:
            if self._disable_since is None:
                self._disable_since = timestamp
            elif timestamp - self._disable_since >= max(0.0, float(config.ev.disable_delay_s)):
                self._running = False
                self._disable_since = None
                self._enable_since = None
                return self._decision(0.0, phase, EvReason.PV_STOP, snapshot)
        else:
            self._disable_since = None
        target = min(maximum, max(minimum, surplus_a))
        return self._decision(round(target, 1), phase, EvReason.PV_CHARGE, snapshot)

    # -- helpers ------------------------------------------------------------

    @staticmethod
    def _decision(
        current_a: float | None,
        phase: int | None,
        reason: EvReason,
        snapshot: EvSnapshot,
    ) -> EvDecision:
        return EvDecision(current_a=current_a, phase=phase, reason=reason, state=snapshot.state)

    @staticmethod
    def _target_reached(snapshot: EvSnapshot) -> bool:
        if snapshot.soc_pct is None:
            return False
        return float(snapshot.soc_pct) >= float(snapshot.target_soc_pct) - 0.5

    @staticmethod
    def _max_by_fuse(config: HemsConfig, house: HouseState, phases: int) -> float:
        """Stroom die naast het huisverbruik onder de hoofdzekering past."""

        limit_a = effective_grid_limit_a(config)
        available_w = max(
            0.0,
            limit_a * max(1, int(config.grid.phases)) * max(1.0, float(config.grid.voltage_v))
            - max(0.0, float(house.baseload_w)),
        )
        return available_w / (max(1.0, float(config.ev.voltage_v)) * max(1, phases))

    @staticmethod
    def _surplus_w(config: HemsConfig, house: HouseState) -> float:
        """PV-overschot dat de EV mag gebruiken (na baseload en accu)."""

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
                max(0.0, -float(house.battery.power_w)) if house.battery is not None else 0.0
            )
            return max(0.0, export - discharge)
        return 0.0

    @staticmethod
    def _fixed_phase(config: HemsConfig, current_phases: int) -> int | None:
        """Slim en Snel gebruiken altijd de geconfigureerde 1/3-fase."""

        if not bool(config.ev.switch_phases):
            return None
        configured = int(config.ev.phases) if int(config.ev.phases) in (1, 3) else None
        if configured is None or current_phases not in (1, 3):
            return None
        return configured if configured != current_phases else None

    @staticmethod
    def _desired_phase(
        config: HemsConfig,
        current_phases: int,
        surplus_w: float,
        minimum: float,
    ) -> int | None:
        """Bepaal of een 1/3-fasewissel nodig is.

        Alleen in PV en PV+min; in Slim en Snel staat de fase vast op de
        configuratie. De drempel is de minimale 3-fase-laadstroom.
        """

        if EvMode(config.ev.mode) not in (EvMode.PV, EvMode.MIN_PV):
            return None
        if not bool(config.ev.switch_phases):
            return None
        if current_phases not in (1, 3):
            return None
        threshold_w = minimum * max(1.0, float(config.ev.voltage_v)) * 3.0
        if current_phases == 1 and surplus_w >= threshold_w * PHASE_UP_FACTOR:
            return 3
        if current_phases == 3 and surplus_w < threshold_w * PHASE_DOWN_FACTOR:
            return 1
        return None


__all__ = ["START_MARGIN_A", "STOP_MARGIN_A", "EvPolicy"]
