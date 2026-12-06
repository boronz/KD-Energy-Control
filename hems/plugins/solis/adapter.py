"""Solis hybride omvormeradapter.

De adapter leest de gemeenschappelijke Solis inputregisters, detecteert het
model en schakelt alleen na expliciete opt-in een controller in. Zonder
``control_enabled`` is de adapter volledig read-only.
"""

from __future__ import annotations

import asyncio
import contextlib
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from ...adapters.base import Adapter, AdapterSnapshot
from ...core.domain import (
    AssetKind,
    AssetState,
    Capability,
    CommandAction,
    CommandResult,
    ControlCommand,
    DeviceHealth,
    MeterReading,
)
from ...core.timeutil import DEFAULT_TZ, UTC
from .control import (
    ControlState,
    SolisDispatchController,
    SolisLegacyController,
)
from .identity import SolisIdentity, read_identity
from .profiles import INPUT_BLOCKS, decode
from .transports import SolisTransport, build_transport

IDENTITY_REFRESH_S = 60.0


class SolisAdapter(Adapter):
    type = "solis"
    meter_priority = 80

    def __init__(
        self,
        adapter_config: Any,
        assets: list[Any],
        tz: ZoneInfo = DEFAULT_TZ,
    ) -> None:
        super().__init__(adapter_config.id, adapter_config, assets, tz)
        opts = self.options
        self.transport_name = str(opts.get("transport", "modbus_tcp")).strip().lower()
        self.host = str(opts.get("host", "")).strip()
        self.serial_port = str(opts.get("serial_port") or opts.get("device") or "").strip()
        self.unit_id = self._option_int(opts, "unit_id", 1)
        self.control_enabled = self._option_bool(opts, "control_enabled", False)
        self.remote_mode = str(opts.get("remote_mode", "auto") or "auto").strip().lower()
        self.ct_as_grid_meter = self._option_bool(opts, "ct_as_grid_meter", False)
        self.interval_s = max(2.0, self._option_float(opts, "interval_s", 5.0))
        self.timeout_s = max(2.0, self._option_float(opts, "timeout_s", 5.0))
        self.stale_after_s = max(
            self.interval_s * 3,
            self._option_float(opts, "stale_after_s", 30.0),
        )
        self.max_charge_w = max(0.0, self._option_float(opts, "battery_max_charge_w", 5000.0))
        self.max_discharge_w = max(0.0, self._option_float(opts, "battery_max_discharge_w", 5000.0))
        self.min_soc_pct = self._option_float(opts, "battery_min_soc_pct", 10.0)
        self.max_soc_pct = self._option_float(opts, "battery_max_soc_pct", 100.0)
        self.reserve_soc_pct = self._option_float(opts, "battery_reserve_soc_pct", self.min_soc_pct)

        self.pv_assets = [asset for asset in assets if asset.kind is AssetKind.PV_INVERTER]
        self.battery_assets = [asset for asset in assets if asset.kind is AssetKind.BATTERY]
        self.grid_assets = [asset for asset in assets if asset.kind is AssetKind.GRID_METER]

        self._transport: SolisTransport = build_transport(opts)
        self._transport_started = False
        self._task: asyncio.Task[None] | None = None
        self._stop = asyncio.Event()
        self._io_lock = asyncio.Lock()
        self._values: dict[str, Any] = {}
        self._raw: dict[int, int] = {}
        self._identity: SolisIdentity | None = None
        self._controller: SolisDispatchController | SolisLegacyController | None = None
        self._controller_protocol = ""
        self._last_ok: datetime | None = None
        self._last_identity_at: datetime | None = None
        self._last_warnings: list[str] = []
        self._stale_warned = False

    # ------------------------------------------------------------------
    # Levenscyclus
    # ------------------------------------------------------------------
    async def start(self) -> None:
        if self.transport_name in {"modbus_rtu", "rtu", "rs485"}:
            if not self.serial_port:
                self._set_health(DeviceHealth.OFFLINE, "RS485-seriele poort ontbreekt")
                self._warning("Solis: RS485-seriele poort ontbreekt")
                return
        elif not self.host:
            self._set_health(DeviceHealth.OFFLINE, "Solis-host ontbreekt")
            self._warning("Solis: host ontbreekt")
            return
        self._stop.clear()
        self._task = asyncio.create_task(self._poll_loop(), name=f"solis-{self.adapter_id}")
        self._set_health(DeviceHealth.UNKNOWN, "wacht op eerste meting")

    async def stop(self) -> None:
        self._stop.set()
        controller = self._controller
        if controller is not None:
            with contextlib.suppress(Exception):
                await controller.stop(release=True)
            self._controller = None
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), timeout=5.0)
        with contextlib.suppress(Exception):
            await self._transport.close()
        self._transport_started = False
        self._set_health(DeviceHealth.OFFLINE, "gestopt")

    async def _ensure_transport(self) -> None:
        if not self._transport_started:
            await self._transport.start()
            self._transport_started = True

    async def _sleep(self, seconds: float) -> None:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._stop.wait(), timeout=seconds)

    # ------------------------------------------------------------------
    # Pollen
    # ------------------------------------------------------------------
    async def _poll_loop(self) -> None:
        backoff = 1.0
        while not self._stop.is_set():
            try:
                if self.safe_mode and self._controller is not None:
                    with contextlib.suppress(Exception):
                        await self._controller.stop(release=True)
                    self._controller = None
                    self._controller_protocol = ""
                await self._ensure_transport()
                await self._refresh_identity()
                if self._identity is None:
                    raise RuntimeError("Solis-identiteit is niet leesbaar")
                async with self._io_lock:
                    raw, failed = await self._read_telemetry()
                if not raw:
                    raise RuntimeError("geen Solis-registers leesbaar")
                values = decode(raw, model_code=self._identity.model_code)
                if values.get("battery_power_w") is None:
                    voltage = values.get("battery_voltage_v")
                    current = values.get("battery_current_a")
                    if voltage is not None and current is not None:
                        values["battery_power_w"] = float(voltage) * float(current)
                self._raw = raw
                self._values = values
                self._last_ok = datetime.now(UTC)
                self._last_warnings = [f"Solis: blok {label} niet leesbaar" for label in failed]
                if self._controller is not None:
                    with contextlib.suppress(Exception):
                        self._controller.observe(values)
                self._set_health(DeviceHealth.ONLINE, f"{self._identity.model} online")
                self._stale_warned = False
                backoff = 1.0
                await self._sleep(self.interval_s)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._last_warnings = [f"Solis: {exc}"]
                self._set_health(DeviceHealth.OFFLINE, str(exc))
                self._warning(f"Solis {self.adapter_id}: {exc}")
                controller = self._controller
                if controller is not None:
                    with contextlib.suppress(Exception):
                        await controller.stop(release=True)
                    self._controller = None
                with contextlib.suppress(Exception):
                    await self._transport.close()
                self._transport_started = False
                self._last_identity_at = None
                await self._sleep(backoff)
                backoff = min(backoff * 2.0, 30.0)

    async def _refresh_identity(self) -> None:
        now = datetime.now(UTC)
        if (
            self._identity is not None
            and self._last_identity_at is not None
            and (now - self._last_identity_at).total_seconds() < IDENTITY_REFRESH_S
        ):
            return
        async with self._io_lock:
            identity = await read_identity(self._transport)
        self._identity = identity
        self._last_identity_at = now
        await self._configure_controller(identity)

    async def _configure_controller(self, identity: SolisIdentity) -> None:
        if not self.control_enabled or not identity.hybrid:
            if self._controller is not None:
                with contextlib.suppress(Exception):
                    await self._controller.stop(release=True)
            self._controller = None
            self._controller_protocol = ""
            return
        protocol = ""
        if identity.dispatch_supported and self.remote_mode in {"auto", "dispatch", "modern"}:
            protocol = "dispatch"
        elif self.remote_mode in {"legacy", "legacy_rc"}:
            protocol = "legacy"
        if self._controller is not None and self._controller_protocol == protocol:
            return
        if self._controller is not None:
            with contextlib.suppress(Exception):
                await self._controller.stop(release=True)
            self._controller = None
            self._controller_protocol = ""
        if protocol == "dispatch":
            controller = SolisDispatchController(
                transport=self._transport,
                lock=self._io_lock,
                max_charge_w=self.max_charge_w,
                max_discharge_w=self.max_discharge_w,
                min_soc_pct=self.min_soc_pct,
                max_soc_pct=self.max_soc_pct,
                reserve_soc_pct=self.reserve_soc_pct,
                control_enabled=True,
            )
            self._controller = controller
            self._controller_protocol = "dispatch"
            return
        if protocol == "legacy":
            self._controller = SolisLegacyController(
                transport=self._transport,
                lock=self._io_lock,
                max_charge_w=self.max_charge_w,
                max_discharge_w=self.max_discharge_w,
                min_soc_pct=self.min_soc_pct,
                max_soc_pct=self.max_soc_pct,
                reserve_soc_pct=self.reserve_soc_pct,
                control_enabled=True,
            )
            self._controller_protocol = "legacy"
            self._warning("Solis: legacy RC is experimenteel en schrijft naar oudere registers")
            return
        self._controller = None
        self._controller_protocol = ""
        if self.remote_mode in {"auto", "dispatch", "modern"}:
            self._warning("Solis: Remote Dispatch niet ondersteund; alleen uitlezen")

    async def _read_telemetry(self) -> tuple[dict[int, int], list[str]]:
        raw: dict[int, int] = {}
        failed: list[str] = []
        for address, count, label in INPUT_BLOCKS:
            try:
                values = await self._transport.read_input(address, count)
                for offset, value in enumerate(values):
                    raw[address + offset] = int(value)
            except Exception:
                failed.append(label)
        for address in (35000, 34502, 34503, 34504):
            with contextlib.suppress(Exception):
                values = await self._transport.read_input(address, 1)
                if values:
                    raw[address] = int(values[0])
        return raw, failed

    # ------------------------------------------------------------------
    # Snapshot
    # ------------------------------------------------------------------
    async def read(self) -> AdapterSnapshot:
        now = datetime.now(UTC)
        online = self._last_ok is not None and (now - self._last_ok).total_seconds() <= self.stale_after_s
        warnings: list[str] = list(self._last_warnings)
        if self._last_ok is None:
            warnings.append("nog geen Solis-meting")
        elif not online:
            warnings.append("Solis-meting is verouderd")
        if self._identity is None or not online:
            offline_states = [
                AssetState(
                    asset_id=asset.id,
                    kind=asset.kind,
                    ts=now,
                    online=False,
                    health=DeviceHealth.OFFLINE,
                    detail="Solis nog niet online" if self._identity is None else "Solis-meting verouderd",
                )
                for asset in self.assets
            ]
            return self._snapshot(offline_states, None, warnings)

        values = self._values
        states: list[AssetState] = []
        for asset in self.pv_assets:
            states.append(
                self._state(
                    asset,
                    power_w=float(values.get("pv_power_w") or 0.0),
                    phases=self._identity.phases,
                    extra={"values": values, "read_only": not self.control_enabled},
                )
            )
        for asset in self.battery_assets:
            states.append(
                self._state(
                    asset,
                    power_w=float(values.get("battery_power_w") or 0.0),
                    soc_pct=values.get("battery_soc_pct"),
                    temperature_c=values.get("battery_temperature_c"),
                    current_a=values.get("battery_current_a"),
                    phases=1,
                    extra={
                        "values": values,
                        "read_only": not self.control_enabled,
                        "battery_voltage_v": values.get("battery_voltage_v"),
                        "control_state": self._controller.state.value if self._controller else ControlState.DISABLED.value,
                    },
                )
            )
        meter = self._grid_meter(now) if self.ct_as_grid_meter else None
        if meter is not None:
            states.append(
                AssetState(
                    asset_id=self.grid_assets[0].id if self.grid_assets else "grid_solis",
                    kind=AssetKind.GRID_METER,
                    ts=now,
                    online=True,
                    power_w=meter.net_power_w,
                    current_a=meter.max_current_a,
                    phases=meter.phases,
                    health=DeviceHealth.ONLINE,
                    detail="Solis AC-gridpoort",
                )
            )
        return self._snapshot(states, meter, warnings)

    def _grid_meter(self, now: datetime) -> MeterReading | None:
        total = self._values.get("meter_power_w") if self.ct_as_grid_meter else self._values.get("grid_power_w")
        if total is None:
            total = self._values.get("grid_power_w") or self._values.get("meter_power_w")
        if total is None:
            return None
        phases = self._identity.phases if self._identity is not None else 1
        phase_powers = [
            self._values.get("meter_l1_power_w"),
            self._values.get("meter_l2_power_w"),
            self._values.get("meter_l3_power_w"),
        ]
        voltages = [
            self._values.get("meter_l1_voltage_v") or 230.0,
            self._values.get("meter_l2_voltage_v") or 230.0,
            self._values.get("meter_l3_voltage_v") or 230.0,
        ]
        currents = [abs(value or 0.0) / max(voltage, 1.0) for value, voltage in zip(phase_powers, voltages, strict=True)]
        return MeterReading(
            ts=now,
            power_import_w=max(0.0, float(total)),
            power_export_w=max(0.0, -float(total)),
            current_l1_a=currents[0],
            current_l2_a=currents[1] if phases == 3 else 0.0,
            current_l3_a=currents[2] if phases == 3 else 0.0,
            voltage_l1_v=float(voltages[0]),
            voltage_l2_v=float(voltages[1]),
            voltage_l3_v=float(voltages[2]),
            import_energy_kwh=self._values.get("meter_import_kwh"),
            export_energy_kwh=self._values.get("meter_export_kwh"),
            phases=phases,
            source="solis_ac_grid",
            extra={"values": dict(self._values)},
        )

    # ------------------------------------------------------------------
    # Besturen
    # ------------------------------------------------------------------
    async def apply(self, command: ControlCommand) -> CommandResult:
        try:
            if self.safe_mode:
                return self._failure(command, "Veilige modus: Solis-schrijfacties zijn geblokkeerd")
            if command.action is not CommandAction.SET_POWER:
                return self._failure(command, f"Solis ondersteunt {command.action.value!r} niet")
            asset = self.asset(command.asset_id)
            if asset is None or asset.kind is not AssetKind.BATTERY:
                return self._failure(command, f"SET_POWER vereist een Solis-batterij, kreeg {command.asset_id!r}")
            controller = self._controller
            if controller is None or not controller.available:
                return self._failure(command, self._control_reason())
            if self._last_ok is None:
                return self._failure(command, "Solis heeft nog geen telemetrie gelezen")
            if command.mode == "self_consumption":
                outcome = await controller.release()
                return self._result(command, ok=outcome.ok, applied=outcome.applied, message=outcome.message)
            value = command.value
            if value is None:
                value = command.payload.get("power_w")
            if value is None:
                return self._failure(command, "SET_POWER zonder vermogen")
            outcome = await controller.set_power(
                float(value),
                allow_grid_charge=bool(command.payload.get("allow_grid_charge", False)),
                reason=command.reason,
            )
            return self._result(command, ok=outcome.ok, applied=outcome.applied, message=outcome.message)
        except Exception as exc:  # pragma: no cover - defensieve grens
            return self._failure(command, f"Solis kon commando niet uitvoeren: {exc}")

    def _control_reason(self) -> str:
        if not self.control_enabled:
            return "Solis staat read-only; zet control_enabled aan voor batterijsturing"
        if self._identity is None:
            return "Solis-identiteit is nog niet gelezen"
        if not self._identity.hybrid:
            return "Dit Solis-model heeft geen batterijbesturing"
        if not self._identity.dispatch_supported and self.remote_mode not in {"legacy", "legacy_rc"}:
            return "Remote Dispatch wordt niet ondersteund; kies legacy alleen als je dat expliciet wilt testen"
        return "Solis-controller is niet gereed"

    def control_status(self) -> dict[str, Any]:
        if self._controller is not None:
            status = self._controller.status()
            status["control_enabled"] = self.control_enabled
            status["remote_mode"] = self.remote_mode
            return status
        return {
            "enabled": self.control_enabled,
            "ready": False,
            "state": "disabled" if not self.control_enabled else "not_started",
            "reason": self._control_reason(),
            "remote_active": False,
        }

    def capabilities(self, asset_id: str) -> set[Capability]:
        caps = super().capabilities(asset_id)
        asset = self.asset(asset_id)
        if asset is not None and asset.kind is AssetKind.BATTERY:
            if self._controller is not None and self._controller.available:
                caps.add(Capability.SET_POWER)
            else:
                caps.discard(Capability.SET_POWER)
        return caps

    def diagnostics(self) -> dict[str, Any]:
        base = super().diagnostics()
        base.update(
            {
                "identity": self._identity.as_dict() if self._identity else None,
                "values": self._values,
                "control": self.control_status(),
                "transport": self.transport_name,
            }
        )
        return base


__all__ = ["SolisAdapter"]
