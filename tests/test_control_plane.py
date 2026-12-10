from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from hems.config import DEFAULT_CONFIG
from hems.core.control_plane import CommandState, ControlPlane
from hems.core.domain import CommandAction, CommandResult, ControlCommand, ControlSource
from hems.core.timeutil import UTC


def _command(asset_id: str, source: ControlSource, value: float = 1.0) -> ControlCommand:
    return ControlCommand(
        asset_id=asset_id,
        action=CommandAction.SET_ON_OFF,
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
