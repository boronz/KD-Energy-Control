"""Eenvoudige prijs- en EV-Hold-policy.

Deze module doet bewust één ding: bepalen of de thuisbatterij op Hold moet
tijdens een EV-laadsessie. De planner blijft verantwoordelijk voor het
batterijplan en de EV-schatting; deze policy is een beveiligings- en
gedragslaag daarbovenop.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from hems.core.timeutil import ensure_utc


class PriceLevel(StrEnum):
    VERY_CHEAP = "very_cheap"
    CHEAP = "cheap"
    NORMAL = "normal"
    EXPENSIVE = "expensive"
    VERY_EXPENSIVE = "very_expensive"


def classify_price(
    current_price: float,
    day_min: float,
    day_max: float,
    *,
    flat_span_eur_kwh: float = 0.03,
) -> PriceLevel:
    """Classificeer de prijs op basis van de positie in de dagrange."""
    span = max(0.0, float(day_max) - float(day_min))
    if span <= 0.0:
        return PriceLevel.NORMAL
    if span < max(0.0, float(flat_span_eur_kwh)):
        return PriceLevel.NORMAL
    position = (float(current_price) - float(day_min)) / span
    if position <= 0.20:
        return PriceLevel.VERY_CHEAP
    if position <= 0.40:
        return PriceLevel.CHEAP
    if position <= 0.60:
        return PriceLevel.NORMAL
    if position <= 0.80:
        return PriceLevel.EXPENSIVE
    return PriceLevel.VERY_EXPENSIVE


def is_cheap(level: PriceLevel) -> bool:
    return level in (PriceLevel.VERY_CHEAP, PriceLevel.CHEAP)


@dataclass(frozen=True, slots=True)
class PriceHoldDecision:
    active: bool
    reason: str
    level: PriceLevel | None
    manual_boost: bool
    grid_rewards_probable: bool
    ev_power_w: float
    current_price_eur_kwh: float | None
    day_min_eur_kwh: float | None
    day_max_eur_kwh: float | None


class PriceHoldPolicy:
    """State machine met hysterese voor batterij-Hold tijdens EV-laden."""

    def __init__(self, *, release_after_s: float = 45.0) -> None:
        self.release_after_s = max(1.0, float(release_after_s))
        self._active = False
        self._ev_stopped_since: datetime | None = None

    def update(
        self,
        now: datetime,
        *,
        ev_power_w: float,
        detect_power_w: float,
        stop_power_w: float,
        current_price: float | None,
        day_min: float | None,
        day_max: float | None,
        price_available: bool,
        manual_boost: bool,
        assist_active: bool,
        flat_span_eur_kwh: float = 0.03,
    ) -> PriceHoldDecision:
        now = ensure_utc(now)
        power = max(0.0, float(ev_power_w))
        detect = max(1.0, float(detect_power_w))
        stop = max(0.0, float(stop_power_w))
        level: PriceLevel | None = None
        if price_available and current_price is not None and day_min is not None and day_max is not None:
            level = classify_price(
                current_price,
                day_min,
                day_max,
                flat_span_eur_kwh=flat_span_eur_kwh,
            )
        if power >= detect:
            self._ev_stopped_since = None
            if not price_available:
                self._active = True
                return PriceHoldDecision(
                    True, "prijsdata ontbreekt; veilige Hold zolang EV laadt",
                    None, manual_boost, False, power, current_price, day_min, day_max,
                )
            if manual_boost and not assist_active:
                self._active = True
                return PriceHoldDecision(
                    True, "handmatige EV-boost; batterij Hold",
                    level, True, False, power, current_price, day_min, day_max,
                )
            if manual_boost and assist_active:
                self._active = False
                return PriceHoldDecision(
                    False, "handmatige EV-boost met accu-ondersteuning",
                    level, True, False, power, current_price, day_min, day_max,
                )
            if level is not None and is_cheap(level):
                self._active = False
                return PriceHoldDecision(
                    False, "EV laadt in goedkope zone; batterijplan volgt",
                    level, False, False, power, current_price, day_min, day_max,
                )
            self._active = True
            return PriceHoldDecision(
                True, "EV laadt buiten goedkope zone; vermoedelijk Grid Rewards",
                level, False, True, power, current_price, day_min, day_max,
            )
        if power > stop and self._active:
            self._ev_stopped_since = None
            return PriceHoldDecision(
                self._active, "EV laadt nog; Hold blijft actief",
                level, manual_boost, False, power, current_price, day_min, day_max,
            )
        if self._active:
            if self._ev_stopped_since is None:
                self._ev_stopped_since = now
            if (now - self._ev_stopped_since).total_seconds() < self.release_after_s:
                return PriceHoldDecision(
                    True, "EV gestopt; Hold wacht op hysterese",
                    level, manual_boost, False, power, current_price, day_min, day_max,
                )
        self._active = False
        self._ev_stopped_since = None
        return PriceHoldDecision(
            False, "geen EV-Hold", level, manual_boost, False,
            power, current_price, day_min, day_max,
        )

    def reset(self) -> None:
        self._active = False
        self._ev_stopped_since = None


__all__ = [
    "PriceHoldDecision",
    "PriceHoldPolicy",
    "PriceLevel",
    "classify_price",
    "is_cheap",
]
