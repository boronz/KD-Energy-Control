"""Hulpfuncties voor meetkwaliteit en -leeftijd."""

from __future__ import annotations

from datetime import datetime

from .domain import MeasurementQuality, MeterReading
from .timeutil import UTC, ensure_utc


def measurement_age_s(timestamp: datetime | None, now: datetime | None = None) -> float | None:
    if timestamp is None:
        return None
    current = ensure_utc(now or datetime.now(UTC))
    return max(0.0, (current - ensure_utc(timestamp)).total_seconds())


def is_stale(
    timestamp: datetime | None,
    quality: MeasurementQuality,
    *,
    now: datetime | None = None,
    max_age_s: float,
) -> bool:
    if quality in (MeasurementQuality.STALE, MeasurementQuality.UNKNOWN):
        return True
    age = measurement_age_s(timestamp, now)
    return age is None or age > max(0.0, float(max_age_s))


def meter_health(meter: MeterReading | None, now: datetime | None = None) -> dict[str, object]:
    """Compacte gezondheidsinformatie voor status/API en de data-health-gate."""
    if meter is None:
        return {
            "available": False,
            "quality": MeasurementQuality.UNKNOWN.value,
            "received_age_s": None,
            "source_age_s": None,
            "sequence": 0,
        }
    current = ensure_utc(now or datetime.now(UTC))
    received = meter.received_ts or meter.ts
    source = meter.source_ts or meter.ts
    return {
        "available": True,
        "quality": meter.quality.value,
        "received_age_s": round(measurement_age_s(received, current) or 0.0, 2),
        "source_age_s": round(measurement_age_s(source, current) or 0.0, 2),
        "sequence": int(meter.sequence),
        "source": meter.source,
        "ts": received.isoformat(),
    }


__all__ = ["is_stale", "measurement_age_s", "meter_health"]
