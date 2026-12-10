from __future__ import annotations

from datetime import datetime, timedelta

from hems.core.domain import MeasurementQuality, MeterReading
from hems.core.measurements import is_stale, measurement_age_s, meter_health
from hems.core.timeutil import UTC


def test_meter_health_separates_received_and_source_age() -> None:
    now = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    meter = MeterReading(
        ts=now - timedelta(seconds=1),
        received_ts=now - timedelta(seconds=1),
        source_ts=now - timedelta(seconds=5),
        quality=MeasurementQuality.GOOD,
        sequence=7,
        source="deye_ct",
    )
    health = meter_health(meter, now)
    assert health["available"] is True
    assert health["quality"] == "good"
    assert health["received_age_s"] == 1.0
    assert health["source_age_s"] == 5.0
    assert health["sequence"] == 7


def test_measurement_staleness_uses_received_time_and_quality() -> None:
    now = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    assert measurement_age_s(now - timedelta(seconds=3), now) == 3.0
    assert is_stale(now - timedelta(seconds=3), MeasurementQuality.GOOD, now=now, max_age_s=5) is False
    assert is_stale(now - timedelta(seconds=6), MeasurementQuality.GOOD, now=now, max_age_s=5) is True
    assert is_stale(now, MeasurementQuality.STALE, now=now, max_age_s=5) is True
    assert is_stale(None, MeasurementQuality.GOOD, now=now, max_age_s=5) is True


def test_meter_without_measurement_metadata_is_unknown_health() -> None:
    health = meter_health(None)
    assert health["available"] is False
    assert health["quality"] == "unknown"
