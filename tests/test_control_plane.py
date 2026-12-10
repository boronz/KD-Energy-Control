from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

import pytest

from hems.config import DEFAULT_CONFIG
from hems.core.control_plane import CommandState, ControlPlane
from hems.core.domain import CommandAction, CommandResult, ControlCommand, ControlSource
from hems.core.timeutil import UTC


def _command(asset_id: str, source: ControlSource, value: float = 1.0) -> ControlCommand:
    return ControlCommand(
        asset_id=asset_id,
        action=CommandAction.SET_POWER,
        value=value,
        source=source,
        reason=f"{source.value} test",
        created_at=datetime.now(UTC),
    )


@pytest.mark.asyncio
async def test_control_plane_safety_overrides_optimizer_and_blocks_lower_priority() -> None:
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.features.control_plane = True
    plane = ControlPlane(config)
    applied: list[ControlSource] = []

    async def apply(command: ControlCommand) -> CommandResult:
        applied.append(command.source)
        return CommandResult(
            asset_id=command.asset_id,
            command_id=command.command_id,
            ok=True,
            applied=True,
        )

    optimizer = await plane.submit(_command("load", ControlSource.OPTIMIZER), apply)
    assert optimizer.ok is True
    safety = await plane.submit(_command("load", ControlSource.SAFETY, 0.0), apply)
    assert safety.ok is True
    blocked = await plane.submit(_command("load", ControlSource.OPTIMIZER, 1.0), apply)
    assert blocked.ok is False
    assert blocked.applied is False
    assert "geblokkeerd" in blocked.message
    assert applied == [ControlSource.OPTIMIZER, ControlSource.SAFETY]

    status = plane.status()
    assert status["authorities"]["load"]["source"] == "safety"
    assert any(item["state"] == CommandState.BLOCKED.value for item in status["incidents"])


@pytest.mark.asyncio
async def test_control_plane_supersedes_same_or_higher_priority() -> None:
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.features.control_plane = True
    plane = ControlPlane(config)

    async def apply(command: ControlCommand) -> CommandResult:
        return CommandResult(
            asset_id=command.asset_id,
            command_id=command.command_id,
            ok=True,
            applied=True,
        )

    first = _command("battery", ControlSource.OPTIMIZER)
    second = _command("battery", ControlSource.OPTIMIZER, 2.0)
    await plane.submit(first, apply)
    await plane.submit(second, apply)
    status = plane.status()
    assert any(item["state"] == CommandState.SUPERSEDED.value for item in status["incidents"])


@pytest.mark.asyncio
async def test_control_plane_records_failed_apply() -> None:
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.features.control_plane = True
    plane = ControlPlane(config)

    async def apply(command: ControlCommand) -> CommandResult:
        return CommandResult(
            asset_id=command.asset_id,
            command_id=command.command_id,
            ok=False,
            applied=False,
            message="adapter weigert",
        )

    result = await plane.submit(_command("ev", ControlSource.USER), apply)
    assert result.ok is False
    status = plane.status()
    assert status["history"][-1]["state"] == "failed"


def test_control_plane_authority_window_respects_valid_until() -> None:
    config = DEFAULT_CONFIG.model_copy(deep=True)
    plane = ControlPlane(config)
    now = datetime.now(UTC)
    command = _command("battery", ControlSource.SAFETY)
    command.valid_until = now + timedelta(seconds=30)
    assert plane._authority_window(command, now) == command.valid_until


@pytest.mark.asyncio
async def test_control_plane_observes_ev_current_after_acknowledge() -> None:
    from hems.core.domain import EvState, HouseState

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.features.control_plane = True
    plane = ControlPlane(config)

    async def apply(command: ControlCommand) -> CommandResult:
        return CommandResult(
            asset_id=command.asset_id,
            command_id=command.command_id,
            ok=True,
            applied=True,
        )

    command = ControlCommand(
        asset_id="ev_charger",
        action=CommandAction.SET_CURRENT,
        value=6.0,
        source=ControlSource.USER,
        reason="EV-test",
    )
    await plane.submit(command, apply)
    observed = plane.observe_house(HouseState(ev=EvState(asset_id="ev_charger", current_a=6.1)))
    assert observed == 1
    assert plane.status()["history"][-1]["state"] == "observed"
    assert plane.status()["observed"] == 1


@pytest.mark.asyncio
async def test_control_plane_observes_battery_power_by_magnitude() -> None:
    from hems.core.domain import BatteryState, HouseState

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.features.control_plane = True
    plane = ControlPlane(config)

    async def apply(command: ControlCommand) -> CommandResult:
        return CommandResult(
            asset_id=command.asset_id,
            command_id=command.command_id,
            ok=True,
            applied=True,
        )

    command = ControlCommand(
        asset_id="battery",
        action=CommandAction.SET_POWER,
        value=-200.0,
        source=ControlSource.USER,
        reason="Batterijtest",
    )
    await plane.submit(command, apply)
    observed = plane.observe_house(HouseState(battery=BatteryState(power_w=250.0)))
    assert observed == 1
    assert plane.status()["history"][-1]["observed_value"] == 250.0


