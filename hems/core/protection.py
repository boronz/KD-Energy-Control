"""Thermische beveiliging van de netaansluiting.

Deze module is puur (geen I/O) en beschrijft de tijd-stroomkarakteristiek van
de hoofdbeveiliging. De planner gebruikt de planlimiet uit
:func:`hems.core.limits.planning_limit_a`; de DLB gebruikt later de curve om te
bepalen hoeveel en hoe lang er boven de nominale stroom mag worden gegaan.

De curven zijn een conservatieve benadering van de IEC-karakteristieken:

* B/C/D (IEC 60898-1, installatieautomaten): thermisch 1,13 x In niet trippen
  binnen 1 uur, 1,45 x In trippen binnen 1 uur; magnetisch B 3-5 x In,
  C 5-10 x In, D 10-20 x In.
* gG (IEC 60269, hoofdzekering): 1,25 x In langdurig toegestaan, 1,6 x In
  binnen ongeveer een uur.

De waarden zijn indicatief en conservatief; ze zijn geen vervanging van de
gegevens van de fabrikant van de beveiliging.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise
from typing import Any


@dataclass(frozen=True, slots=True)
class Curve:
    """Tijd-stroomkarakteristiek als (stroomfactor, trip tijd in s)-punten."""

    name: str
    #: Aflopend in tijd: (I/In, seconden tot uiterste trippen).
    points: tuple[tuple[float, float], ...]
    #: Magnetische ondergrens als factor van In (voor de volledigheid).
    magnetic_factor: float


_THERMAL_B_C_D = (
    (1.13, 7200.0),
    (1.45, 3600.0),
    (1.6, 1200.0),
    (2.0, 120.0),
    (2.5, 60.0),
    (3.0, 30.0),
    (4.0, 10.0),
)

CURVES: dict[str, Curve] = {
    "B": Curve("B", _THERMAL_B_C_D, magnetic_factor=3.0),
    "C": Curve("C", _THERMAL_B_C_D, magnetic_factor=5.0),
    "D": Curve("D", _THERMAL_B_C_D, magnetic_factor=10.0),
    "gG": Curve(
        "gG",
        (
            (1.25, 7200.0),
            (1.3, 5400.0),
            (1.45, 4200.0),
            (1.6, 3600.0),
            (2.0, 600.0),
            (2.5, 180.0),
            (3.0, 90.0),
            (4.0, 30.0),
            (5.0, 10.0),
            (6.0, 5.0),
        ),
        magnetic_factor=10.0,
    ),
}

#: Derating van de beveiliging bij omgevingstemperatuur (referentie 30 °C).
_AMBIENT_DERATING = (
    (0.0, 1.12),
    (10.0, 1.08),
    (20.0, 1.06),
    (25.0, 1.03),
    (30.0, 1.00),
    (35.0, 0.96),
    (40.0, 0.91),
    (45.0, 0.85),
    (50.0, 0.78),
)


def curve(name: str) -> Curve:
    """Geef de curve voor ``name`` (valt terug op B)."""

    return CURVES.get(str(name).strip(), CURVES["B"])


def ambient_factor(ambient_c: float) -> float:
    """Correctiefactor voor de effectieve nominale stroom bij ``ambient_c``."""

    value = float(ambient_c)
    if value <= _AMBIENT_DERATING[0][0]:
        return _AMBIENT_DERATING[0][1]
    if value >= _AMBIENT_DERATING[-1][0]:
        return _AMBIENT_DERATING[-1][1]
    for (temp_a, factor_a), (temp_b, factor_b) in pairwise(_AMBIENT_DERATING):
        if temp_a <= value <= temp_b:
            span = temp_b - temp_a
            if span <= 0:
                return factor_b
            ratio = (value - temp_a) / span
            return factor_a + (factor_b - factor_a) * ratio
    return 1.0


def effective_nominal_a(config: Any) -> float:
    """Nominale stroom van de beveiliging, gecorrigeerd voor omgeving."""

    return max(1.0, float(config.grid.fuse_a) * ambient_factor(config.grid.ambient_c))


def trip_time_s(config: Any, current_phase_a: float) -> float | None:
    """Conservatieve tijd tot trippen bij een aanhoudende fasecurrent.

    ``None`` betekent: volgens de curve geen thermische trip (onder de
    niet-trippende drempel). ``0.0`` betekent: direct/magnetisch trippen.
    """

    nominal = effective_nominal_a(config)
    factor = max(0.0, float(current_phase_a)) / nominal
    points = curve(config.grid.protection_curve).points
    if factor <= points[0][0]:
        return None
    if factor >= points[-1][0]:
        return 0.0
    for (factor_a, time_a), (factor_b, time_b) in pairwise(points):
        if factor_a <= factor <= factor_b:
            span = factor_b - factor_a
            if span <= 0:
                return time_b
            ratio = (factor - factor_a) / span
            return time_a + (time_b - time_a) * ratio
    return 0.0


def dlb_start_a(config: Any) -> float:
    """Fasecurrent waarbij de DLB begint bij te sturen (standaard fuse + 0,5 A)."""

    safety = getattr(config, "safety", None)
    configured = getattr(safety, "dlb_start_a", None) if safety is not None else None
    if configured is not None:
        return max(1.0, float(configured))
    return max(1.0, float(config.grid.fuse_a) + 0.5)


def emergency_cutoff_a(config: Any) -> float:
    """Fasecurrent waarbij de noodafschakeling EV en batterij op 0 zet."""

    safety = getattr(config, "safety", None)
    configured = getattr(safety, "emergency_cutoff_a", None) if safety is not None else None
    if configured is not None:
        return max(1.0, float(configured))
    return max(1.0, float(config.grid.fuse_a) + 2.0)


def emergency_release_a(config: Any) -> float:
    """Fasecurrent waaronder de noodafschakeling mag herstellen."""

    safety = config.safety
    margin = max(0.0, float(getattr(safety, "emergency_release_margin_a", 1.0)))
    return max(1.0, emergency_cutoff_a(config) - margin)


def allowed_current_a(config: Any, duration_s: float) -> float:
    """Hoogste fasecurrent die volgens de curve ``duration_s`` mag aanhouden."""

    nominal = effective_nominal_a(config)
    points = curve(config.grid.protection_curve).points
    if duration_s <= 0.0:
        return nominal * points[-1][0]
    if duration_s >= points[0][1]:
        return nominal * points[0][0]
    for (factor_a, time_a), (factor_b, time_b) in pairwise(points):
        if time_b <= duration_s <= time_a:
            span = time_a - time_b
            if span <= 0:
                return nominal * factor_b
            ratio = (duration_s - time_b) / span
            return nominal * (factor_b + (factor_a - factor_b) * ratio)
    return nominal * points[-1][0]


__all__ = [
    "CURVES",
    "Curve",
    "allowed_current_a",
    "ambient_factor",
    "curve",
    "dlb_start_a",
    "effective_nominal_a",
    "emergency_cutoff_a",
    "emergency_release_a",
    "trip_time_s",
]
