"""Modbus-transporten voor Solis: TCP (WiFi/LAN-stick) en RTU (RS485)."""

from __future__ import annotations

import asyncio
import contextlib
from abc import ABC, abstractmethod
from typing import Any

MAX_REGISTERS = 125


class SolisTransportError(RuntimeError):
    """Communicatiefout met de Solis-omvormer."""


def _as_unsigned(value: int) -> int:
    return int(value) & 0xFFFF


class SolisTransport(ABC):
    async def start(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    async def close(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    @abstractmethod
    async def read_input(self, address: int, count: int = 1) -> list[int]: ...

    @abstractmethod
    async def read_holding(self, address: int, count: int = 1) -> list[int]: ...

    @abstractmethod
    async def write_registers(self, address: int, values: list[int]) -> None: ...


class _PymodbusTransport(SolisTransport):
    def __init__(self, *, unit_id: int = 1, timeout_s: float = 5.0) -> None:
        self.unit_id = int(unit_id)
        self.timeout_s = max(0.5, float(timeout_s))
        self._client: Any = None

    async def _connect(self) -> Any:  # pragma: no cover - interface
        raise NotImplementedError

    async def start(self) -> None:
        if self._client is not None:
            return
        self._client = await self._connect()

    async def close(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            with contextlib.suppress(Exception):
                client.close()

    async def _read(self, kind: str, address: int, count: int) -> list[int]:
        if self._client is None:
            raise SolisTransportError("transport is niet gestart")
        if not 0 <= address <= 65535 or not 1 <= count <= MAX_REGISTERS:
            raise SolisTransportError(f"ongeldig registerbereik {address}+{count}")
        method = self._client.read_input_registers if kind == "input" else self._client.read_holding_registers
        try:
            result = await asyncio.wait_for(
                method(address, count=count, device_id=self.unit_id),
                timeout=self.timeout_s,
            )
        except TimeoutError as exc:
            raise SolisTransportError(f"Modbus {kind} lezen van {address} time-out") from exc
        except Exception as exc:
            raise SolisTransportError(f"Modbus {kind} lezen van {address} mislukt: {exc}") from exc
        if result.isError():
            raise SolisTransportError(f"Modbus {kind} lezen van {address} mislukt: {result}")
        registers = [int(value) for value in result.registers]
        if len(registers) != count:
            raise SolisTransportError(f"Modbus {kind} {address}: {len(registers)} van {count} registers")
        return registers

    async def read_input(self, address: int, count: int = 1) -> list[int]:
        return await self._read("input", address, count)

    async def read_holding(self, address: int, count: int = 1) -> list[int]:
        return await self._read("holding", address, count)

    async def write_registers(self, address: int, values: list[int]) -> None:
        if self._client is None:
            raise SolisTransportError("transport is niet gestart")
        if not 0 <= address <= 65535 or not values or len(values) > MAX_REGISTERS:
            raise SolisTransportError(f"ongeldige schrijfopdracht {address}+{len(values)}")
        raw = [_as_unsigned(value) for value in values]
        try:
            result = await asyncio.wait_for(
                self._client.write_registers(address, raw, device_id=self.unit_id),
                timeout=self.timeout_s,
            )
        except TimeoutError as exc:
            raise SolisTransportError(f"Modbus schrijven van {address} time-out") from exc
        except Exception as exc:
            raise SolisTransportError(f"Modbus schrijven van {address} mislukt: {exc}") from exc
        if result.isError():
            raise SolisTransportError(f"Modbus schrijven van {address} mislukt: {result}")


class SolisTcpTransport(_PymodbusTransport):
    def __init__(self, host: str, *, port: int = 502, unit_id: int = 1, timeout_s: float = 5.0) -> None:
        super().__init__(unit_id=unit_id, timeout_s=timeout_s)
        self.host = host.strip()
        self.port = int(port)

    async def _connect(self) -> Any:
        if not self.host:
            raise SolisTransportError("Modbus TCP: host ontbreekt")
        try:
            from pymodbus.client import AsyncModbusTcpClient
        except ImportError as exc:  # pragma: no cover
            raise SolisTransportError("pymodbus is niet geïnstalleerd") from exc
        client = AsyncModbusTcpClient(self.host, port=self.port, timeout=self.timeout_s)
        try:
            connected = await asyncio.wait_for(client.connect(), timeout=self.timeout_s)
        except TimeoutError as exc:
            with contextlib.suppress(Exception):
                client.close()
            raise SolisTransportError(f"Modbus TCP verbinden met {self.host}:{self.port} time-out") from exc
        if not connected:
            with contextlib.suppress(Exception):
                client.close()
            raise SolisTransportError(f"Modbus TCP verbinden met {self.host}:{self.port} mislukt")
        return client


class SolisRtuTransport(_PymodbusTransport):
    def __init__(
        self,
        port: str,
        *,
        baudrate: int = 9600,
        unit_id: int = 1,
        timeout_s: float = 5.0,
    ) -> None:
        super().__init__(unit_id=unit_id, timeout_s=timeout_s)
        self.serial_port = port.strip()
        self.baudrate = int(baudrate)

    async def _connect(self) -> Any:
        if not self.serial_port:
            raise SolisTransportError("RS485: seriële poort ontbreekt")
        try:
            from pymodbus.client import AsyncModbusSerialClient
        except ImportError as exc:  # pragma: no cover
            raise SolisTransportError("pymodbus is niet geïnstalleerd") from exc
        client = AsyncModbusSerialClient(
            self.serial_port,
            baudrate=self.baudrate,
            bytesize=8,
            parity="N",
            stopbits=1,
            timeout=self.timeout_s,
        )
        try:
            connected = await asyncio.wait_for(client.connect(), timeout=self.timeout_s)
        except TimeoutError as exc:
            with contextlib.suppress(Exception):
                client.close()
            raise SolisTransportError(f"RS485 verbinden met {self.serial_port} time-out") from exc
        if not connected:
            with contextlib.suppress(Exception):
                client.close()
            raise SolisTransportError(f"RS485 verbinden met {self.serial_port} mislukt")
        return client


def build_transport(options: dict[str, Any]) -> SolisTransport:
    transport = str(options.get("transport") or "modbus_tcp").strip().lower()
    unit_id = int(float(options.get("unit_id") or 1))
    timeout_s = float(options.get("timeout_s") or 5.0)
    if transport in {"modbus_rtu", "rtu", "rs485"}:
        return SolisRtuTransport(
            str(options.get("serial_port") or options.get("port_name") or options.get("device") or ""),
            baudrate=int(float(options.get("baudrate") or 9600)),
            unit_id=unit_id,
            timeout_s=timeout_s,
        )
    return SolisTcpTransport(
        str(options.get("host") or ""),
        port=int(float(options.get("port") or 502)),
        unit_id=unit_id,
        timeout_s=timeout_s,
    )


__all__ = [
    "SolisRtuTransport",
    "SolisTcpTransport",
    "SolisTransport",
    "SolisTransportError",
    "build_transport",
]
