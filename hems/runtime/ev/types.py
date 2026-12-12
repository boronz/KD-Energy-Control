"""Gedeelde modellen voor de EV-aansturing."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from ...core.domain import CommandResult, EvState


class EvMode(StrEnum):
    """De vijf ondersteunde laadmodi."""

    OFF = "off"
    PV = "pv"
    MIN_PV = "min_pv"
    SMART = "smart"
    FAST = "fast"


EV_MODES = tuple(mode.value for mode in EvMode)


class ChargerState(StrEnum):
    """Genormaliseerde laderstatus; adapters mogen deze zelf invullen."""

    DISCONNECTED = "disconnected"
    AUTH_REQUIRED = "auth_required"
    READY = "ready"
    CHARGING = "charging"
    FAULT = "fault"


class EvReason(StrEnum):
    """Nederlandstalige redenen; de UI toont ze één-op-één."""

    DISCONNECTED = "niet aangesloten"
    AUTH_REQUIRED = "laadpaal wacht op autorisatie"
    FAULT = "laadpaal niet beschikbaar"
    OFF = "uit"
    DLB = "DLB actief"
    FAST = "snel laden: maximaal beschikbaar"
    FAST_WAIT = "snel laden: maximaal beschikbaar; wacht op auto"
    TARGET_REACHED = "doel-SoC bereikt"
    SMART_CHARGE = "planner: laadblok"
    SMART_IDLE = "planner: geen laadblok"
    PV_CHARGE = "PV-overschot"
    PV_MIN = "minimum + PV-overschot"
    PV_WAIT = "wacht op PV-overschot"
    PV_STOP = "PV-overschot te laag"
    FUSE = "geen ruimte onder de hoofdzekering"
    PHASE_SWITCH = "fasewissel naar {phases}-fase"
    TASK_PAUSE = "taak: EV gepauzeerd"
    TASK_LIMIT = "taak: stroom begrensd"
    ERROR = "regelfout"


@dataclass(frozen=True)
class EvSnapshot:
    """Wat de policy van de lader en de auto weet."""

    state: ChargerState
    connected: bool
    charging: bool
    current_a: float
    power_w: float
    #: Gemeten/gerapporteerde fase-aantal (1 of 3); None = onbekend.
    phases: int | None
    #: Of ``phases`` echt gemeten/gecommandeerd is, of de configuratiefallback.
    phases_measured: bool
    soc_pct: float | None
    target_soc_pct: float

    @classmethod
    def from_ev(cls, ev: EvState | None) -> EvSnapshot:
        if ev is None:
            return cls(
                state=ChargerState.DISCONNECTED,
                connected=False,
                charging=False,
                current_a=0.0,
                power_w=0.0,
                phases=None,
                phases_measured=False,
                soc_pct=None,
                target_soc_pct=80.0,
            )
        return cls(
            state=normalize_charge_state(ev),
            connected=bool(ev.connected),
            charging=bool(ev.charging),
            current_a=float(ev.current_a or 0.0),
            power_w=float(ev.power_w or 0.0),
            phases=int(ev.phases) if ev.phases in (1, 3) and bool((ev.extra or {}).get("phases_measured")) else None,
            phases_measured=bool((ev.extra or {}).get("phases_measured")),
            soc_pct=ev.soc_pct,
            target_soc_pct=float(ev.target_soc_pct or 80.0),
        )


def normalize_charge_state(ev: EvState) -> ChargerState:
    """Bepaal de genormaliseerde laderstatus.

    Adapters mogen ``extra["charge_state"]`` zetten (aanbevolen). Voor de
    bestaande RAEDIAN-plugin blijft de Modbus-statuscode de terugvaloptie.
    """

    if not ev.connected:
        return ChargerState.DISCONNECTED
    extra = dict(getattr(ev, "extra", {}) or {})
    raw = str(extra.get("charge_state") or "").strip().lower()
    mapping = {
        "disconnected": ChargerState.DISCONNECTED,
        "auth_required": ChargerState.AUTH_REQUIRED,
        "pending_auth": ChargerState.AUTH_REQUIRED,
        "plugged_in_pending_auth": ChargerState.AUTH_REQUIRED,
        "ready": ChargerState.READY,
        "plugged_in_ready": ChargerState.READY,
        "vehicle_ready": ChargerState.READY,
        "charging": ChargerState.CHARGING,
        "fault": ChargerState.FAULT,
    }
    if raw in mapping:
        return mapping[raw]
    label = str(extra.get("status_label") or "").strip().lower()
    if "pending_auth" in label:
        return ChargerState.AUTH_REQUIRED
    if "fault" in label:
        return ChargerState.FAULT
    code = extra.get("status_code")
    if code is not None:
        try:
            code_int = int(code)
        except (TypeError, ValueError):
            code_int = -1
        if code_int == 1:
            return ChargerState.AUTH_REQUIRED
        if code_int in (3, 4):
            return ChargerState.CHARGING
        if code_int == 0:
            return ChargerState.DISCONNECTED
    if ev.charging:
        return ChargerState.CHARGING
    return ChargerState.READY


@dataclass(frozen=True)
class EvDecision:
    """Gewenste laadstroom en fase; ``current_a=None`` = geen commando."""

    current_a: float | None
    phase: int | None
    reason: EvReason
    state: ChargerState


class EvHardware(Protocol):
    """Minimale schrijf-interface die de actuator nodig heeft."""

    async def set_current(self, current_a: float, reason: str) -> CommandResult: ...

    async def set_phases(self, phases: int, reason: str) -> CommandResult: ...


__all__ = [
    "EV_MODES",
    "ChargerState",
    "EvDecision",
    "EvHardware",
    "EvMode",
    "EvReason",
    "EvSnapshot",
    "normalize_charge_state",
]
