"""Identiteitsdetectie voor Solis omvormers."""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from typing import Any

from .profiles import INPUT_BLOCKS, decode, model_info, supported_control, unsigned
from .transports import SolisTransport


@dataclass(frozen=True)
class SolisIdentity:
    model_code: int | None
    model: str
    family: str
    phases: int
    hybrid: bool
    serial: str
    firmware: str
    dispatch_supported: bool
    control_capability: int | None
    rated_power_w: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "model_code": self.model_code,
            "model": self.model,
            "family": self.family,
            "phases": self.phases,
            "hybrid": self.hybrid,
            "serial": self.serial,
            "firmware": self.firmware,
            "dispatch_supported": self.dispatch_supported,
            "control_capability": self.control_capability,
            "rated_power_w": self.rated_power_w,
        }


async def read_identity(transport: SolisTransport) -> SolisIdentity:
    raw: dict[int, int] = {}
    # De identiteitsblokken zijn klein; een mislukt blok mag de rest niet
    # tegenhouden. 35000 en 34502 zijn los leesbaar op vrijwel elke firmware.
    for address, count, _label in INPUT_BLOCKS[:1]:
        with contextlib.suppress(Exception):
            for offset, value in enumerate(await transport.read_input(address, count)):
                raw[address + offset] = int(value)
    for address in (35000, 34502, 34503, 34504):
        with contextlib.suppress(Exception):
            read_values = await transport.read_input(address, 1)
            if read_values:
                raw[address] = int(read_values[0])
    with contextlib.suppress(Exception):
        for offset, value in enumerate(await transport.read_input(33251, 6)):
            raw[33251 + offset] = int(value)
    for address in (33139, 33160, 33041):
        with contextlib.suppress(Exception):
            read_values = await transport.read_input(address, 1)
            if read_values:
                raw[address] = int(read_values[0])
    values = decode(raw)
    code = values.get("model_code")
    family, model, phases, hybrid = model_info(code)
    # Als de modelcode onbekend is, gebruik een 3-fase-indicatie als die
    # beschikbaar is; anders blijft de default 1 fase.
    if not hybrid:
        # Onbekende (bijv. oudere) modelcodes: een leesbare batterij-SOC of
        # batterijmodel betekent toch dat dit een hybride is.
        hybrid = bool(
            (values.get("battery_soc_pct") or 0) > 0
            or (values.get("battery_direction") is not None)
            or unsigned(raw, 33160)
        )
    if not hybrid and phases == 1:
        l2 = values.get("meter_l2_voltage_v")
        l3 = values.get("meter_l3_voltage_v")
        if (l2 or 0) > 50 or (l3 or 0) > 50:
            phases = 3
    return SolisIdentity(
        model_code=code,
        model=model,
        family=family,
        phases=phases,
        hybrid=hybrid,
        serial=str(values.get("serial") or ""),
        firmware=str(values.get("firmware") or ""),
        dispatch_supported=supported_control(raw),
        control_capability=unsigned(raw, 34503),
    )


__all__ = ["SolisIdentity", "read_identity"]
