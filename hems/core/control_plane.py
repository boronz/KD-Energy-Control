"""Centrale commandoregie: prioriteit, owner en levenscyclus per asset.

Deze laag staat tussen planner/veiligheid en de adapters. Hij is bewust
onafhankelijk van FastAPI en van de runtime: de aanroeper levert een callback
die het uiteindelijke adaptercommando uitvoert.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import IntEnum, StrEnum
from typing import Any
from uuid import uuid4

from ..config import HemsConfig
from .device_registry import DeviceRegistry
from .domain import CommandResult, ControlCommand, ControlSource, HouseState
from .intents import Intent
from .timeutil import UTC, ensure_utc


class AuthorityLevel(IntEnum):
    ADAPTER = 10
    OPTIMIZER = 50
    TASK = 60
    USER = 80
    SAFETY = 90
    DEADMAN = 100


SOURCE_AUTHORITY: dict[ControlSource, AuthorityLevel] = {
    ControlSource.ADAPTER: AuthorityLevel.ADAPTER,
    ControlSource.OPTIMIZER: AuthorityLevel.OPTIMIZER,
    ControlSource.TASK: AuthorityLevel.TASK,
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
    requested_value: float | None = None
    mode: str = ""
    observed_value: float | None = None
    observed_at: datetime | None = None
    shadow: bool = False
    actual_ok: bool | None = None
    actual_applied: bool | None = None
    actual_message: str = ""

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
            "requested_value": self.requested_value,
            "mode": self.mode,
            "observed_value": self.observed_value,
            "observed_at": self.observed_at.isoformat() if self.observed_at else None,
            "shadow": self.shadow,
            "actual_ok": self.actual_ok,
            "actual_applied": self.actual_applied,
            "actual_message": self.actual_message,
        }


@dataclass(slots=True)
class AssetAuthority:
    source: ControlSource
    priority: AuthorityLevel
    expires_at: datetime
    command_id: str = ""


ApplyCallback = Callable[[ControlCommand], Awaitable[CommandResult]]
EventSink = Callable[[str, dict[str, Any]], None]


class ControlPlane:
    """Eén owner en één levenscyclus per asset."""

    def __init__(
        self,
        config: HemsConfig,
        history_limit: int = 100,
        event_sink: EventSink | None = None,
        registry: DeviceRegistry | None = None,
        shadow: bool = False,
    ) -> None:
        self.config = config
        self._event_sink = event_sink
        self._registry = registry or DeviceRegistry(config)
        self.shadow = shadow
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
            self._emit("incident", record.as_dict())
        elif record.state is CommandState.OBSERVED:
            self._emit("observed", record.as_dict())

    def _emit(self, event: str, payload: dict[str, Any]) -> None:
        if self._event_sink is None:
            return
        # Een kapotte audit-sink mag de besturing niet blokkeren.
        with contextlib.suppress(Exception):
            self._event_sink(event, payload)

    def _prune_expired(self, now: datetime) -> None:
        for record in self._history:
            if record.state not in (
                CommandState.VALIDATED,
                CommandState.DISPATCHED,
                CommandState.ACKNOWLEDGED,
            ):
                continue
            if record.valid_until is None or now <= ensure_utc(record.valid_until):
                continue
            record.state = CommandState.EXPIRED
            record.message = f"verlopen om {now.isoformat()}"
            self._incidents.append(record.as_dict())
            self._emit("expired", record.as_dict())

    def validate(self, command: ControlCommand) -> str | None:
        descriptor = self._registry.get(command.asset_id)
        if descriptor is None:
            return None
        actions = {contract.action for contract in descriptor.contracts}
        if command.action not in actions:
            return (
                f"{command.asset_id} ondersteunt {command.action.value!r} niet "
                f"volgens het devicecontract"
            )
        for contract in descriptor.contracts:
            if (
                contract.action is command.action
                and contract.modes
                and command.mode
                and command.mode not in contract.modes
            ):
                return (
                    f"mode {command.mode!r} niet toegestaan voor "
                    f"{command.asset_id}; kies uit {', '.join(contract.modes)}"
                )
        return None

    async def submit_intent(self, intent: Intent, apply: ApplyCallback) -> CommandResult:
        return await self.submit(intent.to_command(), apply)

    async def submit(self, command: ControlCommand, apply: ApplyCallback) -> CommandResult:
        now = datetime.now(UTC)
        self._prune_expired(now)
        asset_id = command.asset_id
        priority = SOURCE_AUTHORITY.get(command.source, AuthorityLevel.ADAPTER)
        command_id = command.command_id or f"cp-{uuid4().hex[:12]}"
        command.command_id = command_id

        async with self._lock(asset_id):
            validation_error = self.validate(command)
            if validation_error is not None:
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
                    message=validation_error,
                    requested_value=command.value,
                    mode=command.mode,
                    shadow=self.shadow,
                )
                self._record(record)
                return CommandResult(
                    asset_id=asset_id,
                    command_id=command_id,
                    ok=False,
                    applied=False,
                    message=validation_error,
                )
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
                    requested_value=command.value,
                    mode=command.mode,
                    shadow=self.shadow,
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
                requested_value=command.value,
                mode=command.mode,
                shadow=self.shadow,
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
                self._emit("superseded", record.as_dict())
                return

    @staticmethod
    def _observation_tolerance(action: str, target: float) -> float:
        if action == "set_current":
            return max(0.5, abs(target) * 0.10)
        return max(100.0, abs(target) * 0.25)

    def observe_house(self, house: HouseState, now: datetime | None = None) -> int:
        """Markeer commando's als observed op basis van de eerstvolgende meting."""
        current = ensure_utc(now or datetime.now(UTC))
        observed = 0
        for record in reversed(self._history):
            if record.state is not CommandState.ACKNOWLEDGED:
                continue
            if (current - record.created_at).total_seconds() > 120.0:
                continue
            actual: float | None = None
            if record.action == "set_current" and house.ev is not None:
                actual = float(house.ev.current_a)
            elif record.action == "set_power" and house.battery is not None:
                actual = float(house.battery.power_w)
            if actual is None or record.requested_value is None:
                continue
            target = float(record.requested_value)
            if abs(abs(actual) - abs(target)) <= self._observation_tolerance(record.action, target):
                record.state = CommandState.OBSERVED
                record.observed_value = round(actual, 2)
                record.observed_at = current
                record.message = f"effect bevestigd: {actual:.2f}"
                self._emit("observed", record.as_dict())
                observed += 1
        return observed

    def record_emergency(self, reason: str, results: list[CommandResult]) -> None:
        """Registreer de dead-man-veiligstanden in dezelfde historie.

        De dead-man voert zijn veilige standen bewust rechtstreeks uit: hij moet
        niet door een lagere autoriteit geblokkeerd kunnen worden. De uitkomst
        wordt wel centraal vastgelegd en als hoogste autoriteit gemarkeerd.
        """
        now = datetime.now(UTC)
        for result in results:
            record = CommandRecord(
                command_id=result.command_id or f"deadman-{uuid4().hex[:12]}",
                asset_id=result.asset_id,
                action="safe_default",
                source=ControlSource.DEADMAN.value,
                authority=int(AuthorityLevel.DEADMAN),
                state=CommandState.ACKNOWLEDGED if result.ok else CommandState.FAILED,
                reason=reason,
                created_at=now,
                valid_until=None,
                message=result.message,
                applied=bool(result.applied),
            )
            self._record(record)
            self._authority[result.asset_id] = AssetAuthority(
                ControlSource.DEADMAN,
                AuthorityLevel.DEADMAN,
                now + timedelta(seconds=60.0),
                record.command_id,
            )

    def record_actual(self, command_id: str, result: CommandResult) -> bool:
        """Koppel het echte resultaat aan een shadow-beslissing."""
        for record in reversed(self._history):
            if record.command_id == command_id:
                record.actual_ok = result.ok
                record.actual_applied = result.applied
                record.actual_message = result.message
                self._emit("shadow_actual", record.as_dict())
                return True
        return False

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
        self._prune_expired(now)
        return {
            "feature_enabled": True,  # altijd aan sinds het verwijderen van de flag
            "shadow": self.shadow,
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
            "observed": sum(
                1 for record in self._history if record.state is CommandState.OBSERVED
            ),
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
