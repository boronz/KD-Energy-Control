"""Remote-besturing voor Solis hybride omvormers.

Twee paden:

* **Remote Dispatch** (modern, 44100/44105): RAM-gebaseerd, met failsafe en
  heartbeat. Dit is de standaard voor S6 en nieuwere S5-firmware.
* **Legacy RC** (43110/43129/43135/43136): alleen expliciet, voor oudere
  S5-firmware. Deze registers zijn niet gegarandeerd RAM-only en worden daarom
  alleen bij wijzigingen geschreven, nooit als heartbeat.

Deze module schrijft nooit zelf naar flash-registers en houdt zich aan de
SOC- en vermogensgrenzen van de batterijconfiguratie.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from ...core.timeutil import UTC
from .profiles import decode_s32, encode_s32
from .transports import SolisTransport, SolisTransportError

logger = logging.getLogger(__name__)

WRITE_GAP_S = 0.12
MODERN_BLOCK1 = 44100
MODERN_BLOCK2 = 44105
MODERN_FAILSAFE_MIN = 5
MODERN_HEARTBEAT_S = 60
MODERN_POWER_SCALE_W = 10

LEGACY_MODE_BITS = 43110
LEGACY_DISCHARGE_POWER = 43129
LEGACY_CHARGE_LIMIT = 43130
LEGACY_DISCHARGE_LIMIT = 43131
LEGACY_MODE = 43135
LEGACY_CHARGE_POWER = 43136
LEGACY_MODE_FORCED = 0x60
LEGACY_MODE_SELF_CONSUMPTION = 0x21


class ControlState(StrEnum):
    DISABLED = "disabled"
    IDLE = "idle"
    ACTIVE = "active"
    DEGRADED = "degraded"
    OFFLINE = "offline"


@dataclass(frozen=True)
class ControlOutcome:
    ok: bool
    applied: bool
    message: str
    requested_w: float = 0.0
    applied_w: float = 0.0


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


class _BaseController:
    def __init__(
        self,
        *,
        transport: SolisTransport,
        lock: asyncio.Lock,
        max_charge_w: float,
        max_discharge_w: float,
        min_soc_pct: float,
        max_soc_pct: float,
        reserve_soc_pct: float,
        control_enabled: bool,
    ) -> None:
        self.transport = transport
        self.lock = lock
        self.max_charge_w = max(0.0, max_charge_w)
        self.max_discharge_w = max(0.0, max_discharge_w)
        self.min_soc_pct = _clamp(min_soc_pct, 0.0, 100.0)
        self.max_soc_pct = _clamp(max_soc_pct, self.min_soc_pct, 100.0)
        self.reserve_soc_pct = _clamp(reserve_soc_pct, self.min_soc_pct, self.max_soc_pct)
        self.control_enabled = control_enabled
        self.state = ControlState.IDLE if control_enabled else ControlState.DISABLED
        self.remote_active = False
        self.last_error = ""
        self.last_write: datetime | None = None
        self.last_heartbeat: datetime | None = None
        self.applied_w = 0.0
        self.requested_w = 0.0
        self._soc: float | None = None
        self._stop = asyncio.Event()
        self._heartbeat_task: asyncio.Task[None] | None = None
        self._heartbeat_failures = 0
        self._grid_charge = False

    @property
    def available(self) -> bool:
        return self.control_enabled and self.state not in (ControlState.DISABLED, ControlState.OFFLINE)

    def observe(self, values: dict[str, Any]) -> None:
        soc = values.get("battery_soc_pct")
        if isinstance(soc, (int, float)):
            self._soc = float(soc)

    def _limit_for(self, value: float) -> float:
        if value > 0 and self._soc is not None and self._soc >= self.max_soc_pct:
            return 0.0
        if value < 0 and self._soc is not None and self._soc <= self.reserve_soc_pct:
            return 0.0
        return _clamp(value, -self.max_discharge_w, self.max_charge_w)

    async def set_power(
        self,
        value: float,
        *,
        allow_grid_charge: bool = False,
        reason: str = "",
    ) -> ControlOutcome:
        raise NotImplementedError

    async def release(self) -> ControlOutcome:
        raise NotImplementedError

    async def stop(self, *, release: bool = True) -> None:
        self._stop.set()
        task, self._heartbeat_task = self._heartbeat_task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await asyncio.gather(task, return_exceptions=True)
        if release:
            with contextlib.suppress(Exception):
                await self.release()

    def status(self) -> dict[str, Any]:
        return {
            "enabled": self.control_enabled,
            "ready": self.available,
            "state": self.state.value,
            "remote_active": self.remote_active,
            "requested_w": round(self.requested_w, 1),
            "applied_w": round(self.applied_w, 1),
            "last_write": self.last_write.isoformat() if self.last_write else None,
            "last_heartbeat": self.last_heartbeat.isoformat() if self.last_heartbeat else None,
            "last_error": self.last_error,
            "soc_pct": self._soc,
        }


class SolisDispatchController(_BaseController):
    """Moderne Remote Dispatch Mode (44100/44105)."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.failsafe_min = MODERN_FAILSAFE_MIN
        self.heartbeat_s = MODERN_HEARTBEAT_S

    async def _write_blocks(self, target_w: float, grid_charge: bool) -> None:
        target_w = round(target_w / MODERN_POWER_SCALE_W) * MODERN_POWER_SCALE_W
        if abs(target_w) < MODERN_POWER_SCALE_W:
            mode, words = 1, [0, 0]
        elif target_w > 0:
            mode, words = 2, encode_s32(round(target_w / MODERN_POWER_SCALE_W))
        else:
            mode, words = 2, encode_s32(round(target_w / MODERN_POWER_SCALE_W))
        flags = 0
        if target_w > 0:
            flags = 1 << 4 if grid_charge else 2 << 4
        async with self.lock:
            await self.transport.write_registers(
                MODERN_BLOCK1,
                [1, self.failsafe_min, 0, 0, 0],
            )
            await asyncio.sleep(WRITE_GAP_S)
            await self.transport.write_registers(
                MODERN_BLOCK2,
                [mode, words[0], words[1], flags],
            )
            await asyncio.sleep(WRITE_GAP_S)
            readback = await self.transport.read_holding(MODERN_BLOCK1, 9)
            if len(readback) < 9:
                raise SolisTransportError("Remote Dispatch readback is onvolledig")
            enabled = readback[0]
            actual_mode = readback[5]
            actual_w = decode_s32([readback[6], readback[7]]) * MODERN_POWER_SCALE_W
            if enabled != 1:
                raise SolisTransportError(f"Remote Dispatch is niet actief (readback {enabled})")
            if actual_mode not in (1, 2):
                raise SolisTransportError(f"Remote Dispatch-modus readback {actual_mode} ongeldig")
            if mode == 2 and abs(actual_w - target_w) > MODERN_POWER_SCALE_W:
                raise SolisTransportError(
                    f"Remote Dispatch volgt setpoint niet: {actual_w} W i.p.v. {target_w} W"
                )
        self.remote_active = True
        self.last_write = datetime.now(UTC)
        self._heartbeat_failures = 0

    async def set_power(
        self,
        value: float,
        *,
        allow_grid_charge: bool = False,
        reason: str = "",
    ) -> ControlOutcome:
        if not self.available:
            return ControlOutcome(False, False, "Solis-besturing is niet beschikbaar", value, self.applied_w)
        target = self._limit_for(float(value))
        self.requested_w = float(value)
        self._grid_charge = allow_grid_charge
        try:
            await self._write_blocks(target, allow_grid_charge)
        except Exception as exc:
            self.state = ControlState.DEGRADED
            self.last_error = str(exc)
            return ControlOutcome(False, False, f"Remote Dispatch mislukt: {exc}", value, self.applied_w)
        self.applied_w = target
        self.state = ControlState.ACTIVE if abs(target) > 0 else ControlState.IDLE
        self._start_heartbeat()
        return ControlOutcome(
            True,
            True,
            f"Solis-setpoint {target:.0f} W actief" + (f" ({reason})" if reason else ""),
            value,
            target,
        )

    def _start_heartbeat(self) -> None:
        if self._heartbeat_task is not None and not self._heartbeat_task.done():
            return
        self._stop.clear()
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop(), name="solis-heartbeat")

    async def _heartbeat_loop(self) -> None:
        while not self._stop.is_set():
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self.heartbeat_s)
                return
            except TimeoutError:
                pass
            try:
                await self._write_blocks(self.applied_w, self._grid_charge)
                self.last_heartbeat = datetime.now(UTC)
                self._heartbeat_failures = 0
            except Exception as exc:
                self._heartbeat_failures += 1
                self.last_error = f"heartbeat: {exc}"
                if self._heartbeat_failures >= 3:
                    self.state = ControlState.DEGRADED
                    self.remote_active = False
                    return

    async def release(self) -> ControlOutcome:
        self._stop.set()
        task, self._heartbeat_task = self._heartbeat_task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await asyncio.gather(task, return_exceptions=True)
        if not self.control_enabled:
            return ControlOutcome(True, False, "Solis staat read-only")
        try:
            async with self.lock:
                await self.transport.write_registers(MODERN_BLOCK1, [0, self.failsafe_min, 0, 0, 0])
                await asyncio.sleep(WRITE_GAP_S)
                readback = await self.transport.read_holding(MODERN_BLOCK1, 1)
            if readback and readback[0] != 0:
                raise SolisTransportError("Remote Dispatch uitschakelen werd niet bevestigd")
        except Exception as exc:
            self.last_error = str(exc)
            self.state = ControlState.DEGRADED
            return ControlOutcome(False, False, f"Remote Dispatch vrijgeven mislukt: {exc}")
        self.remote_active = False
        self.applied_w = 0.0
        self.state = ControlState.IDLE
        return ControlOutcome(True, True, "Remote Dispatch uit; lokale regeling hervat")


