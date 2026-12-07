"""Optionele PV-, temperatuur- en weerforecast.

De forecastlaag is bewust geïsoleerd van de planner en de veiligheidslus:

* zonder forecast of bij een providerfout gebruikt de planner zijn bestaande
  fallback (actuele meting, geleerd profiel of het vaste profiel);
* de service cachet het laatste succesvolle antwoord en probeert niet bij elke
  MPC-cyclus opnieuw als de provider onbereikbaar is;
* de planner leest alleen een reeds opgehaalde reeks, nooit een HTTP-call in de
  veiligheidslus.

De eerste provider is Open-Meteo: gratis, zonder API-key, met uurwaarden voor
temperatuur en global tilted irradiance (GTI). De uurlijkse waarden worden voor
de kwartierplanning lineair geïnterpoleerd.
"""

from __future__ import annotations

import asyncio
import math
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Protocol

import httpx

from ..config import ForecastConfig, SiteConfig
from .timeutil import UTC, ensure_utc

DEFAULT_BASE_URL = "https://api.open-meteo.com/v1"


class ForecastError(RuntimeError):
    """De forecastprovider is onbereikbaar of levert onbruikbare data."""


@dataclass(frozen=True, slots=True)
class ForecastPoint:
    start: datetime
    end: datetime
    pv_w: float = 0.0
    temperature_c: float | None = None


@dataclass(frozen=True, slots=True)
class ForecastSeries:
    points: tuple[ForecastPoint, ...]
    source: str
    fetched_at: datetime
    warnings: tuple[str, ...] = field(default_factory=tuple)
    pv_available: bool = True

    def at(self, moment: datetime) -> tuple[float, float | None]:
        """Interpoleer PV en temperatuur op een willekeurig moment."""
        if not self.points:
            return 0.0, None
        moment = ensure_utc(moment)
        if len(self.points) == 1:
            point = self.points[0]
            if point.start <= moment <= point.end:
                return max(0.0, point.pv_w), point.temperature_c
            return 0.0, None
        if moment < self.points[0].start:
            return 0.0, self.points[0].temperature_c
        if moment > self.points[-1].end:
            return 0.0, self.points[-1].temperature_c
        if moment >= self.points[-1].start:
            point = self.points[-1]
            return max(0.0, point.pv_w), point.temperature_c
        for current, following in zip(self.points, self.points[1:], strict=False):
            if current.start <= moment <= following.start:
                span = (following.start - current.start).total_seconds()
                fraction = 0.0 if span <= 0 else (moment - current.start).total_seconds() / span
                pv = current.pv_w + (following.pv_w - current.pv_w) * fraction
                temp = _interpolate_optional(current.temperature_c, following.temperature_c, fraction)
                return max(0.0, pv), temp
        return 0.0, None

    def temperature_at(self, moment: datetime) -> float | None:
        return self.at(moment)[1]

    def pv_at(self, moment: datetime) -> float:
        return self.at(moment)[0]


class ForecastProvider(Protocol):
    async def fetch(
        self,
        latitude: float,
        longitude: float,
        start: datetime,
        end: datetime,
    ) -> ForecastSeries: ...


def _interpolate_optional(first: float | None, second: float | None, fraction: float) -> float | None:
    if first is None:
        return second
    if second is None:
        return first
    return first + (second - first) * fraction


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


