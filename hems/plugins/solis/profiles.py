"""Solis-registerprofielen en telemetriedecodering.

De adressen komen uit de officiële Solis Modbus-documentatie voor hybride
omvormers (S5/S6, 1- en 3-fase). Niet elk model/firmware beantwoordt elk
register; de lezer probeert blokken daarom afzonderlijk en laat optionele
waarden weg in plaats van de hele poll te laten mislukken.
"""

from __future__ import annotations

import struct
from typing import Any

#: Modelcodes uit Appendix 1 (register 35000).
MODELS: dict[int, tuple[str, str, int, bool]] = {
    0x2030: ("S5", "S5 1-fase LV batterij", 1, True),
    0x2031: ("S5", "S5 1-fase AC-gekoppeld", 1, True),
    0x2060: ("S5", "S5 3-fase HV batterij", 3, True),
    0x2070: ("S6", "S6 3-fase HV batterij 5-12 kW", 3, True),
    0x2071: ("S6", "S6 3-fase HV batterij 12-20 kW", 3, True),
    0x2171: ("S6", "S6 3-fase HV batterij 12-20 kW", 3, True),
    0x2172: ("S6", "S6 3-fase LV batterij 10-15 kW", 3, True),
    0x2073: ("S6", "S6 3-fase HV batterij 29,9-150 kW", 3, True),
    0x2173: ("S6", "S6 3-fase HV batterij 29,9-150 kW", 3, True),
    0x2273: ("S6", "S6 3-fase HV batterij 29,9-150 kW", 3, True),
    0x2074: ("S6", "S6 3-fase HV AC-gekoppeld Pro", 3, True),
    0x2080: ("S6", "S6 1-fase HV batterij US", 1, True),
    0x2181: ("S6", "S6 1-fase LV batterij US 12-16 kW", 1, True),
    0x2183: ("S6", "S6 1-fase LV batterij Brazilië", 1, True),
    0x2090: ("S6", "S6 1-fase LV batterij 3-18 kW", 1, True),
    0x2190: ("S6", "S6 1-fase LV batterij 3-18 kW", 1, True),
    0x2091: ("S6", "S6 1-fase LV batterij AC-gekoppeld", 1, True),
    0x3010: ("S5", "S5 1-fase LV off-grid batterij", 1, True),
    0x3020: ("S6", "S6 1-fase LV off-grid batterij", 1, True),
    0x3120: ("S6", "S6 1-fase LV off-grid batterij", 1, True),
}

#: Leesblokken in input-registers (FC04). De blokken zijn bewust klein genoeg
#: voor elke Modbus-server en kunnen onafhankelijk falen.
INPUT_BLOCKS: tuple[tuple[int, int, str], ...] = (
    (33000, 22, "identiteit"),
    (33029, 30, "pv"),
    (33093, 8, "temperatuur"),
    (33133, 35, "batterij"),
    (33169, 21, "netenergie"),
    (33251, 36, "netmeter"),
)

U16 = "u16"
S16 = "s16"
U32 = "u32"
S32 = "s32"


def _word(raw: dict[int, int], address: int) -> int | None:
    value = raw.get(address)
    return int(value) & 0xFFFF if value is not None else None


def unsigned(raw: dict[int, int], address: int, count: int = 1) -> int | None:
    values = [_word(raw, address + offset) for offset in range(count)]
    if any(value is None for value in values):
        return None
    result = 0
    for value in values:
        result = (result << 16) | value  # type: ignore[operator]
    return result


def signed(raw: dict[int, int], address: int, count: int = 1) -> int | None:
    value = unsigned(raw, address, count)
    if value is None:
        return None
    bits = count * 16
    if value & (1 << (bits - 1)):
        value -= 1 << bits
    return value


def u32_scaled(raw: dict[int, int], address: int, factor: float) -> float | None:
    value = unsigned(raw, address, 2)
    return None if value is None else round(value * factor, 3)


def scaling(raw: dict[int, int], address: int, factor: float, *, signed_value: bool = False) -> float | None:
    value = signed(raw, address) if signed_value else unsigned(raw, address)
    return None if value is None else round(float(value) * factor, 3)


def textual(raw: dict[int, int], address: int, count: int) -> str:
    """Decodeer een hex/ASCII-serienummer uit opeenvolgende registers."""
    values = [unsigned(raw, address + offset) for offset in range(count)]
    if any(value is None for value in values):
        return ""
    text = "".join(f"{value:04X}" for value in values if value is not None)
    return text.strip("0") or text


def model_info(code: int | None) -> tuple[str, str, int, bool]:
    if code is None:
        return ("Solis", "Solis omvormer", 1, False)
    return MODELS.get(int(code), ("Solis", f"Solis model 0x{int(code):04X}", 1, False))


