"""Kaartcatalogus voor taken.

De catalogus is de *enige* plek waar taalkaarten worden gedefinieerd. Een taak
verwijst alleen naar een kaarttype en argumenten; de runtime kent geen
specifieke edgecase. Nieuwe functionaliteit toevoegen betekent normaal gesproken
een nieuwe kaart in deze catalogus, niet een nieuwe tak in de engine.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import Field, field_validator

from ..domain import AssetConfig, AssetKind, Capability, DomainModel
from .models import CardEffect, CardKind, Port, Task, TaskCard, TaskKind

ArgType = Literal["number", "integer", "boolean", "enum", "asset", "time", "weekdays", "text"]

_TIME = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

PRICE_LEVELS = ("very_cheap", "cheap", "normal", "expensive", "very_expensive")


class CardOption(DomainModel):
    value: str
    label: str


class CardArg(DomainModel):
    """Eén invoerveld op een kaart."""

    name: str
    label: str
    type: ArgType
    unit: str = ""
    min: float | None = None
    max: float | None = None
    default: Any = None
    options: list[CardOption] = Field(default_factory=list)
    required: bool = True
    help: str = ""
    #: Beperk de apparaatkeuze tot deze soorten.
    asset_kinds: list[AssetKind] = Field(default_factory=list)
    #: Vereiste capability voor een apparaatveld.
    capability: Capability | None = None


class CardSpec(DomainModel):
    """Definitie van een kaart in de catalogus."""

    type: str
    kind: CardKind
    effect: CardEffect | None = None
    label: str
    description: str = ""
    args: list[CardArg] = Field(default_factory=list)
    task_kinds: list[TaskKind] = Field(default_factory=lambda: [TaskKind.POLICY, TaskKind.EVENT])
    #: De kaart is alleen zinvol als dit apparaatsoort aanwezig is.
    requires_asset: AssetKind | None = None
    requires_capability: Capability | None = None
    #: Voorwaarde-kaarten ondersteunen "minstens X minuten".
    supports_for: bool = False

    @field_validator("type")
    @classmethod
    def _type(cls, value: str) -> str:
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,48}", value):
            raise ValueError("ongeldig kaarttype")
        return value


class TaskCapabilities(DomainModel):
    """Welke onderdelen van de installatie beschikbaar zijn voor taken."""

    ev: bool = False
    battery: bool = False
    heat_pump: bool = False
    plan: bool = True
    prices: bool = True
    heat_pump_control: bool = False


def _option(value: str, label: str) -> CardOption:
    return CardOption(value=value, label=label)


def _enum(name: str, label: str, options: list[CardOption], default: str | None = None) -> CardArg:
    return CardArg(
        name=name,
        label=label,
        type="enum",
        options=options,
        default=default or options[0].value,
    )


def _number(
    name: str,
    label: str,
    *,
    unit: str = "",
    minimum: float | None = None,
    maximum: float | None = None,
    default: float | None = None,
) -> CardArg:
    return CardArg(
        name=name,
        label=label,
        type="number",
        unit=unit,
        min=minimum,
        max=maximum,
        default=default,
    )


def _asset_arg(
    *,
    kinds: list[AssetKind],
    capability: Capability | None = None,
    label: str = "Apparaat",
) -> CardArg:
    return CardArg(
        name="asset",
        label=label,
        type="asset",
        asset_kinds=kinds,
        capability=capability,
    )


_PRICE_KIND = [
    _option("import", "Inkoopprijs"),
    _option("export", "Terugleverprijs"),
]


def _catalog() -> list[CardSpec]:
    """Bouw de volledige kaartcatalogus."""
    cards: list[CardSpec] = [
        # -- gebeurtenissen: prijs ------------------------------------------
        CardSpec(
            type="price_above",
            kind=CardKind.TRIGGER,
            label="Prijs stijgt boven",
            description="Vuur wanneer de prijs boven de drempel uitkomt.",
            task_kinds=[TaskKind.EVENT],
            args=[
                _number("ct", "Drempel", unit="ct/kWh", minimum=-100, maximum=500, default=25),
                _enum("price_kind", "Prijssoort", _PRICE_KIND, "import"),
            ],
        ),
        CardSpec(
            type="price_below",
            kind=CardKind.TRIGGER,
            label="Prijs daalt onder",
            description="Vuur wanneer de prijs onder de drempel zakt.",
            task_kinds=[TaskKind.EVENT],
            args=[
                _number("ct", "Drempel", unit="ct/kWh", minimum=-100, maximum=500, default=15),
                _enum("price_kind", "Prijssoort", _PRICE_KIND, "import"),
            ],
        ),
        CardSpec(
            type="price_negative",
            kind=CardKind.TRIGGER,
            label="Prijs wordt negatief",
            description="Vuur zodra de inkoopprijs onder nul komt.",
            task_kinds=[TaskKind.EVENT],
        ),
        CardSpec(
            type="price_level_changed",
            kind=CardKind.TRIGGER,
            label="Prijsniveau verandert",
            description="Vuur wanneer de prijs in een ander niveau terechtkomt.",
            task_kinds=[TaskKind.EVENT],
            args=[
                _enum(
                    "level",
                    "Niveau",
                    [_option(level, _level_label(level)) for level in PRICE_LEVELS]
                    + [_option("any", "Elk niveau")],
                    "any",
                )
            ],
        ),
        CardSpec(
            type="cheapest_quarter_start",
            kind=CardKind.TRIGGER,
            label="Goedkoopste kwartier begint",
            description="Vuur aan het begin van het goedkoopste kwartier van de komende 24 uur.",
            task_kinds=[TaskKind.EVENT],
        ),
        # -- gebeurtenissen: EV ---------------------------------------------
        CardSpec(
            type="ev_connected",
            kind=CardKind.TRIGGER,
            label="Auto wordt aangesloten",
            requires_asset=AssetKind.EV_CHARGER,
            task_kinds=[TaskKind.EVENT],
        ),
        CardSpec(
            type="ev_disconnected",
            kind=CardKind.TRIGGER,
            label="Auto wordt losgekoppeld",
            requires_asset=AssetKind.EV_CHARGER,
            task_kinds=[TaskKind.EVENT],
        ),
        CardSpec(
            type="ev_charging_started",
            kind=CardKind.TRIGGER,
            label="Auto begint met laden",
            requires_asset=AssetKind.EV_CHARGER,
            task_kinds=[TaskKind.EVENT],
        ),
        CardSpec(
            type="ev_charging_stopped",
            kind=CardKind.TRIGGER,
            label="Auto stopt met laden",
            requires_asset=AssetKind.EV_CHARGER,
            task_kinds=[TaskKind.EVENT],
        ),
        # -- gebeurtenissen: accu, net, zon, planning ------------------------
        CardSpec(
            type="battery_soc_above",
            kind=CardKind.TRIGGER,
            label="Accu-SoC stijgt boven",
            requires_asset=AssetKind.BATTERY,
            task_kinds=[TaskKind.EVENT],
            args=[_number("pct", "Waarde", unit="%", minimum=0, maximum=100, default=80)],
        ),
        CardSpec(
            type="battery_soc_below",
            kind=CardKind.TRIGGER,
            label="Accu-SoC daalt onder",
            requires_asset=AssetKind.BATTERY,
            task_kinds=[TaskKind.EVENT],
            args=[_number("pct", "Waarde", unit="%", minimum=0, maximum=100, default=30)],
        ),
        CardSpec(
            type="grid_import_above",
            kind=CardKind.TRIGGER,
            label="Netafname stijgt boven",
            task_kinds=[TaskKind.EVENT],
            args=[_number("w", "Vermogen", unit="W", minimum=0, maximum=100000, default=4000)],
        ),
        CardSpec(
            type="pv_above",
            kind=CardKind.TRIGGER,
            label="Zonproductie stijgt boven",
            task_kinds=[TaskKind.EVENT],
            args=[_number("w", "Vermogen", unit="W", minimum=0, maximum=50000, default=2000)],
        ),
        CardSpec(
            type="new_plan",
            kind=CardKind.TRIGGER,
            label="Nieuwe planning",
            description="Vuur telkens wanneer de planner een nieuw plan maakt.",
            task_kinds=[TaskKind.EVENT],
        ),
        CardSpec(
            type="plan_infeasible",
            kind=CardKind.TRIGGER,
            label="Planning onhaalbaar",
            task_kinds=[TaskKind.EVENT],
        ),
        CardSpec(
            type="dlb_active",
            kind=CardKind.TRIGGER,
            label="Zekeringbewaking grijpt in",
            description="Vuur wanneer de DLB actief wordt (vanaf de DLB-drempel, inclusief noodafschakeling).",
            task_kinds=[TaskKind.EVENT],
        ),
        # -- gebeurtenissen: tijd -------------------------------------------
        CardSpec(
            type="schedule_daily",
            kind=CardKind.TRIGGER,
            label="Elke dag om",
            description="Vuur één keer per dag op de gekozen lokale tijd.",
            task_kinds=[TaskKind.EVENT],
            args=[CardArg(name="time", label="Tijd", type="time", default="07:00")],
        ),
        CardSpec(
            type="schedule_interval",
            kind=CardKind.TRIGGER,
            label="Elke",
            description="Vuur met een vaste interval, uitgelijnd op de klok.",
            task_kinds=[TaskKind.EVENT],
            args=[CardArg(name="minutes", label="Minuten", type="integer", min=1, max=1440, default=15)],
        ),
        # -- voorwaarden: prijs ---------------------------------------------
        CardSpec(
            type="price_is_above",
            kind=CardKind.CONDITION,
            label="Prijs is hoger dan",
            supports_for=True,
            args=[
                _number("ct", "Drempel", unit="ct/kWh", minimum=-100, maximum=500, default=25),
                _enum("price_kind", "Prijssoort", _PRICE_KIND, "import"),
            ],
        ),
        CardSpec(
            type="price_is_below",
            kind=CardKind.CONDITION,
            label="Prijs is lager dan",
            supports_for=True,
            args=[
                _number("ct", "Drempel", unit="ct/kWh", minimum=-100, maximum=500, default=15),
                _enum("price_kind", "Prijssoort", _PRICE_KIND, "import"),
            ],
        ),
        CardSpec(
            type="price_level_is",
            kind=CardKind.CONDITION,
            label="Prijsniveau is",
            supports_for=True,
            args=[
                _enum(
                    "level",
                    "Niveau",
                    [_option(level, _level_label(level)) for level in PRICE_LEVELS],
                    "cheap",
                )
            ],
        ),
        # -- voorwaarden: tijd ----------------------------------------------
        CardSpec(
            type="time_window",
            kind=CardKind.CONDITION,
            label="Tijdvenster",
            description="Geldt tussen de gekozen lokale tijden; een venster over middernacht mag.",
            supports_for=True,
            args=[
                CardArg(name="start", label="Van", type="time", default="22:00"),
                CardArg(name="end", label="Tot", type="time", default="06:00"),
                CardArg(
                    name="days",
                    label="Dagen",
                    type="weekdays",
                    default=list(_WEEKDAYS),
                ),
            ],
        ),
        # -- voorwaarden: EV --------------------------------------------------
        CardSpec(
            type="ev_connected",
            kind=CardKind.CONDITION,
            label="Auto is aangesloten",
            requires_asset=AssetKind.EV_CHARGER,
        ),
        CardSpec(
            type="ev_charging",
            kind=CardKind.CONDITION,
            label="Auto is aan het laden",
            requires_asset=AssetKind.EV_CHARGER,
        ),
        CardSpec(
            type="ev_mode_is",
            kind=CardKind.CONDITION,
            label="Laadmodus is",
            requires_asset=AssetKind.EV_CHARGER,
            args=[
                _enum(
                    "mode",
                    "Modus",
                    [
                        _option("off", "Uit"),
                        _option("smart", "Slim"),
                        _option("fast", "Snel"),
                        _option("pv", "PV"),
                        _option("min_pv", "PV + minimum"),
                    ],
                    "fast",
                )
            ],
        ),
        CardSpec(
            type="ev_soc_above",
            kind=CardKind.CONDITION,
            label="Auto-SoC is hoger dan",
            requires_asset=AssetKind.EV_CHARGER,
            supports_for=True,
            args=[_number("pct", "Waarde", unit="%", minimum=0, maximum=100, default=80)],
        ),
        CardSpec(
            type="ev_soc_below",
            kind=CardKind.CONDITION,
            label="Auto-SoC is lager dan",
            requires_asset=AssetKind.EV_CHARGER,
            supports_for=True,
            args=[_number("pct", "Waarde", unit="%", minimum=0, maximum=100, default=50)],
        ),
        # -- voorwaarden: accu en net ----------------------------------------
        CardSpec(
            type="battery_soc_above",
            kind=CardKind.CONDITION,
            label="Accu-SoC is hoger dan",
            requires_asset=AssetKind.BATTERY,
            supports_for=True,
            args=[_number("pct", "Waarde", unit="%", minimum=0, maximum=100, default=80)],
        ),
        CardSpec(
            type="battery_soc_below",
            kind=CardKind.CONDITION,
            label="Accu-SoC is lager dan",
            requires_asset=AssetKind.BATTERY,
            supports_for=True,
            args=[_number("pct", "Waarde", unit="%", minimum=0, maximum=100, default=30)],
        ),
        CardSpec(
            type="battery_reserve_reached",
            kind=CardKind.CONDITION,
            label="Accu zit op de reserve",
            requires_asset=AssetKind.BATTERY,
        ),
        CardSpec(
            type="grid_phase_current_above",
            kind=CardKind.CONDITION,
            label="Fasestroom is hoger dan",
            supports_for=True,
            args=[_number("a", "Stroom", unit="A", minimum=0, maximum=100, default=20)],
        ),
        CardSpec(
            type="grid_dlb_active",
            kind=CardKind.CONDITION,
            label="Zekeringbewaking is actief",
            description=(
                "Waar zolang de DLB actief is (vanaf de DLB-drempel, inclusief "
                "noodafschakeling). Standaard schakelt de DLB zelf geen stekkers "
                "of warmtepomp; gebruik deze voorwaarde in een taak om dat zelf te doen."
            ),
            supports_for=True,
        ),
        CardSpec(
            type="grid_emergency_active",
            kind=CardKind.CONDITION,
            label="Noodafschakeling is actief",
            description=(
                "Waar tijdens de noodafschakeling en het herstel daarvan. Gebruik "
                "deze voorwaarde om een apparaat alleen bij de harde noodgrens uit "
                "te schakelen; daarna herstelt de taak de stand automatisch."
            ),
            supports_for=True,
        ),
        CardSpec(
            type="grid_headroom_below",
            kind=CardKind.CONDITION,
            label="Zekeringruimte is kleiner dan",
            supports_for=True,
            args=[_number("a", "Ruimte", unit="A", minimum=0, maximum=100, default=3)],
        ),
        CardSpec(
            type="pv_above",
            kind=CardKind.CONDITION,
            label="Zonproductie is hoger dan",
            supports_for=True,
            args=[_number("w", "Vermogen", unit="W", minimum=0, maximum=50000, default=2000)],
        ),
        # -- voorwaarden: planning en apparaten -------------------------------
        CardSpec(
            type="plan_says",
            kind=CardKind.CONDITION,
            label="Planning zegt",
            args=[
                _enum(
                    "state",
                    "Toestand",
                    [
                        _option("ev_charge", "auto laden"),
                        _option("ev_idle", "auto niet laden"),
                        _option("battery_charge", "accu laden"),
                        _option("battery_discharge", "accu ontladen"),
                        _option("curtail", "zon afregelen"),
                    ],
                    "ev_charge",
                )
            ],
        ),
        CardSpec(
            type="asset_online",
            kind=CardKind.CONDITION,
            label="Apparaat is online",
            args=[
                _asset_arg(
                    kinds=[
                        AssetKind.GRID_METER,
                        AssetKind.PV_INVERTER,
                        AssetKind.BATTERY,
                        AssetKind.EV_CHARGER,
                        AssetKind.HEAT_PUMP,
                        AssetKind.SMART_PLUG,
                    ]
                )
            ],
        ),
        CardSpec(
            type="asset_power_above",
            kind=CardKind.CONDITION,
            label="Apparaatvermogen is hoger dan",
            supports_for=True,
            args=[
                _asset_arg(
                    kinds=[AssetKind.SMART_PLUG, AssetKind.PV_INVERTER, AssetKind.HEAT_PUMP],
                    capability=Capability.MEASURE_POWER,
                ),
                _number("w", "Vermogen", unit="W", minimum=0, maximum=50000, default=1000),
            ],
        ),
        CardSpec(
            type="charging_active",
            kind=CardKind.CONDITION,
            label="Laadmoment actief",
            description=(
                "Waar wanneer de EV en/of de accu daadwerkelijk aan het laden zijn, "
                "bijvoorbeeld om een apparaat uit te schakelen tijdens piekmomenten. "
                "Korte onderbrekingen van minder dan 2 minuten tellen niet als stoppen."
            ),
            supports_for=True,
            args=[
                _enum(
                    "mode",
                    "Wanneer",
                    [
                        _option("ev", "EV is aan het laden"),
                        _option("battery", "Accu is aan het laden"),
                        _option("either", "EV of accu (één van beide)"),
                        _option("both", "EV én accu tegelijk"),
                    ],
                    "both",
                )
            ],
        ),
        # -- acties: beleid (aangehouden) -------------------------------------
        CardSpec(
            type="ev_set_current",
            kind=CardKind.ACTION,
            effect=CardEffect.SUSTAINED,
            label="Beperk EV-laadstroom tot",
            task_kinds=[TaskKind.POLICY],
            args=[_number("a", "Stroom", unit="A", minimum=0, maximum=64, default=10)],
        ),
        CardSpec(
            type="ev_pause",
            kind=CardKind.ACTION,
            effect=CardEffect.SUSTAINED,
            label="Pauzeer het laden",
            task_kinds=[TaskKind.POLICY],
        ),
        CardSpec(
            type="battery_hold",
            kind=CardKind.ACTION,
            effect=CardEffect.SUSTAINED,
            label="Houd de accu op 0 W",
            task_kinds=[TaskKind.POLICY],
        ),
        CardSpec(
            type="battery_set_power",
            kind=CardKind.ACTION,
            effect=CardEffect.SUSTAINED,
            label="Stuur de accu naar vermogen",
            description="Positief = laden, negatief = ontladen. Wordt binnen de veiligheidsgrenzen geklemd.",
            task_kinds=[TaskKind.POLICY],
            args=[_number("w", "Vermogen", unit="W", minimum=-25000, maximum=25000, default=0)],
        ),
        CardSpec(
            type="battery_no_discharge",
            kind=CardKind.ACTION,
            effect=CardEffect.SUSTAINED,
            label="Accu mag niet ontladen",
            task_kinds=[TaskKind.POLICY],
        ),
        CardSpec(
            type="hp_set_on",
            kind=CardKind.ACTION,
            effect=CardEffect.SUSTAINED,
            label="Warmtepomp aan / uit",
            description=(
                "Zolang de taak geldt, staat de warmtepomp in de gekozen stand; "
                "vervalt de voorwaarde, dan herstelt HEMS de stand. Alleen "
                "beschikbaar als de warmtepomp schakelbaar is."
            ),
            requires_asset=AssetKind.HEAT_PUMP,
            task_kinds=[TaskKind.POLICY],
            args=[_enum("on", "Stand", [_option("on", "Aan"), _option("off", "Uit")], "on")],
        ),
        CardSpec(
            type="plug_hold",
            kind=CardKind.ACTION,
            effect=CardEffect.SUSTAINED,
            label="Houd apparaat uit of aan",
            description=(
                "Zolang de taak geldt, blijft dit apparaat in de gekozen stand; "
                "vervalt de voorwaarde, dan gaat het automatisch terug."
            ),
            task_kinds=[TaskKind.POLICY],
            args=[
                _asset_arg(kinds=[AssetKind.SMART_PLUG], capability=Capability.SET_ON_OFF),
                _enum("on", "Stand", [_option("off", "Uit"), _option("on", "Aan")], "off"),
            ],
        ),
        # -- acties: planner-randvoorwaarden ----------------------------------
        CardSpec(
            type="ev_battery_support",
            kind=CardKind.ACTION,
            effect=CardEffect.PLANNER,
            label="Accu mag de auto ondersteunen",
            description=(
                "Uit betekent: de planner mag de accu niet laten ontladen om de auto te laden. "
                "De accu mag wel het huis blijven voeden."
            ),
            requires_asset=AssetKind.BATTERY,
            task_kinds=[TaskKind.POLICY],
            args=[_enum("allowed", "Toegestaan", [_option("no", "Nee"), _option("yes", "Ja")], "no")],
        ),
        CardSpec(
            type="battery_grid_charge",
            kind=CardKind.ACTION,
            effect=CardEffect.PLANNER,
            label="Accu van het net laden",
            description="Alleen toegestaan als netladen in de installatie is aangezet en bevestigd.",
            requires_asset=AssetKind.BATTERY,
            task_kinds=[TaskKind.POLICY],
            args=[_enum("allowed", "Toegestaan", [_option("no", "Nee"), _option("yes", "Ja")], "no")],
        ),
        CardSpec(
            type="battery_max_charge_price",
            kind=CardKind.ACTION,
            effect=CardEffect.PLANNER,
            label="Maximale laadprijs voor de accu",
            requires_asset=AssetKind.BATTERY,
            task_kinds=[TaskKind.POLICY],
            args=[_number("ct", "Prijs", unit="ct/kWh", minimum=0, maximum=500, default=20)],
        ),
        CardSpec(
            type="battery_reserve_until",
            kind=CardKind.ACTION,
            effect=CardEffect.PLANNER,
            label="Houd accu boven waarde tot",
            description="De accu zakt tot het gekozen tijdstip niet onder de waarde.",
            requires_asset=AssetKind.BATTERY,
            task_kinds=[TaskKind.POLICY],
            args=[
                _number("pct", "Reserve", unit="%", minimum=0, maximum=100, default=30),
                CardArg(name="time", label="Tot", type="time", default="21:00"),
            ],
        ),
        # -- acties: eenmalig --------------------------------------------------
        CardSpec(
            type="notify",
            kind=CardKind.ACTION,
            effect=CardEffect.EVENT,
            label="Stuur melding",
            task_kinds=[TaskKind.EVENT],
            args=[
                CardArg(name="message", label="Bericht", type="text", default="", required=True),
                _enum(
                    "level",
                    "Soort",
                    [_option("info", "Informatie"), _option("warning", "Waarschuwing")],
                    "info",
                ),
            ],
        ),
        CardSpec(
            type="plug_set_on",
            kind=CardKind.ACTION,
            effect=CardEffect.EVENT,
            label="Zet stekker",
            task_kinds=[TaskKind.EVENT],
            args=[
                _asset_arg(kinds=[AssetKind.SMART_PLUG], capability=Capability.SET_ON_OFF),
                _enum("on", "Stand", [_option("on", "Aan"), _option("off", "Uit")], "on"),
            ],
        ),
        CardSpec(
            type="asset_set_power",
            kind=CardKind.ACTION,
            effect=CardEffect.EVENT,
            label="Stuur apparaat naar vermogen",
            task_kinds=[TaskKind.EVENT],
            args=[
                _asset_arg(kinds=[AssetKind.SMART_PLUG], capability=Capability.SET_POWER),
                _number("w", "Vermogen", unit="W", minimum=0, maximum=25000, default=0),
            ],
        ),
    ]
    return cards


def _level_label(level: str) -> str:
    return {
        "very_cheap": "Zeer goedkoop",
        "cheap": "Goedkoop",
        "normal": "Normaal",
        "expensive": "Duur",
        "very_expensive": "Zeer duur",
    }.get(level, level)


CATALOG: dict[str, CardSpec] = {spec.type: spec for spec in _catalog()}


def get_card(card_type: str) -> CardSpec | None:
    return CATALOG.get(card_type)


def is_available(spec: CardSpec, capabilities: TaskCapabilities) -> bool:
    """Bepaal of een kaart zinvol is voor deze installatie."""
    if spec.type == "hp_set_on":
        return capabilities.heat_pump_control
    present = {
        AssetKind.EV_CHARGER: capabilities.ev,
        AssetKind.BATTERY: capabilities.battery,
        AssetKind.HEAT_PUMP: capabilities.heat_pump,
    }
    if spec.requires_asset is None:
        return True
    return present.get(spec.requires_asset, True)


def catalog_payload(capabilities: TaskCapabilities, assets: list[AssetConfig]) -> list[dict[str, Any]]:
    """Serialiseer de catalogus voor de UI, inclusief beschikbaarheid."""
    payload: list[dict[str, Any]] = []
    for spec in CATALOG.values():
        item = spec.model_dump(mode="json")
        item["available"] = is_available(spec, capabilities)
        item["assets"] = [
            {"id": asset.id, "name": asset.name, "kind": asset.kind.value}
            for asset in assets
            if not spec.requires_asset or asset.kind is spec.requires_asset
        ]
        payload.append(item)
    payload.sort(key=lambda item: (item["kind"], item["label"].lower()))
    return payload


def _arg_spec(spec: CardSpec, name: str) -> CardArg | None:
    return next((arg for arg in spec.args if arg.name == name), None)


def _check_asset(
    arg: CardArg,
    asset_id: str,
    assets: list[AssetConfig],
) -> str | None:
    asset = next((item for item in assets if item.id == asset_id), None)
    if asset is None:
        return f"onbekend apparaat {asset_id!r}"
    if arg.asset_kinds and asset.kind not in arg.asset_kinds:
        kinds = ", ".join(kind.value for kind in arg.asset_kinds)
        return f"{asset_id} is geen geschikt apparaat (nodig: {kinds})"
    if arg.capability is not None and arg.capability not in asset.capabilities:
        return f"{asset_id} ondersteunt {arg.capability.value} niet"
    return None


def validate_card(
    card: TaskCard,
    spec: CardSpec,
    assets: list[AssetConfig],
    task_kind: TaskKind,
) -> list[str]:
    """Valideer één kaart tegen de catalogus en de geconfigureerde apparaten."""
    errors: list[str] = []
    if task_kind not in spec.task_kinds:
        errors.append(f"kaart {spec.type!r} is niet beschikbaar in een {task_kind.value}-taak")
    if spec.kind is not CardKind.CONDITION and card.for_s is not None:
        errors.append(f"kaart {spec.type!r} ondersteunt geen minimale duur")
    if card.negate and spec.kind is not CardKind.CONDITION:
        errors.append(f"kaart {spec.type!r} kan niet omgekeerd worden")
    known = {arg.name for arg in spec.args}
    unknown = sorted(set(card.args) - known)
    if unknown:
        errors.append(f"onbekende instelling(en) voor {spec.type!r}: {', '.join(unknown)}")
    for arg in spec.args:
        if arg.name not in card.args:
            if arg.required and arg.default is None:
                errors.append(f"{spec.label}: {arg.label} ontbreekt")
            continue
        value = card.args[arg.name]
        errors.extend(_validate_value(spec.label, arg, value, assets))
    return errors


def _validate_value(label: str, arg: CardArg, value: Any, assets: list[AssetConfig]) -> list[str]:
    if arg.type in ("number", "integer"):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return [f"{label}: {arg.label} moet een getal zijn"]
        number = float(value)
        if arg.type == "integer" and number != int(number):
            return [f"{label}: {arg.label} moet een heel getal zijn"]
        if arg.min is not None and number < arg.min:
            return [f"{label}: {arg.label} moet minimaal {arg.min:g} zijn"]
        if arg.max is not None and number > arg.max:
            return [f"{label}: {arg.label} mag maximaal {arg.max:g} zijn"]
        return []
    if arg.type == "boolean":
        return [] if isinstance(value, bool) else [f"{label}: {arg.label} moet ja/nee zijn"]
    if arg.type == "enum":
        allowed = {option.value for option in arg.options}
        return [] if str(value) in allowed else [f"{label}: {arg.label} heeft een ongeldige waarde"]
    if arg.type == "asset":
        if not isinstance(value, str):
            return [f"{label}: {arg.label} moet een apparaat-id zijn"]
        error = _check_asset(arg, value, assets)
        return [f"{label}: {error}"] if error else []
    if arg.type == "time":
        if not isinstance(value, str) or not _TIME.match(value):
            return [f"{label}: {arg.label} moet een tijd zijn als HH:MM"]
        return []
    if arg.type == "weekdays":
        if not isinstance(value, list) or not value:
            return [f"{label}: {arg.label} moet minimaal één dag bevatten"]
        invalid = [day for day in value if day not in _WEEKDAYS]
        return [f"{label}: ongeldige dag {invalid[0]!r}"] if invalid else []
    if arg.type == "text":
        if not isinstance(value, str):
            return [f"{label}: {arg.label} moet tekst zijn"]
        if len(value) > 200:
            return [f"{label}: {arg.label} mag maximaal 200 tekens bevatten"]
        return [f"{label}: {arg.label} mag niet leeg zijn"] if arg.required and not value.strip() else []
    return [f"{label}: onbekend veldtype {arg.type}"]


def _allowed_ports(kind: CardKind) -> set[Port]:
    if kind is CardKind.CONDITION:
        return {Port.TRUE, Port.FALSE, Port.ERROR}
    return {Port.NEXT}


def validate_task(task: Task, assets: list[AssetConfig]) -> list[str]:
    """Valideer een volledige taak; geeft Nederlandse foutmeldingen terug."""
    errors: list[str] = []
    seen: set[str] = set()
    for node in task.nodes:
        if node.id in seen:
            errors.append(f"dubbel kaart-id {node.id!r}")
        seen.add(node.id)
        spec = get_card(node.type)
        if spec is None:
            errors.append(f"onbekend kaarttype {node.type!r}")
            continue
        errors.extend(validate_card(node, spec, assets, task.kind))

    trigger = task.trigger_node()
    for node in task.nodes:
        spec = get_card(node.type)
        if spec is None:
            continue
        if spec.kind is CardKind.TRIGGER and node.id != (trigger.id if trigger else ""):
            errors.append("een 'Als'-kaart kan alleen als start van een gebeurtenis worden gebruikt")
        for edge in (item for item in task.edges if item.source == node.id):
            if edge.port not in _allowed_ports(spec.kind):
                if spec.kind is CardKind.ACTION:
                    errors.append(f"kaart {node.type!r} hoort bij Dan")
                elif spec.kind is CardKind.CONDITION:
                    errors.append(f"kaart {node.type!r} hoort bij En")
                else:
                    errors.append(f"kaart {node.type!r} hoort bij Als")

    if task.kind is TaskKind.EVENT:
        if trigger is None:
            errors.append("een gebeurtenistaak heeft een 'Als'-kaart nodig")
        else:
            spec = get_card(trigger.type)
            if spec is not None and spec.kind is not CardKind.TRIGGER:
                errors.append("de startkaart van een gebeurtenis moet een 'Als'-kaart zijn")
    elif trigger is not None:
        errors.append("een beleidstaak gebruikt geen 'Als'-kaart")
    return errors


def parse_task_time(value: str) -> tuple[int, int]:
    match = _TIME.match(value)
    if not match:
        raise ValueError(f"ongeldige tijd {value!r}")
    return int(match.group(1)), int(match.group(2))


def next_occurrence(local_now: datetime, value: str) -> datetime:
    """Volgend lokaal moment voor HH:MM, vandaag of morgen."""
    hour, minute = parse_task_time(value)
    candidate = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= local_now:
        candidate += timedelta(days=1)
    return candidate


__all__ = [
    "CATALOG",
    "PRICE_LEVELS",
    "ArgType",
    "CardArg",
    "CardOption",
    "CardSpec",
    "TaskCapabilities",
    "catalog_payload",
    "get_card",
    "is_available",
    "next_occurrence",
    "parse_task_time",
    "validate_card",
    "validate_task",
]
