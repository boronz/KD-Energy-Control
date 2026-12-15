"""Strategiepatroon voor de optimizer.

Er is één MILP-kern. Een strategie verandert uitsluitend:

* prijscoëfficiënten en boetes in de doelfunctie;
* harde versus zachte randvoorwaarden voor EV en warmtepomp;
* de gewenste eind-SoC van de accu.

Er zijn twee planner-modi: kosten minimaliseren en eigen verbruik
maximaliseren. De derde modus, ``off``, komt nooit bij de solver: de runtime
slaat de solve dan volledig over. Zo blijft het optimalisatieprobleem één
lineair MILP en is het gedrag per modus expliciet en testbaar.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import ClassVar

import numpy as np
from numpy.typing import NDArray

from hems.core.domain import OptimizationParams, StrategyName

FloatArray = NDArray[np.float64]
BoolArray = NDArray[np.bool_]


@dataclass(frozen=True, slots=True)
class StrategyProfile:
    """Effectieve knoppen die de MILP-kern per modus meekrijgt."""

    name: StrategyName
    export_penalty_eur_kwh: float = 0.0
    ev_deadline_hard: bool = True
    ev_soft_penalty_eur_kwh: float = 10.0
    comfort_band_c: float = 1.0
    thermal_soft_penalty_eur_k_dt: float = 50.0
    battery_no_export: bool = False
    #: De accu mag niet via HEMS-setpoints ontladen; het ontladen (eigen
    #: verbruik) wordt overgedragen aan de lokale regeling van de omvormer.
    battery_no_discharge: bool = False


class Strategy:
    """Basisstrategie; subklassen overschrijven alleen het profiel."""

    name: ClassVar[StrategyName]

    def profile(self, params: OptimizationParams) -> StrategyProfile:
        """Vertaal parameterwaarden naar een effectief strategieprofiel."""
        return StrategyProfile(
            name=self.name,
            ev_deadline_hard=bool(params.ev_deadline_hard),
            ev_soft_penalty_eur_kwh=max(0.0, float(params.min_ev_energy_soft_penalty)),
            comfort_band_c=max(0.1, float(params.comfort_band_c)),
            thermal_soft_penalty_eur_k_dt=max(0.0, float(params.soft_constraint_penalty_eur_kwh)),
        )


class CostMinimizationStrategy(Strategy):
    """Minimaliseer de netto energierekening; comfort is zacht."""

    name = StrategyName.COST_MINIMIZATION


class SelfConsumptionStrategy(Strategy):
    """Maximaliseer eigen verbruik: geen accu-export en een exportboete.

    De exportopbrengst wordt niet kunstmatig verhoogd; in plaats daarvan komt
    er een boete per geëxporteerde kWh bovenop de marktprijs. De boete is
    ten minste 2 ct/kWh, zodat ook bij een zeer lage exportprijs (of een
    standaardgewicht van 0) eigen verbruik aantrekkelijker blijft dan
    terugleveren. Een expliciet ``self_consumption_weight_eur_kwh`` verhoogt
    die boete.

    De fijnmazige accuregeling per kwartier (local-CT, hold onder de
    break-even-prijs en hold bij de accu-reserve) komt uit
    :mod:`hems.core.optimizer.battery_policy`.
    """

    name = StrategyName.SELF_CONSUMPTION

    def profile(self, params: OptimizationParams) -> StrategyProfile:
        base = super().profile(params)
        return replace(
            base,
            export_penalty_eur_kwh=max(0.02, float(params.self_consumption_weight_eur_kwh)),
            battery_no_export=True,
            battery_no_discharge=True,
        )


COST_MINIMIZATION = CostMinimizationStrategy()
SELF_CONSUMPTION = SelfConsumptionStrategy()

STRATEGIES: dict[StrategyName, Strategy] = {
    StrategyName.COST_MINIMIZATION: COST_MINIMIZATION,
    StrategyName.SELF_CONSUMPTION: SELF_CONSUMPTION,
}


def get_strategy(name: StrategyName | str) -> Strategy | None:
    """Geef de strategie bij *name*.

    ``off`` levert ``None``: de runtime hoort dan helemaal niet te rekenen.
    Onbekende namen vallen terug op kosten minimaliseren.
    """
    try:
        key = StrategyName(name)
    except ValueError:
        return COST_MINIMIZATION
    return STRATEGIES.get(key)


@dataclass(slots=True)
class DispatchResult:
    """Ontkoppelde dispatch die de engine naar een :class:`Plan` omzet.

    De MILP-kern en de heuristiek leveren allebei dit object. Daardoor is de
    omzetting naar het domeinmodel, inclusief afronding en kosten, op één
    plek geïmplementeerd.
    """

    grid_import_w: FloatArray
    grid_export_w: FloatArray
    battery_charge_w: FloatArray
    battery_discharge_w: FloatArray
    ev_power_w: FloatArray
    hp_power_w: FloatArray
    curtail_w: FloatArray
    ev_connected: BoolArray
    hp_on: BoolArray
    soc_pct: FloatArray | None = None
    ev_soc_pct: FloatArray | None = None
    feasible: bool = True
    solver: str = "cvxpy-HIGHS"
    warnings: list[str] = field(default_factory=list)