class SolisLegacyController(_BaseController):
    """Oude S5 RC-registers; alleen expliciet en zonder heartbeat."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._initialized = False

    async def _write(self, address: int, value: int) -> None:
        await self.transport.write_registers(address, [value])
        await asyncio.sleep(WRITE_GAP_S)

    async def _initialize(self, rated_w: float) -> None:
        if self._initialized:
            return
        async with self.lock:
            await self._write(LEGACY_CHARGE_LIMIT, int(rated_w))
            await self._write(LEGACY_DISCHARGE_LIMIT, int(rated_w))
        self._initialized = True

    async def set_power(
        self,
        value: float,
        *,
        allow_grid_charge: bool = False,
        reason: str = "",
    ) -> ControlOutcome:
        if not self.available:
            return ControlOutcome(False, False, "Solis legacy-besturing is niet beschikbaar", value, self.applied_w)
        target = self._limit_for(float(value))
        mode = 1 if target > 0 else 2 if target < 0 else 0
        magnitude = round(abs(target) / 10.0)
        self.requested_w = float(value)
        try:
            await self._initialize(max(self.max_charge_w, self.max_discharge_w))
            async with self.lock:
                await self._write(LEGACY_MODE_BITS, LEGACY_MODE_FORCED)
                await self._write(LEGACY_DISCHARGE_POWER, magnitude)
                await self._write(LEGACY_CHARGE_POWER, magnitude)
                await self._write(LEGACY_MODE, mode)
        except Exception as exc:
            self.state = ControlState.DEGRADED
            self.last_error = str(exc)
            return ControlOutcome(False, False, f"Legacy RC mislukt: {exc}", value, self.applied_w)
        self.applied_w = target
        self.remote_active = mode != 0
        self.state = ControlState.ACTIVE if mode else ControlState.IDLE
        self.last_write = datetime.now(UTC)
        return ControlOutcome(True, True, f"Solis legacy-setpoint {target:.0f} W", value, target)

    async def release(self) -> ControlOutcome:
        if not self.control_enabled:
            return ControlOutcome(True, False, "Solis staat read-only")
        try:
            async with self.lock:
                await self._write(LEGACY_MODE_BITS, LEGACY_MODE_SELF_CONSUMPTION)
                await self._write(LEGACY_MODE, 0)
        except Exception as exc:
            self.last_error = str(exc)
            self.state = ControlState.DEGRADED
            return ControlOutcome(False, False, f"Legacy vrijgave mislukt: {exc}")
        self.remote_active = False
        self.applied_w = 0.0
        self.state = ControlState.IDLE
        self._initialized = False
        return ControlOutcome(True, True, "Solis legacy RC uit; self-consumption hervat")


__all__ = ["ControlOutcome", "ControlState", "SolisDispatchController", "SolisLegacyController"]
