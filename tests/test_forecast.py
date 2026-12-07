from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

import httpx
import pytest

from hems.config import ForecastConfig, SiteConfig
from hems.core.forecast import (
    ForecastError,
    ForecastPoint,
    ForecastSeries,
    ForecastService,
    OpenMeteoForecastProvider,
)
from hems.core.timeutil import UTC
from hems.plugins.ha_bridge.discovery import fetch_config


def _payload() -> dict[str, object]:
    start = datetime(2026, 6, 15, 12, tzinfo=UTC)
    times = [(start + timedelta(hours=index)).timestamp() for index in range(3)]
    return {
        "hourly": {
            "time": times,
            "temperature_2m": [20.0, 25.0, 18.0],
            "global_tilted_irradiance": [0.0, 1000.0, 500.0],
        }
    }


def _provider() -> OpenMeteoForecastProvider:
    config = ForecastConfig(enabled=True, pv_kwp=4.0, system_loss_pct=14.0)
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=_payload()))
    return OpenMeteoForecastProvider(config, transport=transport)


def test_open_meteo_builds_pv_and_temperature() -> None:
    start = datetime(2026, 6, 15, 12, tzinfo=UTC)
    series = asyncio.run(_provider().fetch(52.37, 4.89, start, start + timedelta(hours=2)))

    assert len(series.points) == 3
    assert series.points[1].pv_w == pytest.approx(3027.2)
    assert series.points[1].temperature_c == 25.0
    assert series.warnings == ()


def test_forecast_series_interpolates_to_quarters() -> None:
    start = datetime(2026, 6, 15, 12, tzinfo=UTC)
    points = (
        ForecastPoint(start=start, end=start + timedelta(hours=1), pv_w=1000.0, temperature_c=20.0),
        ForecastPoint(
            start=start + timedelta(hours=1),
            end=start + timedelta(hours=2),
            pv_w=2000.0,
            temperature_c=24.0,
        ),
    )
    series = ForecastSeries(points=points, source="test", fetched_at=start)

    pv, temperature = series.at(start + timedelta(minutes=30))

    assert pv == pytest.approx(1500.0)
    assert temperature == pytest.approx(22.0)


def test_open_meteo_error_is_wrapped() -> None:
    config = ForecastConfig(enabled=True, pv_kwp=4.0)
    transport = httpx.MockTransport(lambda request: httpx.Response(503))
    provider = OpenMeteoForecastProvider(config, transport=transport)

    with pytest.raises(ForecastError):
        asyncio.run(provider.fetch(52.37, 4.89, datetime.now(UTC), datetime.now(UTC)))


class _FailingProvider:
    async def fetch(self, latitude: float, longitude: float, start: datetime, end: datetime) -> ForecastSeries:
        raise ForecastError("provider down")


def test_service_falls_back_to_stale_cache() -> None:
    clock = [0.0]
    start = datetime(2026, 6, 15, 12, tzinfo=UTC)
    points = (
        ForecastPoint(start=start, end=start + timedelta(hours=1), pv_w=1000.0, temperature_c=20.0),
    )
    fresh = ForecastSeries(points=points, source="test", fetched_at=start)

    class _Provider:
        def __init__(self) -> None:
            self.fail = False

        async def fetch(self, *args, **kwargs) -> ForecastSeries:
            if self.fail:
                raise ForecastError("down")
            return fresh

    provider = _Provider()
    config = ForecastConfig(enabled=True, pv_kwp=4.0, refresh_interval_s=60)
    service = ForecastService(
        config,
        SiteConfig(latitude=52.37, longitude=4.89),
        provider=provider,
        now=lambda: clock[0],
    )
    first = asyncio.run(service.get(start, start + timedelta(hours=2)))
    assert first is fresh
    provider.fail = True
    clock[0] = 120.0
    stale = asyncio.run(service.get(start, start + timedelta(hours=2)))
    assert stale is not None
    assert stale.points == fresh.points
    assert "down" in stale.warnings


