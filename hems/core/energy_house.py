"""Actuele energiestromen en dagtotalen voor het Energiehuis-overzicht.

De module is puur en read-only. De API combineert de live ``HouseState`` met
de afgeronde kwartierintervallen en toerekeningen uit het grootboek. De
frontend gebruikt dezelfde waarden voor de pijpen, tekstwolken en het
apparatenpaneel.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .domain import AssetConfig, AssetKind, AssetState, HouseState
from .timeutil import UTC, ensure_utc, parse_datetime


def _enabled_assets(config: Any, *kinds: AssetKind) -> list[AssetConfig]:
    return [
        asset
        for asset in config.assets
        if asset.enabled and asset.kind in kinds
    ]


def _round(value: float | None, digits: int = 1) -> float | None:
    if value is None:
        return None
    return round(float(value), digits)


def _smart_plug_power(state: AssetState | None) -> tuple[float | None, bool]:
    """Geef het gemeten stopcontactvermogen en of die meting echt bestaat.

    De Home Assistant-adapter zet ``extra["plug_power_w"]`` altijd, ook als er
    geen vermogensentiteit is gekoppeld. In dat geval is ``None`` expliciet
    "geen meting" en mag de standaardwaarde 0 W niet als meting doorgaan.
    """

    if state is None:
        return None, False
    if "plug_power_w" in state.extra:
        raw = state.extra.get("plug_power_w")
        if raw is None:
            return None, False
        try:
            return max(0.0, float(raw)), True
        except (TypeError, ValueError):
            return None, False
    if state.power_w is None:
        return None, False
    try:
        return max(0.0, float(state.power_w)), True
    except (TypeError, ValueError):
        return None, False


def _switch_on(state: AssetState | None) -> bool | None:
    if state is None:
        return None
    raw = state.extra.get("switch_on")
    if isinstance(raw, bool):
        return raw
    return None


def _number(row: dict[str, Any], key: str) -> float:
    raw = row.get(key)
    if raw is None:
        return 0.0
    try:
        return max(0.0, float(raw))
    except (TypeError, ValueError):
        return 0.0


def _interval_end(row: dict[str, Any]) -> datetime | None:
    raw = row.get("interval_end")
    if raw is None:
        return None
    try:
        return parse_datetime(raw)
    except (TypeError, ValueError):
        return None


def appliance_layout(count: int) -> dict[str, int]:
    """Bepaal kolommen, rijen en zichtbare apparaten voor het paneel.

    Het paneel gebruikt altijd twee kolommen. Het aantal rijen volgt de
    afgesproken staffel: 0-6 apparaten → 3 rijen, 7-8 → 4 rijen, 9-10 → 5
    rijen. Boven de tien apparaten blijven de eerste tien zichtbaar en telt de
    rest als "meer".
    """

    safe_count = max(0, int(count))
    if safe_count <= 6:
        rows = 3
    elif safe_count <= 8:
        rows = 4
    elif safe_count <= 10:
        rows = 5
    else:
        rows = 5
    visible = min(safe_count, 10)
    return {
        "columns": 2,
        "rows": rows,
        "panel": rows,
        "visible": visible,
        "hidden": max(0, safe_count - visible),
    }


def build_energy_house(
    house: HouseState,
    config: Any,
    *,
    intervals: list[dict[str, Any]] | None = None,
    allocations: list[dict[str, Any]] | None = None,
    as_of: datetime | None = None,
) -> dict[str, Any]:
    """Bouw de Energiehuis-payload uit live status en grootboekdata."""

    intervals = intervals or []
    allocations = allocations or []
    now = ensure_utc(as_of or house.now or datetime.now(UTC))
    # Dagtotalen lopen alleen tot en met het laatste afgeronde kwartier. De
    # winkel levert normaal alleen afgeronde rijen, maar een lopend of toekomstig
    # interval mag de cutoff en de totalen nooit beïnvloeden.
    intervals = [
        row for row in intervals if (end := _interval_end(row)) is None or end <= now
    ]

    pv_assets = _enabled_assets(config, AssetKind.PV_INVERTER)
    grid_assets = _enabled_assets(config, AssetKind.GRID_METER)
    battery_assets = _enabled_assets(config, AssetKind.BATTERY)
    ev_assets = _enabled_assets(config, AssetKind.EV_CHARGER)
    heat_pump_assets = _enabled_assets(config, AssetKind.HEAT_PUMP)
    plug_assets = _enabled_assets(config, AssetKind.SMART_PLUG)

    configured = {
        "solar": bool(pv_assets),
        "grid": bool(grid_assets),
        "battery": bool(battery_assets) and bool(getattr(config.battery, "enabled", True)),
        "ev": bool(ev_assets) and bool(getattr(config.ev, "enabled", True)),
        # De runtime meet een warmtepomp ook als besturen uit staat
        # (alleen-lezen pompen); de kaart moet die meting dan meenemen, anders
        # valt het warmtepompverbruik ten onrechte in de restpost.
        "heat_pump": bool(heat_pump_assets) or house.thermal is not None,
        "appliances": bool(plug_assets),
    }
    configured["any"] = any(configured.values())

    # -- actuele meetwaarden -------------------------------------------------
    meter = house.meter if configured["grid"] else None
    grid_w = meter.net_power_w if meter is not None else None
    grid_import_w = meter.power_import_w if meter is not None else None
    grid_export_w = meter.power_export_w if meter is not None else None

    solar_w = max(0.0, float(house.pv_power_w)) if configured["solar"] else None

    battery = house.battery if configured["battery"] else None
    battery_w = battery.power_w if battery is not None else None
    battery_soc = battery.soc_pct if battery is not None else None
    battery_charge_w = max(0.0, battery_w) if battery_w is not None else None
    battery_discharge_w = max(0.0, -battery_w) if battery_w is not None else None

    ev = house.ev if configured["ev"] else None
    ev_w = ev.power_w if ev is not None else None

    thermal = house.thermal if configured["heat_pump"] else None
    heat_pump_w = thermal.power_w if thermal is not None else None

    states_by_id = {state.asset_id: state for state in house.assets}
    appliance_rows: list[dict[str, Any]] = []
    measured_plug_total_w = 0.0
    any_plug_measurement_missing = False
    for asset in plug_assets:
        state = states_by_id.get(asset.id)
        power_w, power_available = _smart_plug_power(state)
        if power_available and power_w is not None:
            measured_plug_total_w += power_w
        else:
            any_plug_measurement_missing = True
        appliance_rows.append(
            {
                "id": asset.id,
                "name": asset.name,
                "kind": asset.kind.value,
                "power_w": _round(power_w, 1) if power_available else None,
                "today_kwh": None,  # wordt hieronder gevuld
                "power_available": bool(power_available),
                "today_kwh_available": False,
                "online": bool(state.online) if state is not None else False,
                "switch_on": _switch_on(state),
            }
        )

    appliance_w = measured_plug_total_w if configured["appliances"] else None

    ev_measured_w = ev.power_w if ev is not None else None
    hp_measured_w = thermal.power_w if thermal is not None else None
    home_available = meter is not None
    if home_available:
        home_w = (
            float(house.baseload_w)
            + float(ev_measured_w or 0.0)
            + float(hp_measured_w or 0.0)
        )
        home_w = max(0.0, home_w)
    else:
        home_w = None

    ev_measurement_missing = bool(configured["ev"] and ev is None)
    hp_measurement_missing = bool(configured["heat_pump"] and thermal is None)
    current_estimated = (
        ev_measurement_missing
        or hp_measurement_missing
        or any_plug_measurement_missing
    )
    if home_w is None:
        overige_w = None
    else:
        residual = (
            home_w
            - float(ev_measured_w or 0.0)
            - float(hp_measured_w or 0.0)
            - measured_plug_total_w
        )
        overige_w = max(0.0, residual)

    # -- dagtotalen tot en met het laatste afgeronde kwartier ----------------
    totals = {
        "grid_import_kwh": 0.0,
        "grid_export_kwh": 0.0,
        "solar_kwh": 0.0,
        "battery_charge_kwh": 0.0,
        "battery_discharge_kwh": 0.0,
        "ev_kwh": 0.0,
        "heat_pump_kwh": 0.0,
    }
    until: datetime | None = None
    for row in intervals:
        totals["grid_import_kwh"] += _number(row, "grid_import_kwh")
        totals["grid_export_kwh"] += _number(row, "grid_export_kwh")
        totals["solar_kwh"] += _number(row, "solar_kwh")
        totals["battery_charge_kwh"] += _number(row, "battery_charge_kwh")
        totals["battery_discharge_kwh"] += _number(row, "battery_discharge_kwh")
        totals["ev_kwh"] += _number(row, "ev_kwh")
        totals["heat_pump_kwh"] += _number(row, "heat_pump_kwh")
        end = _interval_end(row)
        if end is not None and (until is None or end > until):
            until = end

    home_kwh = max(
        0.0,
        totals["grid_import_kwh"]
        + totals["solar_kwh"]
        + totals["battery_discharge_kwh"]
        - totals["grid_export_kwh"]
        - totals["battery_charge_kwh"],
    )
    day_available = bool(intervals)
    allocation_totals: dict[str, float] = {}
    for row in allocations:
        asset_id = str(row.get("asset_id") or "")
        if asset_id in {asset.id for asset in plug_assets}:
            allocation_totals[asset_id] = allocation_totals.get(asset_id, 0.0) + _number(
                row, "total_kwh"
            )

    appliance_kwh_total = 0.0
    any_appliance_today_missing = False
    for appliance in appliance_rows:
        has_allocation = appliance["id"] in allocation_totals
        day_value_available = day_available and (
            has_allocation or bool(appliance["power_available"])
        )
        if day_value_available:
            today_value = allocation_totals.get(appliance["id"], 0.0)
            appliance["today_kwh"] = round(today_value, 3)
            appliance["today_kwh_available"] = True
            appliance_kwh_total += today_value
        else:
            appliance["today_kwh"] = None
            appliance["today_kwh_available"] = False
            if day_available:
                any_appliance_today_missing = True

    day_estimated = current_estimated or any_appliance_today_missing
    if day_available:
        day_residual = (
            home_kwh
            - totals["ev_kwh"]
            - totals["heat_pump_kwh"]
            - appliance_kwh_total
        )
        overige_kwh = max(0.0, day_residual)
    else:
        overige_kwh = None

    layout = appliance_layout(len(plug_assets))
    return {
        "as_of": now.isoformat(),
        "configured": configured,
        "current": {
            "grid_w": _round(grid_w, 1),
            "grid_import_w": _round(grid_import_w, 1),
            "grid_export_w": _round(grid_export_w, 1),
            "solar_w": _round(solar_w, 1),
            "battery_w": _round(battery_w, 1),
            "battery_charge_w": _round(battery_charge_w, 1),
            "battery_discharge_w": _round(battery_discharge_w, 1),
            "battery_soc_pct": _round(battery_soc, 1),
            "ev_w": _round(ev_w, 1),
            "heat_pump_w": _round(heat_pump_w, 1),
            "appliance_w": _round(appliance_w, 1),
            "home_w": _round(home_w, 1),
        },
        "today": {
            "until": until.isoformat() if until is not None else None,
            "grid_import_kwh": round(totals["grid_import_kwh"], 3),
            "grid_export_kwh": round(totals["grid_export_kwh"], 3),
            "solar_kwh": round(totals["solar_kwh"], 3),
            "battery_charge_kwh": round(totals["battery_charge_kwh"], 3),
            "battery_discharge_kwh": round(totals["battery_discharge_kwh"], 3),
            "ev_kwh": round(totals["ev_kwh"], 3),
            "heat_pump_kwh": round(totals["heat_pump_kwh"], 3),
            "appliance_kwh": round(appliance_kwh_total, 3),
            "home_kwh": round(home_kwh, 3),
        },
        "overige": {
            "power_w": _round(overige_w, 1),
            "today_kwh": _round(overige_kwh, 3),
            "power_available": overige_w is not None,
            "today_kwh_available": overige_kwh is not None,
            "estimated": bool(day_estimated),
        },
        "appliances": appliance_rows,
        "layout": layout,
    }