def test_control_plane_records_deadman_safe_defaults_as_highest_authority() -> None:
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.features.control_plane = True
    plane = ControlPlane(config)
    plane.record_emergency(
        "geen besturingscyclus",
        [
            CommandResult(
                asset_id="battery",
                command_id="deadman-battery",
                ok=True,
                applied=True,
                message="0 W",
            ),
            CommandResult(
                asset_id="ev_charger",
                command_id="deadman-ev",
                ok=False,
                applied=False,
                message="adapter offline",
            ),
        ],
    )
    status = plane.status()
    assert status["authorities"]["battery"]["source"] == "deadman"
    assert status["authorities"]["battery"]["priority"] == 100
    assert status["history"][-2]["action"] == "safe_default"
    assert any(item["state"] == "failed" for item in status["incidents"])


@pytest.mark.asyncio
async def test_control_plane_expires_acknowledged_command_after_valid_until() -> None:
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.features.control_plane = True
    events: list[str] = []
    plane = ControlPlane(config, event_sink=lambda event, _payload: events.append(event))

    async def apply(command: ControlCommand) -> CommandResult:
        return CommandResult(asset_id=command.asset_id, command_id=command.command_id, ok=True, applied=True)

    command = _command("battery", ControlSource.OPTIMIZER)
    command.valid_until = datetime.now(UTC) + timedelta(milliseconds=20)
    await plane.submit(command, apply)
    await asyncio.sleep(0.03)
    status = plane.status()
    assert any(item["state"] == "expired" for item in status["incidents"])
    assert "expired" in events


def test_intent_roundtrip_preserves_command_fields() -> None:
    from hems.core.intents import Intent

    command = ControlCommand(
        asset_id="battery",
        action=CommandAction.SET_POWER,
        value=-1200.0,
        mode="hold",
        payload={"allow_grid_charge": False},
        source=ControlSource.SAFETY,
        reason="intent-test",
    )
    intent = Intent.from_command(command)
    rebuilt = intent.to_command()
    assert rebuilt.asset_id == command.asset_id
    assert rebuilt.action is command.action
    assert rebuilt.value == command.value
    assert rebuilt.mode == command.mode
    assert rebuilt.source is command.source
    assert rebuilt.command_id


@pytest.mark.asyncio
async def test_control_plane_rejects_unsupported_device_action() -> None:
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.features.control_plane = True
    plane = ControlPlane(config)

    async def apply(command: ControlCommand) -> CommandResult:
        raise AssertionError("adapter mag niet worden aangeroepen")

    command = ControlCommand(
        asset_id="battery",
        action=CommandAction.SET_ON_OFF,
        source=ControlSource.OPTIMIZER,
        reason="ongeldige actie",
    )
    result = await plane.submit(command, apply)
    assert result.ok is False
    assert "ondersteunt" in result.message


@pytest.mark.asyncio
async def test_control_plane_rejects_mode_outside_contract() -> None:
    from hems.config import AdapterConfig
    from hems.core.domain import AssetConfig, AssetKind, Capability

    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.features.control_plane = True
    config.adapters = [AdapterConfig(id="generic", type="modbus", enabled=True)]
    config.assets = [
        AssetConfig(
            id="battery",
            name="Batterij",
            kind=AssetKind.BATTERY,
            adapter="generic",
            capabilities=[Capability.SET_POWER],
        )
    ]
    config.battery.asset_id = "battery"
    plane = ControlPlane(config)
    command = ControlCommand(
        asset_id="battery",
        action=CommandAction.SET_POWER,
        value=100.0,
        mode="hold",
        source=ControlSource.OPTIMIZER,
        reason="ongeldige mode",
    )
    result = await plane.submit(command, lambda _command: None)  # type: ignore[arg-type]
    assert result.ok is False
    assert "mode" in result.message


@pytest.mark.asyncio
async def test_shadow_plane_records_decision_and_actual_result() -> None:
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.features.control_plane = False
    config.features.shadow_control_plane = True
    plane = ControlPlane(config, shadow=True)

    async def no_hardware(command: ControlCommand) -> CommandResult:
        return CommandResult(
            asset_id=command.asset_id,
            command_id=command.command_id,
            ok=True,
            applied=False,
            message="shadow: geen actuatie",
        )

    command = ControlCommand(
        asset_id="battery",
        action=CommandAction.SET_POWER,
        value=-100.0,
        source=ControlSource.OPTIMIZER,
        reason="shadow-test",
    )
    await plane.submit(command, no_hardware)
    plane.record_actual(
        command.command_id,
        CommandResult(
            asset_id="battery",
            command_id=command.command_id,
            ok=True,
            applied=True,
            message="echte actuatie",
        ),
    )
    status = plane.status()
    assert status["shadow"] is True
    record = status["history"][-1]
    assert record["shadow"] is True
    assert record["actual_ok"] is True
    assert record["actual_applied"] is True
    assert record["actual_message"] == "echte actuatie"
