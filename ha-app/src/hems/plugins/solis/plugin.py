"""Solis omvormerplugin.

Ondersteunt de S5- en S6-families, 1- en 3-fase, via Modbus TCP (S2-WL-ST
WiFi/LAN-stick) of RS485 (9600 8N1). Remote Dispatch wordt alleen aangeboden
wanneer register 34502 = 0xAA55; de oude RC-registers zijn een expliciete,
experimentele optie.
"""

from __future__ import annotations

import contextlib
from typing import Any
from zoneinfo import ZoneInfo

from ...adapters.base import Adapter
from ...config import HemsConfig
from ...core.domain import AssetConfig, AssetKind, AssetLimits, Capability, CommandAction
from ...core.timeutil import DEFAULT_TZ
from ..contract import DeviceCategory, DevicePlugin, PluginCommandContract, PluginManifest
from .adapter import SolisAdapter
from .identity import read_identity
from .profiles import INPUT_BLOCKS, decode
from .transports import build_transport

MODEL_OPTIONS = [
    {"id": "auto", "label": "Automatisch detecteren"},
    {"id": "s5", "label": "S5 (2020+)"},
    {"id": "s6", "label": "S6"},
]


def _float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "ja", "on", "aan"}
    if value is None:
        return default
    return bool(value)


