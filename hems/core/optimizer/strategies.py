"""Strategiepatroon voor de optimizer.

Er is één MILP-kern. Een strategie verandert uitsluitend:

* prijscoëfficiënten en boetes in de doelfunctie;
* harde versus zachte randvoorwaarden voor EV en warmtepomp;
* de gewenste eind-SoC van de accu.

Zo blijft het optimalisatieprobleem één lineair MILP en is het gedrag per
strategie expliciet en testbaar.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import ClassVar, Literal

import numpy as np
from numpy.typing import NDArray

from hems.core.domain import OptimizationParams, StrategyName

FloatArray = NDArray[np.float64]
BoolArray = NDArray[np.bool_]

TerminalSocMode = Literal["reserve", "start"]


@dataclass(frozen=True, slots=True)
class StrategyProfile:
    """Effectieve knoppen die de MILP-kern per strategie meekrijgt."""

    name: StrategyName
    import_price_factor: float = 1.0
    import_penalty_eur_kwh: float = 0.0
    export_price_factor: float = 1.0
    export_penalty_eur_kwh: float = 0.0
    peak_penalty_eur_kw: float = 0.0
    peak_target_w: float | None = None
    ev_deadline_hard: bool = True
    ev_soft_penalty_eur_kwh: float = 10.0
    thermal_hard: bool = False
    comfort_band_c: float = 1.0
    thermal_soft_penalty_eur_k_dt: float = 50.0
    terminal_soc_mode: TerminalSocMode = "reserve"
    reserve_floor_pct: float | None = None
    economy_weight: float = 1.0
    battery_no_export: bool = False
    max_power_blocks: bool = False
    degradation_multiplier: float = 1.0


class Strategy:
    """Basisstrategie; subklassen overschrijven alleen het profiel."""

    name: ClassVar[StrategyName]

    def profile(self, params: OptimizationParams) -> StrategyProfile:
        """Vertaal parameterwaarden naar een effectief strategieprofiel."""
        return StrategyProfile(
            name=self.name,
            peak_penalty_eur_kw=max(0.0, float(params.peak_penalty_eur_kw)),
            ev_deadline_hard=bool(params.ev_deadline_hard),
            ev_soft_penalty_eur_kwh=max(0.0, float(params.min_ev_energy_soft_penalty)),
            thermal_hard=False,
            comfort_band_c=max(0.1, float(params.comfort_band_c)),
            thermal_soft_penalty_eur_k_dt=max(0.0, float(params.soft_constraint_penalty_eur_kwh)),
            terminal_soc_mode="reserve",
            economy_weight=1.0,
        )


class CostMinimizationStrategy(Strategy):
    """Minimaliseer de netto energierekening; comfort is zacht."""

    name = StrategyName.COST_MINIMIZATION


class MaxPowerArbitrageStrategy(Strategy):
    """Laad en ontlaad de accu in blokken op maximaal vermogen.

    De MILP mag zelf bepalen *wanneer* een blok actief is, maar niet met een
    gedeeltelijk vermogen: per actief kwartier is de batterijstroom gelijk aan
    het maximum. Zo ontstaat het gewenste vol-laden/holden/vol-ontladen-patroon
    zonder dat de optimalisatie de accu over veel kwartieren uitsmeert.
    """

    name = StrategyName.MAX_POWER_ARBITRAGE

    def profile(self, params: OptimizationParams) -> StrategyProfile:
        return replace(super().profile(params), max_power_blocks=True)


class MaxSelfConsumptionStrategy(Strategy):
    """Stimuleer eigen verbruik door export extra te belasten.

    De exportopbrengst wordt niet kunstmatig verhoogd; in plaats daarvan komt
    er een boete per geëxporteerde kWh bovenop de marktprijs. De boete is
    ten minste 2 ct/kWh, zodat ook bij een zeer lage exportprijs (of een
    standaardgewicht van 0) eigen verbruik aantrekkelijker blijft dan
    terugleveren. Een expliciet ``self_consumption_weight_eur_kwh`` verhoogt
    die boete.
    """

    name = StrategyName.MAX_SELF_CONSUMPTION

    def profile(self, params: OptimizationParams) -> StrategyProfile:
        base = super().profile(params)
        return replace(
            base,
            export_penalty_eur_kwh=max(0.02, float(params.self_consumption_weight_eur_kwh)),
            battery_no_export=True,
        )


class SelfSufficiencyStrategy(Strategy):
    """Minimaliseer netimport in plaats van alleen de energierekening.

    Een vaste importboete van 1 EUR/kWh domineert de normale kwartierprijzen.
    Daardoor gaat de batterij vóór op eigen verbruik, ook als een kleine
    prijsprikkel haar zou laten wachten. De exportprijs blijft gewoon tellen.
    """

    name = StrategyName.SELF_SUFFICIENCY

    def profile(self, params: OptimizationParams) -> StrategyProfile:
        base = super().profile(params)
        return replace(base, import_penalty_eur_kwh=1.0)


class PeakGuardStrategy(Strategy):
    """Beperk de netpiek met een piekvariabele en een zware boete.

    De zekeringgrens is in de kern altijd hard. Deze strategie voegt een
    piekboete van ten minste 0,50 EUR/kW (500 EUR/MW) toe. Dat is groot
    ten opzichte van de energiekosten, maar houdt het MILP numeriek goed
    oplosbaar; een extreem grote boete leidt bij HiGHS tot een zwakke
    LP-relaxatie en onnodige wegtijd. Een expliciete, hogere
    ``peak_penalty_eur_kw`` wordt gerespecteerd.
    """

    name = StrategyName.PEAK_GUARD

    def profile(self, params: OptimizationParams) -> StrategyProfile:
        base = super().profile(params)
        return replace(
            base,
            peak_penalty_eur_kw=max(float(params.peak_penalty_eur_kw), 0.5),
        )


class BackupStrategy(Strategy):
    """Houd de accu op een veilige reserve voor stroomuitval."""

    name = StrategyName.BACKUP

    def profile(self, params: OptimizationParams) -> StrategyProfile:
        base = super().profile(params)
        return replace(
            base,
            terminal_soc_mode="start",
            reserve_floor_pct=50.0,
            battery_no_export=True,
        )


class BatteryHealthStrategy(Strategy):
    """Reken met een hogere degradatieprijs en dus minder cycli."""

    name = StrategyName.BATTERY_HEALTH

    def profile(self, params: OptimizationParams) -> StrategyProfile:
        base = super().profile(params)
        return replace(base, degradation_multiplier=5.0)


class ComfortStrategy(Strategy):
    """Comfort gaat vóór economie.

    Het EV-doel en de temperatuurband worden hard. De energiekosten wegen
    nog maar voor een kwart mee, zodat de solver niet bezuinigt ten koste
    van een koude woning of een niet-opgeladen auto.
    """

    name = StrategyName.COMFORT

    def profile(self, params: OptimizationParams) -> StrategyProfile:
        base = super().profile(params)
        return replace(
            base,
            ev_deadline_hard=True,
            ev_soft_penalty_eur_kwh=max(base.ev_soft_penalty_eur_kwh, 50.0),
            thermal_hard=True,
            thermal_soft_penalty_eur_k_dt=max(base.thermal_soft_penalty_eur_k_dt, 200.0),
            terminal_soc_mode="start",
            economy_weight=0.25,
        )


COST_MINIMIZATION = CostMinimizationStrategy()
MAX_SELF_CONSUMPTION = MaxSelfConsumptionStrategy()
SELF_SUFFICIENCY = SelfSufficiencyStrategy()
PEAK_GUARD = PeakGuardStrategy()
COMFORT = ComfortStrategy()
BACKUP = BackupStrategy()
BATTERY_HEALTH = BatteryHealthStrategy()
MAX_POWER_ARBITRAGE = MaxPowerArbitrageStrategy()

STRATEGIES: dict[StrategyName, Strategy] = {
    StrategyName.COST_MINIMIZATION: COST_MINIMIZATION,
    StrategyName.MAX_SELF_CONSUMPTION: MAX_SELF_CONSUMPTION,
    StrategyName.SELF_SUFFICIENCY: SELF_SUFFICIENCY,
    StrategyName.PEAK_GUARD: PEAK_GUARD,
    StrategyName.COMFORT: COMFORT,
    StrategyName.BACKUP: BACKUP,
    StrategyName.BATTERY_HEALTH: BATTERY_HEALTH,
    StrategyName.MAX_POWER_ARBITRAGE: MAX_POWER_ARBITRAGE,
}


def get_strategy(name: StrategyName | str) -> Strategy:
    """Geef de strategie bij *name*; onbekende namen vallen terug op kosten."""
    try:
        key = StrategyName(name)
    except ValueError:
        return COST_MINIMIZATION
    return STRATEGIES.get(key, COST_MINIMIZATION)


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
