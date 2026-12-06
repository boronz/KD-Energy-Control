from __future__ import annotations

import asyncio

from hems.plugins.solis import plugin as solis_plugin
from hems.plugins.solis.control import SolisDispatchController
from hems.plugins.solis.profiles import decode, supported_control
from hems.plugins.solis.transports import SolisTransport


class FakeTransport(SolisTransport):
    def __init__(self) -> None:
        self.inputs: dict[int, int] = {
            35000: 0x2070,
            33004: 0x534F,
            33005: 0x4C49,
            33001: 0x001A,
            33021: 0x000B,
            33057: 0,
            33058: 4000,
            33133: 520,
            33134: 10,
            33135: 0,
            33139: 55,
            33149: 0,
            33150: 5000,
            33151: 0,
            33152: 1000,
            33257: 0,
            33258: 100,
            33259: 0,
            33260: 200,
            33261: 0,
            33262: 700,
            33251: 2300,
            33253: 2300,
            33255: 2300,
            34502: 0xAA55,
            34503: 1,
        }
        self.holding: dict[int, int] = {}
        self.writes: list[tuple[int, list[int]]] = []

    async def start(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def read_input(self, address: int, count: int = 1) -> list[int]:
        return [self.inputs.get(address + offset, 0) for offset in range(count)]

    async def read_holding(self, address: int, count: int = 1) -> list[int]:
        return [self.holding.get(address + offset, 0) for offset in range(count)]

    async def write_registers(self, address: int, values: list[int]) -> None:
        self.writes.append((address, list(values)))
        for offset, value in enumerate(values):
            self.holding[address + offset] = value & 0xFFFF


def test_decode_solis_hybrid_telemetry() -> None:
    transport = FakeTransport()
    raw = dict(transport.inputs)
    values = decode(raw)
    assert values["model_code"] == 0x2070
    assert values["phases"] == 3
    assert values["hybrid"] is True
    assert values["battery_soc_pct"] == 55
    assert values["battery_power_w"] == 5000
    # 33151 is positief = export; siteconventie is positief = import.
    assert values["grid_power_w"] == -1000
    assert values["meter_l1_power_w"] == -100
    assert values["firmware"] == "1A0B"
    assert supported_control(raw) is True


def test_plugin_preview_detects_dispatch(monkeypatch) -> None:
    transport = FakeTransport()
    monkeypatch.setattr(solis_plugin, "build_transport", lambda _options: transport)
    result = asyncio.run(solis_plugin.PLUGIN.preview({"host": "127.0.0.1"}))
    assert result["ok"] is True
    assert result["model"] == "S6 3-fase HV batterij 5-12 kW"
    assert result["phases"] == 3
    assert result["dispatch_supported"] is True
    assert result["control_ready"] is True
    assert result["values"]["battery_soc_pct"] == 55


def test_dispatch_controller_writes_two_blocks_and_releases() -> None:
    transport = FakeTransport()

    async def run() -> None:
        controller = SolisDispatchController(
            transport=transport,
            lock=asyncio.Lock(),
            max_charge_w=5000,
            max_discharge_w=5000,
            min_soc_pct=10,
            max_soc_pct=100,
            reserve_soc_pct=10,
            control_enabled=True,
        )
        controller.observe({"battery_soc_pct": 50})
        outcome = await controller.set_power(3000, allow_grid_charge=True)
        assert outcome.ok is True
        assert outcome.applied_w == 3000
        assert (44100, [1, 5, 0, 0, 0]) in transport.writes
        command = next(values for address, values in transport.writes if address == 44105)
        assert command[0] == 2
        assert command[1:3] == [0, 300]
        assert command[3] == 1 << 4
        await controller.stop()
        assert (44100, [0, 5, 0, 0, 0]) in transport.writes

    asyncio.run(run())


def test_controller_clamps_at_soc_limits() -> None:
    transport = FakeTransport()

    async def run() -> None:
        controller = SolisDispatchController(
            transport=transport,
            lock=asyncio.Lock(),
            max_charge_w=5000,
            max_discharge_w=5000,
            min_soc_pct=10,
            max_soc_pct=100,
            reserve_soc_pct=10,
            control_enabled=True,
        )
        controller.observe({"battery_soc_pct": 100})
        outcome = await controller.set_power(3000)
        assert outcome.applied_w == 0
        controller.observe({"battery_soc_pct": 10})
        outcome = await controller.set_power(-3000)
        assert outcome.applied_w == 0
        await controller.stop()

    asyncio.run(run())
