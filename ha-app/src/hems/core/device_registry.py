"""Rol- en commandoregister voor alle geconfigureerde apparaten.

Dit is de eerste laag bovenop de bestaande AssetConfig: de planner blijft
voorlopig op config-ids werken, maar de rest van het systeem kan apparaten
voortaan op rol en contract aanspreken.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from ..config import HemsConfig
from ..plugins.contract import PluginManifest
from .domain import AssetConfig, AssetKind, Capability, CommandAction


class DeviceRole(StrEnum):
    GRID_METER = "grid_meter"
    BATTERY = "battery"
    EV_CHARGER = "ev_charger"
    PV_INVERTER = "pv_inverter"
    HEAT_PUMP = "heat_pump"
    SMART_LOAD = "smart_load"
    OTHER = "other"


ROLE_BY_KIND: dict[AssetKind, DeviceRole] = {
    AssetKind.GRID_METER: DeviceRole.GRID_METER,
    AssetKind.BATTERY: DeviceRole.BATTERY,
    AssetKind.EV_CHARGER: DeviceRole.EV_CHARGER,
    AssetKind.PV_INVERTER: DeviceRole.PV_INVERTER,
    AssetKind.HEAT_PUMP: DeviceRole.HEAT_PUMP,
    AssetKind.SMART_PLUG: DeviceRole.SMART_LOAD,
}

CAPABILITY_ACTIONS: dict[Capability, CommandAction] = {
    Capability.SET_POWER: CommandAction.SET_POWER,
    Capability.SET_CURRENT: CommandAction.SET_CURRENT,
    Capability.SET_ON_OFF: CommandAction.SET_ON_OFF,
    Capability.SET_CHARGING_PROFILE: CommandAction.SET_CHARGING_PROFILE,
    Capability.SET_SOC_TARGET: CommandAction.SET_SOC_TARGET,
    Capability.SET_PHASE_MODE: CommandAction.SET_PHASE_MODE,
    Capability.CURTAIL: CommandAction.CURTAIL,
    Capability.SG_READY: CommandAction.SG_READY,
}


@dataclass(frozen=True, slots=True)
class ActionContract:
    action: CommandAction
    modes: tuple[str, ...] = ()
    readback: bool = False
    notes: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "action": self.action.value,
            "modes": list(self.modes),
            "readback": self.readback,
            "notes": self.notes,
        }


@dataclass(frozen=True, slots=True)
class DeviceDescriptor:
    asset_id: str
    name: str
    kind: AssetKind
    role: DeviceRole
    adapter: str
    adapter_type: str
    primary: bool
    writable: bool
    phase: int | None
    priority: int
    capabilities: tuple[Capability, ...]
    contracts: tuple[ActionContract, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "asset_id": self.asset_id,
            "name": self.name,
            "kind": self.kind.value,
            "role": self.role.value,
            "adapter": self.adapter,
            "adapter_type": self.adapter_type,
            "primary": self.primary,
            "writable": self.writable,
            "phase": self.phase,
            "priority": self.priority,
            "capabilities": [capability.value for capability in self.capabilities],
            "contracts": [contract.as_dict() for contract in self.contracts],
        }


def _battery_modes(adapter_type: str) -> tuple[str, ...]:
    if adapter_type == "deye":
        return ("setpoint", "hold", "self_consumption")
    if adapter_type == "solis":
        return ("setpoint", "self_consumption")
    if adapter_type == "marstek":
        return ("setpoint", "hold")
    return ("setpoint",)


def battery_control_modes(adapter_type: str) -> tuple[str, ...]:
    """Accumodi die een adaptertype kent (publieke ingang voor de runtime)."""
    return _battery_modes(adapter_type)


class DeviceRegistry:
    """Statische, uit de config afgeleide registerlaag."""

    def __init__(
        self,
        config: HemsConfig,
        manifests: dict[str, PluginManifest] | None = None,
    ) -> None:
        self.config = config
        self._adapter_types = {adapter.id: adapter.type for adapter in config.adapters}
        self._manifests = manifests or {}
        self._descriptors = self._build()

    def _is_primary(self, asset: AssetConfig) -> bool:
        if asset.kind is AssetKind.BATTERY:
            return asset.id == self.config.battery.asset_id
        if asset.kind is AssetKind.EV_CHARGER:
            return asset.id == self.config.ev.asset_id
        if asset.kind is AssetKind.HEAT_PUMP:
            return asset.id == self.config.heat_pump.asset_id
        return False

    def _contracts(self, asset: AssetConfig) -> tuple[ActionContract, ...]:
        adapter_type = self._adapter_types.get(asset.adapter, "")
        manifest = self._manifests.get(adapter_type)
        if manifest is not None and manifest.commands:
            action_capabilities = {
                CommandAction.SET_POWER: Capability.SET_POWER,
                CommandAction.SET_CURRENT: Capability.SET_CURRENT,
                CommandAction.SET_ON_OFF: Capability.SET_ON_OFF,
                CommandAction.SET_CHARGING_PROFILE: Capability.SET_CHARGING_PROFILE,
                CommandAction.SET_SOC_TARGET: Capability.SET_SOC_TARGET,
                CommandAction.SET_PHASE_MODE: Capability.SET_PHASE_MODE,
                CommandAction.CURTAIL: Capability.CURTAIL,
                CommandAction.SG_READY: Capability.SG_READY,
            }
            explicit: list[ActionContract] = []
            for command in manifest.commands:
                capability = action_capabilities.get(command.action)
                if capability is not None and capability not in asset.capabilities:
                    continue
                explicit.append(
                    ActionContract(
                        command.action,
                        modes=command.modes,
                        readback=command.readback,
                        notes=command.notes,
                    )
                )
            if explicit:
                return tuple(explicit)
        contracts: list[ActionContract] = []
        for capability in asset.capabilities:
            action = CAPABILITY_ACTIONS.get(capability)
            if action is None:
                continue
            modes: tuple[str, ...] = ()
            readback = False
            if action is CommandAction.SET_POWER and asset.kind is AssetKind.BATTERY:
                modes = _battery_modes(adapter_type)
                readback = True
            elif action is CommandAction.SET_CURRENT:
                readback = Capability.MEASURE_PHASES in asset.capabilities
            elif action is CommandAction.CURTAIL:
                readback = Capability.MEASURE_POWER in asset.capabilities
            contracts.append(ActionContract(action, modes=modes, readback=readback))
        # SET_ON_OFF is soms een dead-man/SG-Ready-pad zonder aparte capability.
        if Capability.SG_READY in asset.capabilities and not any(
            contract.action is CommandAction.SG_READY for contract in contracts
        ):
            contracts.append(ActionContract(CommandAction.SG_READY, readback=False))
        return tuple(contracts)

    def _build(self) -> dict[str, DeviceDescriptor]:
        descriptors: dict[str, DeviceDescriptor] = {}
        for asset in self.config.assets:
            role = ROLE_BY_KIND.get(asset.kind, DeviceRole.OTHER)
            contracts = self._contracts(asset)
            descriptors[asset.id] = DeviceDescriptor(
                asset_id=asset.id,
                name=asset.name,
                kind=asset.kind,
                role=role,
                adapter=asset.adapter,
                adapter_type=self._adapter_types.get(asset.adapter, ""),
                primary=self._is_primary(asset),
                writable=bool(contracts),
                phase=asset.phase,
                priority=asset.priority,
                capabilities=tuple(asset.capabilities),
                contracts=contracts,
            )
        return descriptors

    def all(self) -> list[DeviceDescriptor]:
        return list(self._descriptors.values())

    def get(self, asset_id: str) -> DeviceDescriptor | None:
        return self._descriptors.get(asset_id)

    def by_role(self, role: DeviceRole) -> list[DeviceDescriptor]:
        return [descriptor for descriptor in self._descriptors.values() if descriptor.role is role]

    def primary(self, role: DeviceRole) -> DeviceDescriptor | None:
        return next((descriptor for descriptor in self.by_role(role) if descriptor.primary), None)

    def as_list(self) -> list[dict[str, Any]]:
        return [descriptor.as_dict() for descriptor in self.all()]


__all__ = [
    "ROLE_BY_KIND",
    "ActionContract",
    "DeviceDescriptor",
    "DeviceRegistry",
    "DeviceRole",
]