class OpenMeteoForecastProvider:
    """Open-Meteo uurforecast met een eenvoudig PV-model op GTI."""

    name = "open_meteo"

    def __init__(
        self,
        forecast: ForecastConfig,
        *,
        base_url: str = DEFAULT_BASE_URL,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.forecast = forecast
        self.base_url = base_url.rstrip("/")
        self.transport = transport

    async def fetch(
        self,
        latitude: float,
        longitude: float,
        start: datetime,
        end: datetime,
    ) -> ForecastSeries:
        if not -90.0 <= latitude <= 90.0 or not -180.0 <= longitude <= 180.0:
            raise ForecastError("ongeldige locatie voor Open-Meteo")
        requested = ["temperature_2m"]
        if self.forecast.use_pv and self.forecast.pv_kwp > 0.0:
            requested.append("global_tilted_irradiance")
        params: dict[str, Any] = {
            "latitude": round(latitude, 5),
            "longitude": round(longitude, 5),
            "hourly": ",".join(requested),
            "timezone": "UTC",
            "timeformat": "unixtime",
            "forecast_days": 3,
        }
        if "global_tilted_irradiance" in requested:
            params["tilt"] = round(self.forecast.pv_tilt_deg, 1)
            params["azimuth"] = round(self.forecast.pv_azimuth_deg, 1)
        headers = {"User-Agent": "KD-Energy-Control/1.0"}
        try:
            async with httpx.AsyncClient(
                base_url=self.base_url,
                timeout=self.forecast.timeout_s,
                transport=self.transport,
                headers=headers,
            ) as client:
                response = await client.get("/forecast", params=params)
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ForecastError(f"Open-Meteo niet bereikbaar: {exc}") from exc
        try:
            payload = response.json()
        except ValueError as exc:
            raise ForecastError("Open-Meteo gaf geen geldige JSON") from exc
        if not isinstance(payload, dict):
            raise ForecastError("Open-Meteo gaf een onverwacht antwoord")
        hourly = payload.get("hourly")
        if not isinstance(hourly, dict):
            raise ForecastError("Open-Meteo-antwoord mist uurwaarden")
        times = hourly.get("time")
        temperatures = hourly.get("temperature_2m")
        irradiances = hourly.get("global_tilted_irradiance")
        if not isinstance(times, list) or not times:
            raise ForecastError("Open-Meteo-antwoord mist tijdstippen")
        if not isinstance(temperatures, list) or len(temperatures) != len(times):
            raise ForecastError("Open-Meteo-antwoord mist temperatuur")
        pv_values = irradiances if isinstance(irradiances, list) and len(irradiances) == len(times) else None
        warnings: list[str] = []
        if self.forecast.use_pv and self.forecast.pv_kwp > 0.0 and pv_values is None:
            warnings.append("Open-Meteo leverde geen GTI; PV-forecast is nul.")
        points: list[ForecastPoint] = []
        for index, raw_time in enumerate(times):
            try:
                timestamp = int(float(raw_time))
                point_start = datetime.fromtimestamp(timestamp, UTC)
            except (TypeError, ValueError, OSError):
                continue
            point_end = point_start + timedelta(hours=1)
            if point_end < start or point_start > end:
                continue
            temperature = _float_or_none(temperatures[index])
            gti = max(0.0, _float_or_zero(pv_values[index])) if pv_values is not None else 0.0
            pv_w = 0.0
            if self.forecast.use_pv and self.forecast.pv_kwp > 0.0 and gti > 0.0:
                ambient = temperature if temperature is not None else 20.0
                cell_temp = ambient + 0.03 * gti
                temperature_factor = 1.0 + (
                    self.forecast.temperature_coefficient_pct_per_c / 100.0
                ) * (cell_temp - 25.0)
                pv_w = (
                    self.forecast.pv_kwp
                    * gti
                    * max(0.0, 1.0 - self.forecast.system_loss_pct / 100.0)
                    * _clamp(temperature_factor, 0.5, 1.2)
                )
            points.append(
                ForecastPoint(
                    start=point_start,
                    end=point_end,
                    pv_w=max(0.0, pv_w),
                    temperature_c=temperature,
                )
            )
        if not points:
            raise ForecastError("Open-Meteo leverde geen bruikbare uren")
        points.sort(key=lambda item: item.start)
        return ForecastSeries(
            points=tuple(points),
            source=self.name,
            fetched_at=datetime.now(UTC),
            warnings=tuple(warnings),
            pv_available=bool(
                self.forecast.use_pv
                and self.forecast.pv_kwp > 0.0
                and pv_values is not None
            ),
        )


def _float_or_none(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _float_or_zero(value: Any) -> float:
    result = _float_or_none(value)
    return result if result is not None else 0.0


LocationResolver = Callable[[], Awaitable[tuple[float, float] | None]]


class ForecastService:
    """Cache en fallback rond een vervangbare forecastprovider."""

    def __init__(
        self,
        config: ForecastConfig,
        site: SiteConfig,
        *,
        location_resolver: LocationResolver | None = None,
        provider: ForecastProvider | None = None,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config = config
        self.site = site
        self.location_resolver = location_resolver
        self.provider = provider or OpenMeteoForecastProvider(config)
        self._now = now
        self._series: ForecastSeries | None = None
        self._fetched_monotonic: float | None = None
        self._last_attempt: float | None = None
        self._last_error = ""
        self._warnings: list[str] = []
        self._location: tuple[float, float] | None = None
        self._location_checked = False
        self._quality_samples = 0
        self._quality_abs_error = 0.0
        self._quality_bias = 0.0

    @property
    def enabled(self) -> bool:
        return bool(
            self.config.enabled
            and (self.config.use_pv or self.config.use_temperature)
            and self.provider is not None
        )

    def reset(self) -> None:
        self._series = None
        self._fetched_monotonic = None
        self._last_attempt = None
        self._last_error = ""
        self._warnings = []
        self._location = None
        self._location_checked = False
        self._quality_samples = 0
        self._quality_abs_error = 0.0
        self._quality_bias = 0.0

    def record_actual(self, predicted_w: float, actual_w: float) -> None:
        """Registreer forecastkwaliteit op basis van een actuele PV-meting."""
        error = float(predicted_w) - float(actual_w)
        self._quality_samples += 1
        self._quality_abs_error += abs(error)
        self._quality_bias += error

    async def _resolve_location(self) -> tuple[float, float] | None:
        if self._location is not None:
            return self._location
        if self.site.latitude is not None and self.site.longitude is not None:
            self._location = (float(self.site.latitude), float(self.site.longitude))
            return self._location
        if self._location_checked or not self.config.use_home_assistant_location:
            return None
        self._location_checked = True
        if self.location_resolver is None:
            return None
        try:
            location = await self.location_resolver()
        except Exception as exc:  # pragma: no cover - defensieve grens
            self._last_error = f"locatie via Home Assistant mislukt: {exc}"
            return None
        if location is None:
            return None
        self._location = (float(location[0]), float(location[1]))
        return self._location

    async def get(self, start: datetime, end: datetime) -> ForecastSeries | None:
        """Haal een forecast op, met cache en veilige fallback."""
        if not self.enabled:
            return None
        start, end = ensure_utc(start), ensure_utc(end)
        now = self._now()
        if self._series is not None and self._fetched_monotonic is not None:
            age = now - self._fetched_monotonic
            if age < self.config.refresh_interval_s:
                return self._series
        if self._last_attempt is not None and now - self._last_attempt < 60.0:
            return self._stale_series()
        location = await self._resolve_location()
        if location is None:
            self._last_error = "geen locatie voor forecast"
            return self._stale_series()
        self._last_attempt = now
        try:
            series = await asyncio.wait_for(
                self.provider.fetch(location[0], location[1], start, end),
                timeout=self.config.timeout_s + 1.0,
            )
        except (ForecastError, TimeoutError, OSError) as exc:
            self._last_error = str(exc) or "forecast-providerfout"
            self._warnings = [self._last_error]
            return self._stale_series(warning=self._last_error)
        except Exception as exc:  # pragma: no cover - laatste veiligheidsnet
            self._last_error = f"forecast mislukt: {exc}"
            self._warnings = [self._last_error]
            return self._stale_series(warning=self._last_error)
        self._series = series
        self._fetched_monotonic = now
        self._last_error = ""
        self._warnings = list(series.warnings)
        return series

    def _stale_series(self, warning: str | None = None) -> ForecastSeries | None:
        if self._series is None or self._fetched_monotonic is None:
            return None
        age = self._now() - self._fetched_monotonic
        if age > self.config.stale_after_s:
            return None
        if warning:
            self._series = ForecastSeries(
                points=self._series.points,
                source=self._series.source,
                fetched_at=self._series.fetched_at,
                warnings=tuple(dict.fromkeys((*self._series.warnings, warning))),
                pv_available=self._series.pv_available,
            )
        return self._series

    def current(self) -> ForecastSeries | None:
        return self._series

    def status(self) -> dict[str, Any]:
        age = None if self._fetched_monotonic is None else self._now() - self._fetched_monotonic
        return {
            "enabled": self.enabled,
            "available": self._series is not None and (age is None or age <= self.config.stale_after_s),
            "source": self._series.source if self._series is not None else self.config.provider,
            "fetched_at": self._series.fetched_at if self._series is not None else None,
            "age_s": age,
            "point_count": len(self._series.points) if self._series is not None else 0,
            "location": {"latitude": self._location[0], "longitude": self._location[1]}
            if self._location is not None
            else None,
            "error": self._last_error,
            "warnings": list(self._warnings),
            "quality": {
                "samples": self._quality_samples,
                "mae_w": self._quality_abs_error / self._quality_samples
                if self._quality_samples
                else None,
                "bias_w": self._quality_bias / self._quality_samples
                if self._quality_samples
                else None,
            },
        }


__all__ = [
    "DEFAULT_BASE_URL",
    "ForecastError",
    "ForecastPoint",
    "ForecastProvider",
    "ForecastSeries",
    "ForecastService",
    "OpenMeteoForecastProvider",
]
