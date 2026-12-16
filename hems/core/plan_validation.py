"""Validatie van een optimizerplan tegen de device- en veiligheidscontracten."""

from __future__ import annotations

from ..config import HemsConfig
from .device_registry import DeviceRegistry, DeviceRole
from .domain import AssetKind, Plan, PlanSlot


def _battery_limits(config: HemsConfig) -> tuple[float, float, int]:
    assets = [asset for asset in config.assets if asset.kind is AssetKind.BATTERY and asset.enabled]
    max_charge = 0.0
    max_discharge = 0.0
    for asset in assets:
        max_charge += float(asset.limits.max_charge_w or config.battery.max_charge_w)
        max_discharge += float(asset.limits.max_discharge_w or config.battery.max_discharge_w)
    if not assets:
        max_charge = float(config.battery.max_charge_w)
        max_discharge = float(config.battery.max_discharge_w)
    return max_charge, max_discharge, len(assets)


def _slot_label(slot: PlanSlot) -> str:
    return slot.start.strftime("%H:%M")


def validate_plan(
    plan: Plan,
    config: HemsConfig,
    registry: DeviceRegistry | None = None,
    battery_max_soc_pct: float | None = None,
) -> list[str]:
    """Controleer een plan op onmogelijke of onveilige waarden."""
    issues: list[str] = []
    battery_assets = [asset for asset in config.assets if asset.kind is AssetKind.BATTERY and asset.enabled]
    max_charge, max_discharge, _battery_count = _battery_limits(config)
    effective_max_soc_pct = (
        battery_max_soc_pct
        if battery_max_soc_pct is not None
        else float(config.battery.max_soc_pct)
    )
    ev_assets = [asset for asset in config.assets if asset.kind is AssetKind.EV_CHARGER and asset.enabled]
    hp_assets = [asset for asset in config.assets if asset.kind is AssetKind.HEAT_PUMP and asset.enabled]
    max_hp = sum((float(asset.limits.max_power_w or config.heat_pump.max_power_w) for asset in hp_assets), 0.0)
    if not hp_assets:
        max_hp = float(config.heat_pump.max_power_w)
    registry = registry or DeviceRegistry(config)
    if battery_assets:
        descriptor = next(
            (item for item in registry.all() if item.role is DeviceRole.BATTERY),
            None,
        )
        if (
            descriptor is not None
            and descriptor.contracts
            and not any(contract.action.value == "set_power" for contract in descriptor.contracts)
        ):
            issues.append("Plan bevat batterijsturing zonder SET_POWER-contract.")
    for slot in plan.slots:
        label = _slot_label(slot)
        if slot.battery_charge_w < -0.01 or slot.battery_discharge_w < -0.01:
            issues.append(f"{label}: negatieve batterijwaarde in plan.")
        if slot.battery_charge_w > 0.01 and slot.battery_discharge_w > 0.01:
            issues.append(f"{label}: batterij laadt en ontlaadt tegelijk.")
        if slot.battery_charge_w > max_charge + 0.5:
            issues.append(
                f"{label}: batterijlaadvermogen {slot.battery_charge_w:.0f} W "
                f"boven contract {max_charge:.0f} W."
            )
        if slot.battery_discharge_w > max_discharge + 0.5:
            issues.append(
                f"{label}: batterijontlaadvermogen {slot.battery_discharge_w:.0f} W "
                f"boven contract {max_discharge:.0f} W."
            )
        if slot.soc_pct is not None and config.battery.enabled:
            if slot.soc_pct < config.battery.min_soc_pct - 0.5:
                issues.append(f"{label}: SoC {slot.soc_pct:.1f}% onder minimum.")
            if slot.soc_pct > effective_max_soc_pct + 0.5:
                issues.append(f"{label}: SoC {slot.soc_pct:.1f}% boven maximum.")
        if slot.ev_current_a < -0.01:
            issues.append(f"{label}: negatieve EV-stroom in plan.")
        if slot.ev_current_a > 0.01 and ev_assets:
            if slot.ev_current_a < float(config.ev.min_current_a) - 0.05:
                issues.append(
                    f"{label}: EV-stroom {slot.ev_current_a:.1f} A onder minimum "
                    f"{config.ev.min_current_a:.1f} A."
                )
            if slot.ev_current_a > float(config.ev.max_current_a) + 0.05:
                issues.append(
                    f"{label}: EV-stroom {slot.ev_current_a:.1f} A boven maximum "
                    f"{config.ev.max_current_a:.1f} A."
                )
        if slot.hp_power_w > max_hp + 1.0:
            issues.append(
                f"{label}: warmtepomp {slot.hp_power_w:.0f} W boven contract {max_hp:.0f} W."
            )
        if slot.hp_on and slot.hp_power_w <= 0.01:
            issues.append(f"{label}: warmtepomp staat aan zonder vermogen.")
        if slot.grid_import_w < -0.01 or slot.grid_export_w < -0.01:
            issues.append(f"{label}: negatieve netwaarde in plan.")
        if config.grid.max_import_w is not None and slot.grid_import_w > config.grid.max_import_w + 1.0:
            issues.append(f"{label}: netimport boven geconfigureerd maximum.")
        if config.grid.max_export_w is not None and slot.grid_export_w > config.grid.max_export_w + 1.0:
            issues.append(f"{label}: netexport boven geconfigureerd maximum.")
    return list(dict.fromkeys(issues))[:20]


__all__ = ["validate_plan"]