class SolisPlugin(DevicePlugin):
    manifest = PluginManifest(
        id="solis",
        name="Solis omvormers",
        vendor="Ginlong Solis",
        version="1.0.0",
        description=(
            "Solis S5/S6 hybride omvormers vanaf 2020, 1- en 3-fase, via "
            "Modbus TCP (S2-WL-ST) of RS485. Leest standaard alleen; Remote "
            "Dispatch wordt pas na 34502-detectie en expliciete opt-in gebruikt."
        ),
        kinds=(AssetKind.PV_INVERTER, AssetKind.BATTERY, AssetKind.GRID_METER),
        categories=(DeviceCategory.HYBRID_INVERTER,),
        models=MODEL_OPTIONS,
        transports=[
            {"id": "modbus_tcp", "label": "Modbus TCP — S2-WL-ST WiFi/LAN-stick", "default_port": 502},
            {"id": "modbus_rtu", "label": "RS485 — Waveshare/ESP32 gateway", "default_port": 0},
        ],
        capabilities=(
            Capability.MEASURE_POWER,
            Capability.MEASURE_ENERGY,
            Capability.READ_SOC,
            Capability.READ_TEMPERATURE,
            Capability.SET_POWER,
        ),
        commands=(
            PluginCommandContract(
                action=CommandAction.SET_POWER,
                modes=("setpoint", "self_consumption"),
                readback=True,
            ),
        ),
        discovery=False,
        docs_url="https://github.com/boronz/KD-Energy-Control/blob/main/docs/PLUGINS.md",
        option_schema={
            "transport": {
                "type": "string",
                "label": "Verbinding",
                "enum": ["modbus_tcp", "modbus_rtu"],
                "default": "modbus_tcp",
            },
            "host": {
                "type": "string",
                "label": "IP-adres / host (TCP)",
                "help": "Alleen nodig bij de WiFi/LAN-stick of RS485-naar-Ethernet gateway.",
            },
            "port": {"type": "integer", "label": "TCP-poort", "default": 502},
            "serial_port": {
                "type": "string",
                "label": "RS485-poort",
                "help": "Bijvoorbeeld /dev/ttyUSB0 of COM3.",
            },
            "baudrate": {"type": "integer", "label": "RS485 baudrate", "default": 9600},
            "unit_id": {"type": "integer", "label": "Modbus unit-id", "default": 1},
            "timeout_s": {"type": "number", "label": "Timeout (s)", "default": 5},
            "interval_s": {"type": "number", "label": "Pollinterval (s)", "default": 5},
            "profile": {
                "type": "string",
                "label": "Model",
                "enum": ["auto", "s5", "s6"],
                "default": "auto",
            },
            "control_enabled": {
                "type": "boolean",
                "label": "Batterijbesturing (Remote Mode)",
                "default": False,
                "help": "Standaard uit. Alleen aanzetten na een geslaagde preview en hardwaretest.",
            },
            "remote_mode": {
                "type": "string",
                "label": "Remote-modus",
                "enum": ["auto", "dispatch", "legacy"],
                "default": "auto",
                "help": "Auto gebruikt moderne Remote Dispatch (34502); legacy is alleen voor oude S5-firmware.",
            },
            "battery_capacity_kwh": {"type": "number", "label": "Batterijcapaciteit (kWh)", "default": 10.0},
            "battery_max_charge_w": {"type": "number", "label": "Max. laadvermogen (W)", "default": 5000},
            "battery_max_discharge_w": {"type": "number", "label": "Max. ontlaadvermogen (W)", "default": 5000},
            "battery_min_soc_pct": {"type": "number", "label": "Min. SOC (%)", "default": 10},
            "battery_max_soc_pct": {"type": "number", "label": "Max. SOC (%)", "default": 100},
            "battery_reserve_soc_pct": {"type": "number", "label": "Reserve-SOC (%)", "default": 10},
            "ct_as_grid_meter": {
                "type": "boolean",
                "label": "Solis AC-gridpoort als netmeter",
                "default": False,
                "help": "Alleen aanzetten als de Solis de hoofdvoeding/CT meet.",
            },
        },
    )

    async def preview(self, options: dict[str, Any]) -> dict[str, Any]:
        transport = build_transport(options)
        try:
            await transport.start()
            identity = await read_identity(transport)
            raw: dict[int, int] = {}
            failed: list[str] = []
            for address, count, label in INPUT_BLOCKS:
                with contextlib.suppress(Exception):
                    block = await transport.read_input(address, count)
                    for offset, value in enumerate(block):
                        raw[address + offset] = int(value)
                if address not in raw:
                    failed.append(label)
            if not raw:
                return {"ok": False, "message": "Geen Solis-registers leesbaar; controleer adres, unit-id en bedrading."}
            values = decode(raw, model_code=identity.model_code)
            control_ready = bool(identity.hybrid and identity.dispatch_supported)
            if not identity.hybrid:
                message = "Dit model is geen hybride omvormer met batterijbesturing; uitlezen kan wel."
            elif not identity.dispatch_supported:
                message = (
                    "Remote Dispatch (34502=0xAA55) niet gevonden. Alleen uitlezen is veilig; "
                    "legacy RC is een aparte, experimentele keuze."
                )
            else:
                message = "Remote Dispatch ondersteund; schakel besturing pas na de hardwaretest in."
            return {
                "ok": True,
                "model": identity.model,
                "family": identity.family,
                "phases": identity.phases,
                "firmware": identity.firmware,
                "serial": identity.serial,
                "hybrid": identity.hybrid,
                "dispatch_supported": identity.dispatch_supported,
                "control_ready": control_ready,
                "legacy_available": identity.hybrid and not identity.dispatch_supported,
                "identity": identity.as_dict(),
                "values": values,
                "read_failed": failed,
                "message": message,
            }
        except Exception as exc:
            return {"ok": False, "message": f"Solis-preview mislukt: {exc}"}
        finally:
            with contextlib.suppress(Exception):
                await transport.close()

    def build_adapter(
        self,
        adapter_config: Any,
        assets: list[AssetConfig],
        tz: ZoneInfo = DEFAULT_TZ,
    ) -> Adapter:
        return SolisAdapter(adapter_config, assets, tz)

    def default_assets(self, device: Any) -> list[AssetConfig]:
        model = str(getattr(device, "product", "") or "")
        return [
            AssetConfig(
                id="pv",
                name="Solis PV",
                kind=AssetKind.PV_INVERTER,
                adapter="solis",
                capabilities=[Capability.MEASURE_POWER, Capability.MEASURE_ENERGY],
                limits=AssetLimits(phases=3),
                brand="Solis",
                model=model,
            ),
            AssetConfig(
                id="battery",
                name="Solis batterij",
                kind=AssetKind.BATTERY,
                adapter="solis",
                capabilities=[
                    Capability.MEASURE_POWER,
                    Capability.READ_SOC,
                    Capability.READ_TEMPERATURE,
                ],
                limits=AssetLimits(
                    capacity_kwh=10.0,
                    max_charge_w=5000.0,
                    max_discharge_w=5000.0,
                    min_soc_pct=10.0,
                    max_soc_pct=100.0,
                    phases=1,
                ),
                brand="Solis",
                model=model,
            ),
        ]

    def configure_config(self, config: HemsConfig, options: dict[str, Any], adapter_id: str) -> None:
        control_enabled = _bool(options.get("control_enabled"), False)
        capacity = _float(options.get("battery_capacity_kwh"), 0.0)
        max_charge = _float(options.get("battery_max_charge_w"), 0.0)
        max_discharge = _float(options.get("battery_max_discharge_w"), 0.0)
        min_soc = _float(options.get("battery_min_soc_pct"), 0.0) if options.get("battery_min_soc_pct") not in (None, "") else None
        max_soc = _float(options.get("battery_max_soc_pct"), 100.0) if options.get("battery_max_soc_pct") not in (None, "") else None
        reserve_soc = _float(options.get("battery_reserve_soc_pct"), 0.0) if options.get("battery_reserve_soc_pct") not in (None, "") else None
        if control_enabled and (capacity <= 0 or max_charge <= 0 or max_discharge <= 0 or min_soc is None or max_soc is None):
            control_enabled = False

        own_assets = [asset for asset in config.assets if asset.adapter == adapter_id]
        battery_assets = [asset for asset in own_assets if asset.kind is AssetKind.BATTERY]
        for asset in battery_assets:
            caps = set(asset.capabilities)
            caps.update({Capability.MEASURE_POWER, Capability.READ_SOC, Capability.READ_TEMPERATURE})
            if control_enabled:
                caps.add(Capability.SET_POWER)
            else:
                caps.discard(Capability.SET_POWER)
            asset.capabilities = sorted(caps, key=lambda item: item.value)
            if capacity > 0:
                asset.limits.capacity_kwh = capacity
            if max_charge > 0:
                asset.limits.max_charge_w = max_charge
            if max_discharge > 0:
                asset.limits.max_discharge_w = max_discharge
            if max_soc is not None and max_soc > 0:
                asset.limits.max_soc_pct = max_soc
            if min_soc is not None and min_soc >= 0:
                asset.limits.min_soc_pct = min_soc

        if battery_assets:
            config.battery.enabled = True
            config.battery.asset_id = battery_assets[0].id
        if capacity > 0:
            config.battery.capacity_kwh = capacity
        if max_charge > 0:
            config.battery.max_charge_w = max_charge
        if max_discharge > 0:
            config.battery.max_discharge_w = max_discharge
        if min_soc is not None and min_soc >= 0:
            config.battery.min_soc_pct = min_soc
        if max_soc is not None and max_soc > 0:
            config.battery.max_soc_pct = max_soc
        if reserve_soc is not None and reserve_soc >= 0:
            config.battery.reserve_soc_pct = reserve_soc

        grid_assets = [asset for asset in own_assets if asset.kind is AssetKind.GRID_METER]
        if _bool(options.get("ct_as_grid_meter"), False):
            if not grid_assets:
                grid_id = "grid_solis"
                index = 2
                while any(asset.id == grid_id for asset in config.assets):
                    grid_id = f"grid_solis_{index}"
                    index += 1
                config.assets.append(
                    AssetConfig(
                        id=grid_id,
                        name="Solis AC-gridpoort",
                        kind=AssetKind.GRID_METER,
                        adapter=adapter_id,
                        capabilities=[Capability.MEASURE_POWER, Capability.MEASURE_PHASES],
                        limits=AssetLimits(phases=3, max_current_a=25.0),
                        brand="Solis",
                    )
                )
        else:
            config.assets = [
                asset
                for asset in config.assets
                if not (asset.adapter == adapter_id and asset.kind is AssetKind.GRID_METER)
            ]


PLUGIN = SolisPlugin()