def test_service_without_location_does_not_call_provider() -> None:
    config = ForecastConfig(enabled=True, pv_kwp=4.0)
    service = ForecastService(config, SiteConfig())

    assert asyncio.run(service.get(datetime.now(UTC), datetime.now(UTC))) is None
    assert service.status()["error"] == "geen locatie voor forecast"


def test_disabled_service_returns_none() -> None:
    service = ForecastService(ForecastConfig(enabled=False), SiteConfig(latitude=52.37, longitude=4.89))

    assert asyncio.run(service.get(datetime.now(UTC), datetime.now(UTC))) is None


def test_service_resolves_location_from_home_assistant() -> None:
    start = datetime(2026, 6, 15, 12, tzinfo=UTC)
    points = (
        ForecastPoint(start=start, end=start + timedelta(hours=1), pv_w=1000.0, temperature_c=20.0),
    )
    series = ForecastSeries(points=points, source="test", fetched_at=start)
    seen: list[tuple[float, float]] = []

    class _Provider:
        async def fetch(self, latitude: float, longitude: float, start: datetime, end: datetime) -> ForecastSeries:
            seen.append((latitude, longitude))
            return series

    async def resolver() -> tuple[float, float]:
        return 52.37, 4.89

    service = ForecastService(
        ForecastConfig(enabled=True, pv_kwp=4.0),
        SiteConfig(),
        location_resolver=resolver,
        provider=_Provider(),
    )

    assert asyncio.run(service.get(start, start + timedelta(hours=2))) is series
    assert seen == [(52.37, 4.89)]
    assert service.status()["location"] == {"latitude": 52.37, "longitude": 4.89}


def test_fetch_ha_config_returns_location() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/config"
        return httpx.Response(200, json={"latitude": 52.37, "longitude": 4.89, "time_zone": "Europe/Amsterdam"})

    payload = asyncio.run(
        fetch_config("http://homeassistant:8123", "token", transport=httpx.MockTransport(handler))
    )

    assert payload["latitude"] == 52.37
    assert payload["longitude"] == 4.89


def test_open_meteo_without_gti_returns_temperature_only() -> None:
    start = datetime(2026, 6, 15, 12, tzinfo=UTC)
    payload = {
        "hourly": {
            "time": [(start + timedelta(hours=index)).timestamp() for index in range(2)],
            "temperature_2m": [18.0, 19.0],
        }
    }
    config = ForecastConfig(enabled=True, pv_kwp=4.0)
    provider = OpenMeteoForecastProvider(
        config,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload)),
    )

    series = asyncio.run(provider.fetch(52.37, 4.89, start, start + timedelta(hours=1)))

    assert series.pv_available is False
    assert series.points[0].pv_w == 0.0
    assert any("GTI" in warning for warning in series.warnings)


def test_forecast_interpolation_across_dst_boundary() -> None:
    # 2026-03-29 01:00 UTC is de Nederlandse zomertijdovergang.
    start = datetime(2026, 3, 29, 0, tzinfo=UTC)
    points = (
        ForecastPoint(start=start, end=start + timedelta(hours=1), pv_w=0.0, temperature_c=10.0),
        ForecastPoint(
            start=start + timedelta(hours=1),
            end=start + timedelta(hours=2),
            pv_w=1000.0,
            temperature_c=11.0,
        ),
        ForecastPoint(
            start=start + timedelta(hours=2),
            end=start + timedelta(hours=3),
            pv_w=2000.0,
            temperature_c=12.0,
        ),
    )
    series = ForecastSeries(points=points, source="test", fetched_at=start)

    pv, temperature = series.at(start + timedelta(minutes=90))

    assert pv == pytest.approx(1500.0)
    assert temperature == pytest.approx(11.5)


def test_forecast_quality_tracks_mae_and_bias() -> None:
    service = ForecastService(ForecastConfig(enabled=True), SiteConfig())
    service.record_actual(1000.0, 800.0)
    service.record_actual(500.0, 700.0)

    quality = service.status()["quality"]

    assert quality["samples"] == 2
    assert quality["mae_w"] == pytest.approx(200.0)
    assert quality["bias_w"] == pytest.approx(0.0)
