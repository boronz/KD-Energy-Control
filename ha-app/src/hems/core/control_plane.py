"""Centrale commandoregie: prioriteit, owner en levenscyclus per asset.

Deze laag staat tussen planner/veiligheid en de adapters. Hij is bewust
onafhankelijk van FastAPI en van de runtime: de aanroeper levert een callback
die het uiteindelijke adaptercommando uitvoert.
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import IntEnum, StrEnum
from typing import Any
from uuid import uuid4

from ..config import HemsConfig
from .domain import CommandResult, ControlCommand, ControlSource
from .timeutil import UTC, ensure_utc


class AuthorityLevel(IntEnum):
    ADAPTER = 10
    OPTIMIZER = 50
    USER = 80
    SAFETY = 90
    DEADMAN = 100


SOURCE_AUTHORITY: dict[ControlSource, AuthorityLevel] = {
    ControlSource.ADAPTER: AuthorityLevel.ADAPTER,
    ControlSource.OPTIMIZER: AuthorityLevel.OPTIMIZER,
    ControlSource.USER: AuthorityLevel.USER,
    ControlSource.SAFETY: AuthorityLevel.SAFETY,
    ControlSource.DEADMAN: AuthorityLevel.DEADMAN,
}


class CommandState(StrEnum):
    PROPOSED = "proposed"
    VALIDATED = "validated"
    DISPATCHED = "dispatched"
    ACKNOWLEDGED = "acknowledged"
    OBSERVED = "observed"
    FAILED = "failed"
    SUPERSEDED = "superseded"
    EXPIRED = "expired"
    BLOCKED = "blocked"


@dataclass(slots=True)
class CommandRecord:
    command_id: str
    asset_id: str
    action: str
    source: str
    authority: int
    state: CommandState
    reason: str
    created_at: datetime
    valid_until: datetime | None
    message: str = ""
    applied: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "command_id": self.command_id,
            "asset_id": self.asset_id,
            "action": self.action,
            "source": self.source,
            "authority": self.authority,
            "state": self.state.value,
            "reason": self.reason,
            "created_at": self.created_at.isoformat(),
            "valid_until": self.valid_until.isoformat() if self.valid_until else None,
            "message": self.message,
            "applied": self.applied,
        }


@dataclass(slots=True)
class AssetAuthority:
    source: ControlSource
    priority: AuthorityLevel
    expires_at: datetime
    command_id: str = ""


ApplyCallback = Callable[[ControlCommand], Awaitable[CommandResult]]


class ControlPlane:
    """Eén owner en één levenscyclus per asset."""

    def __init__(self, config: HemsConfig, history_limit: int = 100) -> None:
        self.config = config
        self._locks: dict[str, asyncio.Lock] = {}
        self._authority: dict[str, AssetAuthority] = {}
        self._history: deque[CommandRecord] = deque(maxlen=max(10, history_limit))
        self._incidents: deque[dict[str, Any]] = deque(maxlen=max(10, history_limit))

    def _lock(self, asset_id: str) -> asyncio.Lock:
        lock = self._locks.get(asset_id)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[asset_id] = lock
        return lock

    def _authority_window(self, command: ControlCommand, now: datetime) -> datetime:
        if command.valid_until is not None:
            return ensure_utc(command.valid_until)
        source = command.source
        seconds = 30.0
        if source is ControlSource.SAFETY:
            seconds = 15.0
        elif source is ControlSource.DEADMAN:
            seconds = 60.0
        elif source is ControlSource.USER:
            seconds = 30.0
        return now + timedelta(seconds=seconds)

    def _record(self, record: CommandRecord) -> None:
        self._history.append(record)
        if record.state in (CommandState.FAILED, CommandState.BLOCKED, CommandState.EXPIRED, CommandState.SUPERSEDED):
            self._incidents.append(record.as_dict())

    async def submit(self, command: ControlCommand, apply: ApplyCallback) -> CommandResult:
        now = datetime.now(UTC)
        asset_id = command.asset_id
        priority = SOURCE_AUTHORITY.get(command.source, AuthorityLevel.ADAPTER)
        command_id = command.command_id or f"cp-{uuid4().hex[:12]}"
        command.command_id = command_id

        async with self._lock(asset_id):
            current = self._authority.get(asset_id)
            if current is not None and now >= current.expires_at:
                self._authority.pop(asset_id, None)
                current = None
            if current is not None and priority < current.priority:
                message = (
                    f"geblokkeerd door {current.source.value} "
                    f"(prioriteit {current.priority})"
                )
                record = CommandRecord(
                    command_id=command_id,
                    asset_id=asset_id,
                    action=command.action.value,
                    source=command.source.value,
                    authority=int(priority),
                    state=CommandState.BLOCKED,
                    reason=command.reason,
                    created_at=now,
                    valid_until=command.valid_until,
                    message=message,
                )
                self._record(record)
                return CommandResult(
                    asset_id=asset_id,
                    command_id=command_id,
                    ok=False,
                    applied=False,
                    message=message,
                )

            # Een nieuwer commando van gelijke of hogere prioriteit vervangt
            # het vorige: markeer het oude als superseded.
            if current is not None and current.command_id:
                self._supersede(current.command_id, now)

            record = CommandRecord(
                command_id=command_id,
                asset_id=asset_id,
                action=command.action.value,
                source=command.source.value,
                authority=int(priority),
                state=CommandState.VALIDATED,
                reason=command.reason,
                created_at=now,
                valid_until=command.valid_until,
            )
            record.state = CommandState.DISPATCHED
            try:
                result = await apply(command)
            except Exception as exc:
                record.state = CommandState.FAILED
                record.message = f"{type(exc).__name__}: {exc}"
                self._record(record)
                self._authority[asset_id] = AssetAuthority(
                    command.source, priority, self._authority_window(command, now), command_id
                )
                return CommandResult(
                    asset_id=asset_id,
                    command_id=command_id,
                    ok=False,
                    applied=False,
                    message=record.message,
                )

            record.applied = bool(result.applied)
            record.message = result.message
            record.state = CommandState.ACKNOWLEDGED if result.ok else CommandState.FAILED
            self._record(record)
            self._authority[asset_id] = AssetAuthority(
                command.source,
                priority,
                self._authority_window(command, now),
                command_id,
            )
            return result

    def _supersede(self, command_id: str, now: datetime) -> None:
        for record in reversed(self._history):
            if record.command_id == command_id and record.state in (
                CommandState.DISPATCHED,
                CommandState.ACKNOWLEDGED,
                CommandState.VALIDATED,
            ):
                record.state = CommandState.SUPERSEDED
                record.message = f"vervangen om {now.isoformat()}"
                self._incidents.append(record.as_dict())
                return

    def observe(self, asset_id: str, command_id: str, observed: bool, detail: str = "") -> bool:
        for record in reversed(self._history):
            if record.command_id == command_id and record.asset_id == asset_id:
                if observed:
                    record.state = CommandState.OBSERVED
                    record.message = detail or "effect bevestigd"
                return True
        return False

    def status(self) -> dict[str, Any]:
        now = datetime.now(UTC)
        return {
            "feature_enabled": bool(self.config.features.control_plane),
            "authorities": {
                asset_id: {
                    "source": authority.source.value,
                    "priority": int(authority.priority),
                    "expires_at": authority.expires_at.isoformat(),
                    "active": now < authority.expires_at,
                    "command_id": authority.command_id,
                }
                for asset_id, authority in self._authority.items()
            },
            "history": [record.as_dict() for record in list(self._history)[-20:]],
            "incidents": list(self._incidents)[-20:],
        }


__all__ = [
    "SOURCE_AUTHORITY",
    "ApplyCallback",
    "AssetAuthority",
    "AuthorityLevel",
    "CommandRecord",
    "CommandState",
    "ControlPlane",
]
