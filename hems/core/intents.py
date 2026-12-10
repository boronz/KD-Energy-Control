"""Expliciete intent-laag tussen planner/veiligheid en de control-plane."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal
from uuid import uuid4

from .domain import CommandAction, ControlCommand, ControlSource
from .timeutil import UTC, ensure_utc


@dataclass(frozen=True, slots=True)
class Intent:
    """Een gewenste uitkomst, nog vóór validatie en dispatch."""

    asset_id: str
    action: CommandAction
    value: float | None = None
    mode: Literal["setpoint", "self_consumption", "hold"] = "setpoint"
    payload: dict[str, Any] = field(default_factory=dict)
    source: ControlSource = ControlSource.OPTIMIZER
    reason: str = ""
    valid_until: datetime | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    intent_id: str = ""

    def to_command(self) -> ControlCommand:
        return ControlCommand(
            asset_id=self.asset_id,
            action=self.action,
            value=self.value,
            mode=self.mode,
            payload=dict(self.payload),
            source=self.source,
            reason=self.reason,
            valid_until=ensure_utc(self.valid_until) if self.valid_until else None,
            created_at=ensure_utc(self.created_at),
            command_id=self.intent_id or f"intent-{uuid4().hex[:12]}",
        )

    @classmethod
    def from_command(cls, command: ControlCommand) -> Intent:
        return cls(
            asset_id=command.asset_id,
            action=command.action,
            value=command.value,
            mode=command.mode,
            payload=dict(command.payload),
            source=command.source,
            reason=command.reason,
            valid_until=command.valid_until,
            created_at=command.created_at,
            intent_id=command.command_id,
        )


__all__ = ["Intent"]
