"""Per-woning geleerd baseloadmodel.

Het model is bewust klein en uitlegbaar: per weekdag/weekend en per kwartier
een mediane baseload uit het grootboek. Het wordt versieerd opgeslagen in de
`settings`-tabel, met een vorige versie voor rollback. Zonder voldoende data
valt het model terug op het vaste huishoudprofiel.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime, timedelta
from statistics import median
from typing import TYPE_CHECKING, Literal
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator

from .domain import DomainModel
from .load_profile import default_profile_w
from .timeutil import UTC, ensure_utc

if TYPE_CHECKING:
    from .ledger.store import LedgerStore

logger = logging.getLogger(__name__)

PROFILE_BINS = 192  # 2 dagtypen x 96 kwartieren
TRAIN_DAYS = 28
MIN_DAYS = 2
READY_DAYS = 7
READY_COVERAGE = 0.75


def _bin_index(moment: datetime, tz: ZoneInfo) -> int:
    local = moment.astimezone(tz)
    return (int(local.weekday() >= 5) * 96) + local.hour * 4 + local.minute // 15


def _fallback_profile(tz: ZoneInfo) -> list[float]:
    values: list[float] = []
    for index in range(PROFILE_BINS):
        weekend = index // 96
        slot = index % 96
        hour, minute = divmod(slot * 15, 60)
        moment = datetime(2026, 1, 5 + 5 * weekend, hour, minute, tzinfo=tz)
        values.append(round(default_profile_w(moment), 3))
    return values


class HomeModel(DomainModel):
    """Geleerde, versieerde parameters van één woning."""

    version: int = 1
    trained_at: datetime
    sample_days: int = 0
    sample_intervals: int = 0
    coverage: float = 0.0
    confidence: float = 0.0
    mae_w: float | None = None
    status: Literal["insufficient", "preliminary", "ready"] = "insufficient"
    baseload_profile_w: list[float] = Field(default_factory=lambda: [0.0] * PROFILE_BINS)
    notes: list[str] = Field(default_factory=list)

    @field_validator("trained_at")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)

    @field_validator("baseload_profile_w")
    @classmethod
    def _profile(cls, values: list[float]) -> list[float]:
        if len(values) != PROFILE_BINS:
            raise ValueError(f"baseloadprofiel moet {PROFILE_BINS} waarden hebben")
        return [max(0.0, float(value)) for value in values]

    def baseload_w(self, moment: datetime, tz: ZoneInfo) -> float:
        return self.baseload_profile_w[_bin_index(ensure_utc(moment), tz)]


class HomeModelStore:
    """Persist en rol het per-woning model terug via de settings-tabel."""

    CURRENT_KEY = "home_model"
    PREVIOUS_KEY = "home_model_previous"

    @classmethod
    def load(cls, store: LedgerStore) -> HomeModel | None:
        raw = store.get_setting(cls.CURRENT_KEY)
        if not raw:
            return None
        try:
            return HomeModel.model_validate_json(raw)
        except Exception:
            logger.warning("Opgeslagen thuismodel is ongeldig; fallback gebruikt.", exc_info=True)
            return None

    @classmethod
    def save(cls, store: LedgerStore, model: HomeModel) -> None:
        current = cls.load(store)
        if current is not None:
            store.set_setting(cls.PREVIOUS_KEY, current.model_dump_json())
        store.set_setting(cls.CURRENT_KEY, model.model_dump_json())

    @classmethod
    def rollback(cls, store: LedgerStore) -> HomeModel | None:
        raw = store.get_setting(cls.PREVIOUS_KEY)
        if not raw:
            return None
        try:
            previous = HomeModel.model_validate_json(raw)
        except Exception:
            logger.warning("Vorige modelversie is ongeldig; rollback geannuleerd.", exc_info=True)
            return None
        current = cls.load(store)
        if current is not None:
            store.set_setting(cls.PREVIOUS_KEY, current.model_dump_json())
        store.set_setting(cls.CURRENT_KEY, previous.model_dump_json())
        return previous


def train_home_model(
    store: LedgerStore,
    tz: ZoneInfo,
    *,
    now: datetime | None = None,
    days: int = TRAIN_DAYS,
) -> HomeModel:
    """Leer een baseloadprofiel uit afgesloten kwartierintervallen."""
    finish = ensure_utc(now or datetime.now(UTC))
    start = finish - timedelta(days=max(1, int(days)))
    rows = store.energy_intervals(start, finish)
    events: list[tuple[datetime, float, int]] = []
    sample_days: set[str] = set()
    for row in rows:
        try:
            moment = ensure_utc(datetime.fromisoformat(str(row["interval_start"]).replace("Z", "+00:00")))
            baseload_w = max(0.0, float(row.get("baseload_kwh") or 0.0) * 4.0 * 1000.0)
        except (TypeError, ValueError):
            continue
        index = _bin_index(moment, tz)
        events.append((moment, baseload_w, index))
        sample_days.add(moment.astimezone(tz).date().isoformat())

    events.sort(key=lambda item: item[0])
    split = max(0, int(len(events) * 0.8))
    training = events[:split]
    validation = events[split:]
    training_bins: dict[int, list[float]] = defaultdict(list)
    for _moment, value, index in training:
        training_bins[index].append(value)

    fallback = _fallback_profile(tz)
    profile: list[float] = []
    fallback_bins = 0
    for index in range(PROFILE_BINS):
        values = training_bins.get(index)
        if values:
            profile.append(round(float(median(values)), 3))
        else:
            profile.append(fallback[index])
            fallback_bins += 1

    errors = [
        abs(value - profile[index])
        for _moment, value, index in validation
        if index in training_bins
    ]
    coverage = len(training_bins) / PROFILE_BINS
    if len(events) < 96 or len(sample_days) < MIN_DAYS:
        status: Literal["insufficient", "preliminary", "ready"] = "insufficient"
    elif len(sample_days) < READY_DAYS or coverage < READY_COVERAGE:
        status = "preliminary"
    else:
        status = "ready"

    confidence = 0.0 if status == "insufficient" else min(1.0, len(sample_days) / 14.0) * coverage
    notes = [
        f"{len(events)} kwartierintervallen uit {len(sample_days)} dagen.",
        f"{fallback_bins} van {PROFILE_BINS} bins gebruiken het vaste profiel.",
    ]
    return HomeModel(
        trained_at=finish,
        sample_days=len(sample_days),
        sample_intervals=len(events),
        coverage=round(coverage, 4),
        confidence=round(confidence, 4),
        mae_w=round(sum(errors) / len(errors), 2) if errors else None,
        status=status,
        baseload_profile_w=profile,
        notes=notes,
    )


__all__ = ["PROFILE_BINS", "HomeModel", "HomeModelStore", "train_home_model"]
