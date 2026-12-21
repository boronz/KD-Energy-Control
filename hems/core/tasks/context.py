"""Context voor taken: één platte, getypeerde momentopname.

De context is de enige brug tussen de runtime en de taalevaluatie. Hij bevat
geen I/O en wordt één keer per evaluatieronde opgebouwd. Ontbrekende waarden
zijn ``None`` en nooit ``0``: een taak mag niet ingrijpen op basis van een
aanname.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from ..domain import (
    AssetKind,
    AssetState,
    HouseState,
    Plan,
    PriceSeries,
    PriceSlot,
    SafetyStatus,
)
from ..timeutil import UTC, ensure_utc

#: Een prijsverschil kleiner dan dit telt als "vlak" en levert niveau "normaal".
FLAT_SPAN_EUR_KWH = 0.03


@dataclass(frozen=True, slots=True)
class TaskContext:
    """Onveranderlijke momentopname voor de taalevaluatie."""

    now: datetime
    local: datetime
    values: dict[str, Any] = field(default_factory=dict)
    assets: dict[str, AssetState] = field(default_factory=dict)

    def get(self, name: str) -> Any:
        return self.values.get(name)

    def asset(self, asset_id: str) -> AssetState | None:
        return self.assets.get(asset_id)


def classify_price(
    current_eur_kwh: float,
    day_min_eur_kwh: float,
    day_max_eur_kwh: float,
    *,
    flat_span_eur_kwh: float = FLAT_SPAN_EUR_KWH,
) -> str:
    """Classificeer de prijs binnen de dagrange in vijf niveaus."""
    span = max(0.0, float(day_max_eur_kwh) - float(day_min_eur_kwh))
    if span <= 0.0 or span < max(0.0, flat_span_eur_kwh):
        return "normal"
    position = (float(current_eur_kwh) - float(day_min_eur_kwh)) / span
    if position <= 0.20:
        return "very_cheap"
    if position <= 0.40:
        return "cheap"
    if position <= 0.60:
        return "normal"
    if position <= 0.80:
        return "expensive"
    return "very_expensive"


def _slot_for(plan: Plan | None, now: datetime):
    if plan is None or not plan.slots:
        return None
    for slot in plan.slots:
        if slot.start <= now < slot.end:
            return slot
    return plan.first_slot


def _price_window(prices: PriceSeries, now: datetime, hours: int = 24) -> list[PriceSlot]:
    end = now + timedelta(hours=hours)
    window = [slot for slot in prices.slots if slot.end > now and slot.start < end]
    if len(window) >= 2:
        return window
    return [slot for slot in prices.slots if slot.end > now][:96]


def build_context(
    *,
    now: datetime,
    tz: ZoneInfo,
    house: HouseState,
    plan: Plan | None,
    prices: PriceSeries,
    safety: SafetyStatus,
    ev_mode: str,
    fuse_a: float,
    grid_phases: int,
) -> TaskContext:
    """Bouw de context uit de actuele runtime-toestand."""
    now = ensure_utc(now)
    local = now.astimezone(tz)
    values: dict[str, Any] = {}

    values["time.weekday"] = local.weekday()
    values["time.is_weekend"] = local.weekday() >= 5
    values["time.minute_of_day"] = local.hour * 60 + local.minute
    values["time.hour"] = local.hour
    values["time.local_time"] = local.strftime("%H:%M")

    window = _price_window(prices, now)
    current = prices.at(now)
    if current is not None:
        values["price.now_import_ct"] = current.import_ct_kwh
        values["price.now_export_ct"] = current.export_ct_kwh
        values["price.negative"] = current.is_negative
        values["price.source"] = current.source.value
    else:
        values["price.now_import_ct"] = None
        values["price.now_export_ct"] = None
        values["price.negative"] = None
        values["price.source"] = None
    if window:
        imports = [slot.import_eur_kwh for slot in window]
        exports = [slot.export_eur_kwh for slot in window]
        values["price.min_24h_ct"] = min(imports) * 100.0
        values["price.max_24h_ct"] = max(imports) * 100.0
        values["price.avg_24h_ct"] = (sum(imports) / len(imports)) * 100.0
        values["price.min_export_24h_ct"] = min(exports) * 100.0
        values["price.max_export_24h_ct"] = max(exports) * 100.0
        if current is not None:
            values["price.level"] = classify_price(
                current.import_eur_kwh, min(imports), max(imports)
            )
            values["price.rank_pct_24h"] = round(
                100.0 * sum(1 for value in imports if value <= current.import_eur_kwh) / len(imports),
                1,
            )
        else:
            values["price.level"] = None
            values["price.rank_pct_24h"] = None
        cheapest = min(window, key=lambda slot: slot.import_eur_kwh)
        values["price.cheapest_quarter_start"] = cheapest.start
        values["price.is_cheapest_quarter"] = bool(
            cheapest.start <= now < cheapest.end
        )
        future = [slot for slot in window if slot.start >= now]
        values["price.next_cheap_start"] = (
            min(future, key=lambda slot: slot.import_eur_kwh).start if future else None
        )
    else:
        for key in (
            "price.min_24h_ct",
            "price.max_24h_ct",
            "price.avg_24h_ct",
            "price.min_export_24h_ct",
            "price.max_export_24h_ct",
            "price.level",
            "price.rank_pct_24h",
            "price.cheapest_quarter_start",
            "price.next_cheap_start",
        ):
            values[key] = None
        values["price.is_cheapest_quarter"] = None

    battery = house.battery
    values["battery.online"] = bool(battery.online) if battery is not None else None
    values["battery.soc_pct"] = battery.soc_pct if battery is not None else None
    values["battery.power_w"] = battery.power_w if battery is not None else None
    values["battery.charging"] = (
        float(battery.power_w) > 50.0 if battery is not None else None
    )
    values["battery.discharging"] = (
        float(battery.power_w) < -50.0 if battery is not None else None
    )
    values["battery.reserve_pct"] = battery.reserve_soc_pct if battery is not None else None
    values["battery.reserve_reached"] = (
        float(battery.soc_pct) <= float(battery.reserve_soc_pct) + 0.5
        if battery is not None
        else None
    )
    values["battery.max_charge_w"] = battery.max_charge_w if battery is not None else None
    values["battery.max_discharge_w"] = battery.max_discharge_w if battery is not None else None

    ev = house.ev
    values["ev.connected"] = bool(ev.connected) if ev is not None else None
    values["ev.charging"] = bool(ev.charging) if ev is not None else None
    values["ev.soc_pct"] = ev.soc_pct if ev is not None else None
    values["ev.target_pct"] = ev.target_soc_pct if ev is not None else None
    values["ev.minimum_pct"] = ev.minimum_soc_pct if ev is not None else None
    values["ev.power_w"] = ev.power_w if ev is not None else None
    values["ev.current_a"] = ev.current_a if ev is not None else None
    values["ev.energy_needed_kwh"] = ev.energy_needed_kwh if ev is not None else None
    values["ev.mode"] = ev_mode
    values["ev.departure_in_min"] = (
        max(0.0, (ensure_utc(ev.departure) - now).total_seconds() / 60.0)
        if ev is not None and ev.departure is not None
        else None
    )
    values["ev.session_id"] = ev.session_id if ev is not None else None

    meter = house.meter
    values["grid.import_w"] = max(0.0, float(meter.net_power_w)) if meter is not None else None
    values["grid.export_w"] = max(0.0, -float(meter.net_power_w)) if meter is not None else None
    values["grid.max_phase_a"] = float(meter.max_current_a) if meter is not None else None
    values["grid.fuse_a"] = float(fuse_a)
    values["grid.phases"] = int(grid_phases)
    values["grid.headroom_a"] = float(safety.headroom_a)
    values["grid.dlb_active"] = bool(safety.dlb_active)
    values["grid.emergency_active"] = bool(safety.emergency_active)

    values["house.pv_w"] = float(house.pv_power_w)
    values["house.baseload_w"] = float(house.baseload_w)
    values["house.hp_w"] = (
        float(house.thermal.power_w) if house.thermal is not None else None
    )

    slot = _slot_for(plan, now)
    values["plan.available"] = plan is not None
    values["plan.feasible"] = bool(plan.feasible) if plan is not None else None
    values["plan.id"] = plan.plan_id if plan is not None else None
    values["plan.strategy"] = plan.strategy.value if plan is not None else None
    values["plan.ev_current_a"] = slot.ev_current_a if slot is not None else None
    values["plan.ev_power_w"] = slot.ev_power_w if slot is not None else None
    values["plan.battery_w"] = (
        float(slot.battery_charge_w) - float(slot.battery_discharge_w)
        if slot is not None
        else None
    )
    values["plan.reason"] = slot.reason.value if slot is not None else None
    values["plan.curtail_w"] = slot.curtail_w if slot is not None else None

    assets = {asset.asset_id: asset for asset in house.assets}
    if meter is not None:
        assets.setdefault("grid_meter", AssetState(asset_id="grid_meter", kind=AssetKind.GRID_METER))
    for asset_id, state in assets.items():
        values[f"asset.{asset_id}.online"] = bool(state.online)
        values[f"asset.{asset_id}.power_w"] = float(state.power_w)
        values[f"asset.{asset_id}.soc_pct"] = state.soc_pct

    return TaskContext(now=now, local=local, values=values, assets=assets)


def local_today(now: datetime, tz: ZoneInfo) -> datetime:
    """Begin van de lokale dag als UTC-tijdstip."""
    local = now.astimezone(tz)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return start.astimezone(UTC)


__all__ = ["FLAT_SPAN_EUR_KWH", "TaskContext", "build_context", "classify_price", "local_today"]
