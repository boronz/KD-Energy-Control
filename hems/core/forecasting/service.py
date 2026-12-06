"""Orkestratie van alle voorspelstromen voor één MPC-horizon."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

import httpx
from pydantic import BaseModel, Field, field_validator

from ...config import HemsConfig, heat_pump_is_controllable
from ..domain import ForecastPoint, ForecastSeries
from ..ledger.store import LedgerStore
from ..timeutil import UTC, ensure_utc
from .baseload import BaseloadForecaster, HeatPumpForecaster
from .pv import (
    ForecastSolarProvider,
    OpenMeteoProvider,
    SolcastProvider,
    WeatherForecast,
    apply_pv_provider_forecast,
    clear_sky_weather,
    pv_power_from_weather,
    weather_series,
)
from .thermal import ThermalModel

logger = logging.getLogger(__name__)


class ForecastBundle(BaseModel):
    slots: list[datetime]
    pv_w: list[float]
    baseload_w: list[float]
    temperature_c: list[float]
    pv_series: ForecastSeries
    baseload_series: ForecastSeries
    hp_w: list[float] = Field(default_factory=list)
    hp_series: ForecastSeries | None = None
    weather_source: str = "clear_sky"
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    warnings: list[str] = Field(default_factory=list)

    @field_validator("slots")
    @classmethod
    def _utc(cls, values: list[datetime]) -> list[datetime]:
        return [ensure_utc(value) for value in values]

    @field_validator("generated_at")
    @classmethod
    def _generated(cls, value: datetime) -> datetime:
        return ensure_utc(value)

    def model_post_init(self, __context: object) -> None:
        count = len(self.slots)
        for name, values in (
            ("pv_w", self.pv_w),
            ("baseload_w", self.baseload_w),
            ("temperature_c", self.temperature_c),
            ("hp_w", self.hp_w),
        ):
            if values and len(values) != count:
                raise ValueError(f"{name} heeft {len(values)} waarden voor {count} slots")


class ForecastService:
    def __init__(
        self,
        config: HemsConfig,
        store: LedgerStore | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.config = config
        self.store = store
        self.transport = transport
        self.baseload = BaseloadForecaster(config, store)
        self.heat_pump = None if heat_pump_is_controllable(config) else HeatPumpForecaster(config, store)
        self.thermal = ThermalModel.from_config(config)
        self._solcast_cache: dict[str, tuple[datetime, dict[datetime, float]]] = {}
        self._solcast_blocked_until: dict[str, datetime] = {}

    async def _weather(self, start: datetime, end: datetime, warnings: list[str]) -> WeatherForecast:
        provider = self.config.forecast.weather_provider
        if provider == "knmi":
            warnings.append("KNMI-koppeling vereist een datasetkeuze; Open-Meteo wordt als weersbron gebruikt.")
            provider = "open_meteo"
        if provider == "manual":
            return clear_sky_weather(self.config, start, end)
        try:
            return await OpenMeteoProvider(transport=self.transport).fetch(self.config, start, end)
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            warnings.append(f"Weersverwachting mislukt ({exc}); clear-sky-terugval gebruikt.")
            return clear_sky_weather(self.config, start, end)

    async def _solcast_site(
        self,
        site_id: str,
        start: datetime,
        end: datetime,
        warnings: list[str],
    ) -> dict[datetime, float] | None:
        now = datetime.now(UTC)
        cached = self._solcast_cache.get(site_id)
        blocked = self._solcast_blocked_until.get(site_id)
        if blocked is not None and now < blocked:
            warnings.append(f"Solcast-site {site_id} tijdelijk overgeslagen wegens 429.")
            return cached[1] if cached is not None else None
        if cached is not None and (now - cached[0]).total_seconds() < float(self.config.forecast.solcast_cache_s):
            return cached[1]
        try:
            mapping = await SolcastProvider(
                self.config.forecast.solcast_api_key,
                site_id,
                transport=self.transport,
            ).fetch(self.config, start, end)
            self._solcast_cache[site_id] = (now, mapping)
            self._solcast_blocked_until.pop(site_id, None)
            return mapping
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            warnings.append(f"Solcast-site {site_id} gaf HTTP {status}; dak overgeslagen.")
            if status == 429:
                self._solcast_blocked_until[site_id] = now + timedelta(seconds=float(self.config.forecast.solcast_retry_s))
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            warnings.append(f"Solcast-site {site_id} mislukt ({type(exc).__name__}); dak overgeslagen.")
        return cached[1] if cached is not None else None

    async def _pv(
        self,
        weather: WeatherForecast,
        slots: list[datetime],
        start: datetime,
        end: datetime,
        warnings: list[str],
    ) -> tuple[list[float], str]:
        provider = self.config.forecast.pv_provider
        if not self.config.forecast.arrays or self.config.forecast.total_kwp <= 0:
            # Geen PV-dak geconfigureerd: nooit een provider aanroepen. Dit
            # voorkomt onder meer nutteloze Solcast-429's na het verwijderen
            # van alle dakprofielen.
            return [0.0 for _ in slots], "none"
        if provider == "solcast" and len(self.config.forecast.arrays) > 1:
            solcast_values: list[float] = [0.0 for _ in slots]
            used = 0
            for array in self.config.forecast.arrays:
                site_id = array.solcast_site_id.strip() or self.config.forecast.solcast_site_id.strip()
                if not site_id:
                    warnings.append(f"Solcast-dak {array.name!r} heeft geen site-id; overgeslagen.")
                    continue
                mapping = await self._solcast_site(site_id, start, end, warnings)
                if mapping is not None:
                    used += 1
                    for index, value in enumerate(apply_pv_provider_forecast(self.config, slots, mapping)):
                        solcast_values[index] += value
            if used:
                return [round(value, 1) for value in solcast_values], "solcast"
            warnings.append("Geen enkel Solcast-dak kon worden opgehaald; fysiek PV-model gebruikt.")
        if provider in ("forecast_solar", "solcast"):
            try:
                if provider == "forecast_solar":
                    mapping = await ForecastSolarProvider(
                        self.config.forecast.forecast_solar_url, transport=self.transport
                    ).fetch(self.config, start, end)
                else:
                    site_id = self.config.forecast.solcast_site_id
                    if self.config.forecast.arrays:
                        site_id = self.config.forecast.arrays[0].solcast_site_id or site_id
                    mapping = await self._solcast_site(site_id, start, end, warnings)
                    if mapping is None:
                        raise ValueError("Solcast tijdelijk niet beschikbaar")
                if len(self.config.forecast.arrays) > 1:
                    warnings.append(
                        f"{provider} levert één siteforecast; meerdere dakoriëntaties worden hierin niet apart doorgerekend."
                    )
                return apply_pv_provider_forecast(self.config, slots, mapping), provider
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                warnings.append(f"PV-bron {provider} mislukt ({exc}); fysiek model gebruikt.")
        if provider == "knmi":
            warnings.append("KNMI-PV-bron valt terug op het fysieke PVLib-model met Open-Meteo-straling.")
        values: list[float] = [0.0 for _ in slots]
        for array in self.config.forecast.arrays:
            for index, value in enumerate(pv_power_from_weather(weather, slots, self.config, array)):
                values[index] += value
        return [round(value, 1) for value in values], "pvlib"

    async def build(self, now: datetime, slots: list[datetime]) -> ForecastBundle:
        now = ensure_utc(now)
        if not slots:
            raise ValueError("geen slots voor voorspelling")
        warns: list[str] = []
        step = (slots[-1] - slots[-2]) if len(slots) > 1 else timedelta(minutes=15)
        start, end = slots[0], slots[-1] + step
        weather = await self._weather(start, end, warns)
        pv_values, pv_source = await self._pv(weather, slots, start, end, warns)
        temperature_series, _ = weather_series(weather, slots)
        temperatures = [point.value for point in temperature_series.points]
        pv_series = ForecastSeries(
            kind="pv",
            points=[ForecastPoint(ts=slot, value=round(value, 1)) for slot, value in zip(slots, pv_values, strict=True)],
            source=pv_source,
            unit="W",
            quality=0.75 if weather.source != "clear_sky" else 0.35,
            warnings=list(warns),
        )
        baseload_values, baseload_source = self.baseload.predict(slots, temperatures)
        baseload_series = ForecastSeries(
            kind="baseload",
            points=[ForecastPoint(ts=slot, value=round(value, 1)) for slot, value in zip(slots, baseload_values, strict=True)],
            source=baseload_source,
            unit="W",
            quality=0.7 if baseload_source == "ml" else 0.4,
        )
        hp_values: list[float] = [0.0 for _ in slots]
        hp_series: ForecastSeries | None = None
        if self.heat_pump is not None:
            hp_values, hp_source = self.heat_pump.predict(slots, temperatures)
            hp_series = ForecastSeries(
                kind="heat_pump",
                points=[ForecastPoint(ts=slot, value=round(value, 1)) for slot, value in zip(slots, hp_values, strict=True)],
                source=hp_source,
                unit="W",
                quality=0.7 if hp_source == "ml" else 0.4,
            )
        bundle = ForecastBundle(
            slots=slots,
            pv_w=pv_values,
            baseload_w=baseload_values,
            temperature_c=temperatures,
            pv_series=pv_series,
            baseload_series=baseload_series,
            hp_w=hp_values,
            hp_series=hp_series,
            weather_source=weather.source,
            warnings=warns,
        )
        if self.store is not None:
            try:
                self.store.save_forecast(pv_series)
                self.store.save_forecast(baseload_series)
                if hp_series is not None:
                    self.store.save_forecast(hp_series)
                self.store.save_forecast(temperature_series)
            except Exception as exc:  # pragma: no cover - databasefout mag voorspelling niet blokkeren
                logger.warning("Voorspelling opslaan mislukt: %s", exc)
        return bundle


__all__ = ["ForecastBundle", "ForecastService", "ThermalModel"]