def decode(raw: dict[int, int], *, model_code: int | None = None) -> dict[str, Any]:
    """Vertaal ruwe inputregisters naar een vlak waardenmodel."""
    code = model_code if model_code is not None else unsigned(raw, 35000)
    family, model, phases, hybrid = model_info(code)
    values: dict[str, Any] = {
        "model_code": code,
        "model": model,
        "family": family,
        "phases": phases,
        "hybrid": hybrid,
        "serial": textual(raw, 33004, 16),
        "dsp_major": unsigned(raw, 33001),
        "dsp_minor": unsigned(raw, 33021),
        "pv_power_w": unsigned(raw, 33057, 2),
        "pv_energy_kwh": unsigned(raw, 33029, 2),
        "pv_today_kwh": scaling(raw, 33035, 0.1),
        "inverter_temp_c": scaling(raw, 33093, 0.1, signed_value=True),
        "mppt1_voltage_v": scaling(raw, 33049, 0.1),
        "mppt1_current_a": scaling(raw, 33050, 0.1),
        "mppt2_voltage_v": scaling(raw, 33051, 0.1),
        "mppt2_current_a": scaling(raw, 33052, 0.1),
        "battery_soc_pct": unsigned(raw, 33139),
        "battery_soh_pct": unsigned(raw, 33140),
        "battery_voltage_v": scaling(raw, 33133, 0.1),
        "battery_current_a": scaling(raw, 33134, 0.1, signed_value=True),
        "battery_direction": unsigned(raw, 33135),
        "battery_power_magnitude_w": unsigned(raw, 33149, 2),
        "battery_charge_kwh": unsigned(raw, 33161, 2),
        "battery_discharge_kwh": unsigned(raw, 33165, 2),
        "battery_temperature_c": scaling(raw, 33043, 0.1, signed_value=True)
        if scaling(raw, 33043, 0.1, signed_value=True) is not None
        else scaling(raw, 33096, 0.1, signed_value=True),
        "grid_power_w": None,
        "meter_power_w": None,
        "grid_import_kwh": unsigned(raw, 33169, 2),
        "grid_export_kwh": unsigned(raw, 33173, 2),
        "load_power_w": scaling(raw, 33147, 1.0, signed_value=True),
        "meter_frequency_hz": scaling(raw, 33282, 0.01),
        "meter_import_kwh": u32_scaled(raw, 33283, 0.01),
        "meter_export_kwh": u32_scaled(raw, 33285, 0.01),
        "meter_l1_power_w": None,
        "meter_l2_power_w": None,
        "meter_l3_power_w": None,
        "meter_l1_voltage_v": scaling(raw, 33251, 0.1),
        "meter_l2_voltage_v": scaling(raw, 33253, 0.1),
        "meter_l3_voltage_v": scaling(raw, 33255, 0.1),
        "meter_l1_current_a": scaling(raw, 33252, 0.01),
        "meter_l2_current_a": scaling(raw, 33254, 0.01),
        "meter_l3_current_a": scaling(raw, 33256, 0.01),
    }
    magnitude = values["battery_power_magnitude_w"]
    direction = values["battery_direction"]
    if magnitude is not None and direction is not None:
        values["battery_power_w"] = float(magnitude) * (-1.0 if direction == 1 else 1.0)
    else:
        values["battery_power_w"] = None
    # 33151/33152: AC-gridport totaal, positief = export volgens Solis.
    grid = signed(raw, 33151, 2)
    if grid is not None:
        values["grid_power_w"] = -float(grid)
    # 33263/33264 is de externe meter/CT-totaal; alleen gebruiken als die
    # daadwerkelijk is geïnstalleerd (optie ct_as_grid_meter).
    meter = signed(raw, 33263, 2)
    if meter is not None:
        values["meter_power_w"] = -float(meter)
    phase_power = [signed(raw, address, 2) for address in (33257, 33259, 33261)]
    if any(value is not None for value in phase_power):
        converted = [-float(value) if value is not None else None for value in phase_power]
        values["meter_l1_power_w"], values["meter_l2_power_w"], values["meter_l3_power_w"] = converted
    if values["grid_power_w"] is None and values["meter_power_w"] is not None:
        values["grid_power_w"] = values["meter_power_w"]
    if values["grid_power_w"] is None and values.get("load_power_w") is not None and values.get("pv_power_w") is not None:
        values["grid_power_w"] = float(values["load_power_w"]) - float(values["pv_power_w"])
    values["firmware"] = _firmware(values)
    return values


def _firmware(values: dict[str, Any]) -> str:
    major = values.get("dsp_major")
    minor = values.get("dsp_minor")
    if major is None or minor is None:
        return ""
    return f"{(int(major) & 0xFF):02X}{(int(minor) & 0xFF):02X}"


def encode_s32(value: int) -> list[int]:
    """Codeer een signed 32-bit waarde als twee big-endian Modbus-registers."""
    raw = struct.pack(">i", max(-(2**31), min(2**31 - 1, int(value))))
    high, low = struct.unpack(">HH", raw)
    return [high, low]


def decode_s32(words: list[int]) -> int:
    if len(words) < 2:
        return 0
    return struct.unpack(">i", struct.pack(">HH", words[0] & 0xFFFF, words[1] & 0xFFFF))[0]


def supported_control(raw: dict[int, int]) -> bool:
    return unsigned(raw, 34502) == 0xAA55


def control_capability(raw: dict[int, int]) -> int | None:
    return unsigned(raw, 34503)


__all__ = [
    "INPUT_BLOCKS",
    "MODELS",
    "control_capability",
    "decode",
    "decode_s32",
    "encode_s32",
    "model_info",
    "scaling",
    "signed",
    "supported_control",
    "textual",
    "unsigned",
]
