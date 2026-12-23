"""De continue HEMS-besturing: veiligheidslus, MPC-lus, grootboek en watchdog.

Twee snelheden:

* elke seconde: P1-fasestromen bewaken en de EV-laadstroom begrenzen;
* elke 5-15 minuten: prijzen en voorspellingen verversen, MILP/MPC oplossen en
  uitsluitend de eerste tijdstap naar de apparaten schrijven.

De veiligheidslus deelt nooit een solver met de MPC-lus en blijft daarom werken
als de optimizer vastloopt of een externe API traag is.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from ..adapters.base import AdapterEvent
from ..config import VERSION, HemsConfig, Settings
from ..core.control_plane import ControlPlane
from ..core.device_registry import battery_control_modes
from ..core.domain import (
    AssetKind,
    AssetState,
    BatteryState,
    Capability,
    CommandAction,
    CommandResult,
    ControlCommand,
    ControlSource,
    EvState,
    HouseState,
    OptimizationInput,
    OptimizationParams,
    OptimizerStatus,
    Plan,
    PlanSlot,
    PriceSeries,
    PriceSlot,
    RuntimeStatus,
    StrategyName,
    ThermalState,
    TimeSlot,
)
from ..core.forecast import ForecastSeries, ForecastService
from ..core.home_model import HomeModel, HomeModelStore, train_home_model
from ..core.intents import Intent
from ..core.ledger import LedgerRecorder, LedgerStore
from ..core.limits import effective_grid_limit_a, planning_limit_a
from ..core.load_profile import default_profile_w
from ..core.measurements import meter_health
from ..core.plan_validation import validate_plan
from ..core.pricing.engine import PriceService, TariffEngine
from ..core.pricing.providers import MarketPrice
from ..core.tasks import TaskEvent
from ..core.timeutil import DEFAULT_TZ, UTC, ensure_utc, floor_to, local_day_bounds, slot_grid
from ..plugins.discovery import DiscoveryManager
from ..plugins.ha_bridge.discovery import fetch_config
from .battery_group import BatteryGroupController, aggregate_battery_state, split_power
from .battery_zero_export import BatteryZeroExportPolicy
from .deadman import DeadmanSwitch
from .ev import EvController
from .manager import AdapterManager, AggregatedSnapshot, grid_state, meter_from_grid_state
from .mqtt import MqttExporter
from .safety import CommandGate, SafetyController
from .tasks_engine import TasksEngine, TasksTick
from .vehicle_soc import VehicleSocService, _ha_credentials

logger = logging.getLogger(__name__)

#: Hoe lang een niet-bevestigde stekkerstand opnieuw mag worden geprobeerd.
PLUG_HOLD_RETRY_S = 10.0
PLUG_HOLD_WARN_AFTER = 3


@dataclass
class _PlugHoldState:
    """Stand van een stekker die door een taak wordt vastgehouden."""

    desired: bool
    restore_to: bool
    last_sent_value: bool | None = None
    last_sent_at: float = 0.0
    attempts: int = 0
    warned: bool = False

MAX_PLANNING_HORIZON_H = 48


def _safety_command_urgent(command: ControlCommand) -> bool:
    """Veiligheidscommando's wachten nooit op de schrijfthrottle.

    De DLB, de noodafschakeling en het gefaseerde herstel mogen nooit worden
    opgehouden door een planner-write die kort daarvoor naar dezelfde asset
    ging; een vertraging van de noodactie schendt "veiligheid is leidend".
    """
    return command.source is ControlSource.SAFETY


class _EvHardwareAdapter:
    """Koppelt de EV-controller aan de adaptermanager van de runtime."""

    def __init__(self, runtime: HemsRuntime) -> None:
        self._runtime = runtime

    async def set_current(self, current_a: float, reason: str) -> CommandResult:
        return await self._runtime.write_ev_current(current_a, reason)

    async def set_phases(self, phases: int, reason: str) -> CommandResult:
        return await self._runtime.write_ev_phases(phases, reason)


class HemsRuntime:
    def __init__(self, settings: Settings, config: HemsConfig, store: LedgerStore) -> None:
        self.settings = settings
        self.config = config
        self.store = store
        self.tz = ZoneInfo(config.site.timezone or DEFAULT_TZ.key)
        self.adapters = AdapterManager(config)
        self.adapters.set_safe_mode(settings.safe_mode)
        self.battery_group = BatteryGroupController(config, self.adapters)
        self.discovery = DiscoveryManager()
        self.discovered_at: datetime | None = None
        self.price_service = PriceService(config, self.tz)
        self.forecast = self._build_forecast()
        self._forecast_series: ForecastSeries | None = None
        self.safety = SafetyController(config)
        self.control_plane = ControlPlane(config, event_sink=self._control_plane_event)
        self.gate = CommandGate(
            min_interval_s=config.safety.write_throttle_s,
            hysteresis=0.1,
            max_per_hour=120,
        )
        # De dead-man bewaakt de MPC-cyclus, niet de veiligheidslus: die laatste
        # heeft een eigen tijdsbewaking. De timeout is altijd ruimer dan een
        # volledige MPC-cyclus plus solver tijd.
        control_timeout = max(
            config.safety.deadman_timeout_s,
            config.optimizer.interval_s + 120,
        )
        self.deadman = DeadmanSwitch(control_timeout, config.safety.watchdog_enabled)
        self._last_safety_at: float | None = None
        self.ledger = LedgerRecorder(store, config)
        self.started_at = datetime.now(UTC)
        self._stop = asyncio.Event()
        self._tasks: list[asyncio.Task[Any]] = []
        self._read_lock = asyncio.Lock()
        self._snapshot = AggregatedSnapshot()
        self.house = HouseState(now=self.started_at)
        self.prices = PriceSeries(slots=[])
        self.plan: Plan | None = None
        self.optimizer_status = OptimizerStatus(strategy=config.optimizer.strategy)
        self.safety_status = self.safety.evaluate(None, None, None)[0]
        self.watchdog_status = self.deadman.check()[1]
        self.tasks = TasksEngine(self)
        self.warnings: list[str] = []
        self._adapter_warnings: list[str] = []
        self.restart_required = False
        self._last_house_read = 0.0
        self._last_sample = 0.0
        self._last_price_refresh = 0.0
        self._next_mpc_at: datetime | None = None
        self._last_dispatch_quarter: datetime | None = None
        self._battery_target_info: dict[str, Any] | None = None
        self._ev_controller = EvController()
        self._ev_controller.set_hardware(_EvHardwareAdapter(self))
        self._ev_status_reason = ""
        self._ev_assist_active = False
        self._ev_battery_guard_active = False
        self.battery_zero_export = BatteryZeroExportPolicy()
        self._zero_export_last = 0.0
        self._zero_export_phase_last: dict[int, float] = {}
        self.manual_battery_mode = "auto"
        self._manual_battery_task: asyncio.Task[Any] | None = None
        self._zero_export_task: asyncio.Task[Any] | None = None
        self._last_active_session_refresh = 0.0
        self.vehicle_soc = VehicleSocService()
        self._active_vehicle_override: str | None = None
        ev_asset = next((asset for asset in config.assets if asset.kind is AssetKind.EV_CHARGER), None)
        self.mqtt = MqttExporter(
            config.mqtt,
            self._mqtt_payload,
            asset_id=config.ev.asset_id or (ev_asset.id if ev_asset else "ev_charger"),
            asset_name=(ev_asset.name if ev_asset else "EV-laadpaal"),
            version=VERSION,
        )
        self._battery_plan_missing = False
        self._battery_export_guard = False
        self.home_model: HomeModel | None = None
        self._home_model_attempt_at = 0.0
        self._safe_applied = False
        self._running = False
        self._plug_hold_states: dict[str, _PlugHoldState] = {}
        self._plug_hold_retry_s = PLUG_HOLD_RETRY_S
        self._calibration_hold_since: datetime | None = None
        self._calib_weekday_cache: tuple[Any, int] | None = None
        self._load_plug_hold_states()

    # -- levenscyclus ---------------------------------------------------------

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self.started_at = datetime.now(UTC)
        self.settings.ensure_directories()
        errors = await self.adapters.start_all()
        self.warnings.extend(errors)
        self.deadman.touch()
        self._last_safety_at = time.monotonic()
        try:
            await self.refresh_prices()
            self._last_price_refresh = time.monotonic()
        except Exception as exc:
            self.warnings.append(f"Prijzen laden bij start mislukt: {exc}")
        with contextlib.suppress(Exception):
            await self.vehicle_soc.refresh(self.config, self.config.ev.active_profile, force=True)
        await self.refresh_house(force=True)
        await self._wait_for_devices()
        if self.config.optimizer.strategy is StrategyName.OFF:
            # Een setpoint uit een vorige run mag na een herstart niet blijven
            # hangen: draag de accu één keer over aan de omvormer.
            await self._enter_planner_off()
        self._tasks = [
            asyncio.create_task(self._safety_loop(), name="hems-safety"),
            asyncio.create_task(self._mpc_loop(), name="hems-mpc"),
            asyncio.create_task(self._ledger_loop(), name="hems-ledger"),
            asyncio.create_task(self._watchdog_loop(), name="hems-watchdog"),
            asyncio.create_task(self._discovery_loop(), name="hems-discovery"),
            asyncio.create_task(self._ev_control_loop(), name="hems-ev"),
            asyncio.create_task(self._soc_loop(), name="hems-soc"),
            asyncio.create_task(self._tasks_loop(), name="hems-tasks"),
        ]
        for task in self._tasks:
            task.add_done_callback(self._task_done)
        self._sync_zero_export_task()
        await self.mqtt.start()
        logger.info("HEMS runtime gestart (demo=%s, adapters=%s)", self.demo, list(self.adapters.adapters))

    async def _safe_defaults_for_restart(self) -> list[CommandResult]:
        """Veilige stand bij een nette herstart/update.

        In ``fast``-modus beheert Tibber de sessie. Een lopende sessie wordt
        daarom op minimumstroom gehouden in plaats van gestopt; een niet
        lopende sessie krijgt geen commando (HEMS start niet zelf).
        """
        ev = self.house.ev
        if self.config.ev.mode == "fast":
            if (
                ev is not None
                and ev.connected
                and ev.charging
                and float(ev.current_a or 0.0) > 0.1
            ):
                return await self.adapters.safe_defaults(
                    ev_current=self.config.ev.min_current_a
                )
            return await self.adapters.safe_defaults(include_ev=False)
        return await self.adapters.safe_defaults()

    async def stop(self) -> None:
        self._stop.set()
        with contextlib.suppress(Exception):
            await self.mqtt.stop()
        for task in self._tasks:
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
        manual_task = self._manual_battery_task
        self._manual_battery_task = None
        if manual_task is not None:
            manual_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await asyncio.gather(manual_task, return_exceptions=True)
        zero_task = self._zero_export_task
        self._zero_export_task = None
        if zero_task is not None:
            zero_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await asyncio.gather(zero_task, return_exceptions=True)
        try:
            await self._safe_defaults_for_restart()
        except Exception:
            logger.warning("Veilige stand bij afsluiten mislukt", exc_info=True)
        await self.adapters.stop_all()
        self._running = False
        logger.info("HEMS runtime gestopt")

    def _task_done(self, task: asyncio.Task[Any]) -> None:
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            logger.error("Achtergrondtaak %s gestopt met fout: %s", task.get_name(), exc, exc_info=exc)
            self.warnings.append(f"Taak {task.get_name()} gestopt: {exc}")

    @property
    def demo(self) -> bool:
        return any(adapter.type == "simulator" for adapter in self.adapters.adapters.values())

    @property
    def mode(self) -> Literal["live", "dry_run", "simulation"]:
        if self.demo:
            return "simulation"
        if not self.config.assets or self.config.optimizer.dry_run:
            return "dry_run"
        return "live"

    # -- lezen ----------------------------------------------------------------

    def _build_forecast(self) -> ForecastService:
        return ForecastService(
            self.config.forecast,
            self.config.site,
            location_resolver=self._ha_location,
        )

    async def _ha_location(self) -> tuple[float, float] | None:
        """Gebruik de locatie uit Home Assistant als die beschikbaar is."""
        credentials = _ha_credentials(self.config)
        if credentials is None:
            return None
        url, token, verify = credentials
        try:
            payload = await fetch_config(url, token, verify=verify)
        except Exception as exc:
            logger.info("HA-locatie ophalen mislukt: %s", exc)
            return None
        try:
            latitude = float(payload["latitude"])
            longitude = float(payload["longitude"])
        except (KeyError, TypeError, ValueError):
            return None
        if not -90.0 <= latitude <= 90.0 or not -180.0 <= longitude <= 180.0:
            return None
        return latitude, longitude

    async def refresh_house(self, force: bool = False) -> HouseState:
        if not force and time.monotonic() - self._last_house_read < 0.8:
            return self.house
        async with self._read_lock:
            self._snapshot = await self.adapters.read_all()
            self.house = self._build_house(self._snapshot)
            self.control_plane.observe_house(self.house)
            self._last_house_read = time.monotonic()
            # Adapterwaarschuwingen zijn vluchtig: ze gelden alleen voor de
            # laatst gelezen snapshot. Een oude "nog geen meting" mag dus niet
            # blijven hangen nadat de meter wel data levert.
            self._adapter_warnings = []
            for warning in self._snapshot.warnings[-5:]:
                if warning not in self._adapter_warnings:
                    self._adapter_warnings.append(warning)
        return self.house

    def _build_house(self, snapshot: AggregatedSnapshot) -> HouseState:
        now = datetime.now(UTC)
        states = snapshot.states
        meter = snapshot.meter
        if meter is None:
            grid = grid_state(states)
            if grid is not None:
                meter = meter_from_grid_state(grid, self.config.grid.phases)
        pv_w = sum(abs(state.power_w) for state in states if state.kind is AssetKind.PV_INVERTER)
        battery_state = self._battery_state(states)
        ev_state = self._ev_state(states, now)
        thermal = self._thermal_state(states)
        ev_power = ev_state.power_w if ev_state else 0.0
        hp_power = thermal.power_w if thermal else 0.0
        battery_charge = max(0.0, battery_state.power_w) if battery_state else 0.0
        battery_discharge = max(0.0, -battery_state.power_w) if battery_state else 0.0
        net = meter.net_power_w if meter else 0.0
        baseload = max(0.0, net + pv_w + battery_discharge - battery_charge - ev_power - hp_power)
        return HouseState(
            now=now,
            meter=meter,
            assets=states,
            battery=battery_state,
            ev=ev_state,
            thermal=thermal,
            pv_power_w=round(pv_w, 1),
            baseload_w=round(baseload, 1),
        )

    def _battery_state(self, states: list[AssetState]) -> BatteryState | None:
        return aggregate_battery_state(self.config, states)

    def _ev_state(self, states: list[AssetState], now: datetime) -> EvState | None:
        if not self.config.ev.enabled:
            return None
        state = next((item for item in states if item.asset_id == self.config.ev.asset_id), None)
        if state is None:
            return None
        extra = state.extra
        connected = bool(extra.get("connected", state.online))
        departure = self._next_departure(now)
        if extra.get("departure"):
            with contextlib.suppress(ValueError):
                departure = ensure_utc(datetime.fromisoformat(str(extra["departure"]).replace("Z", "+00:00")))
        soc = state.soc_pct if state.soc_pct is not None else extra.get("soc_pct")
        soc_source = "charger"
        soc_updated_at: datetime | None = state.ts
        soc_stale = soc is None
        profile = self._ev_profile()
        target_soc = _float_or(extra.get("target_soc_pct"), profile.target_soc_pct)
        range_km = _optional_float(extra.get("range_km"))
        if self.config.ev.soc_source == "home_assistant":
            external = self.vehicle_soc.usable(self.config, profile)
            if external.soc_pct is not None and not external.stale:
                soc = external.soc_pct
                soc_source = "home_assistant"
                soc_updated_at = external.updated_at
                soc_stale = False
                if external.target_soc_pct is not None:
                    target_soc = external.target_soc_pct
                if external.range_km is not None:
                    range_km = external.range_km
            elif soc is None and external.soc_pct is not None:
                soc = external.soc_pct
                soc_source = "home_assistant"
                soc_updated_at = external.updated_at
                soc_stale = True
        # De adapter rapporteert het gemeten/commandeerde fase-aantal in
        # ``state.phases``; ``extra["phases"]`` blijft als terugvaloptie.
        measured_phases = state.phases if state.phases in (1, 3) else extra.get("phases")
        phases = int(measured_phases) if measured_phases in (1, 3) else int(self.config.ev.phases)
        extra = dict(extra)
        extra["phases_measured"] = bool(measured_phases in (1, 3))
        configured_phase = int(self.config.ev.phase)
        state_phase = state.phase
        ev_phase = (
            configured_phase
            or self._asset_phase(self.config.ev.asset_id)
            or state_phase
            if phases == 1
            else None
        )
        ev = EvState(
            asset_id=state.asset_id,
            connected=connected,
            charging=bool(extra.get("charging", state.power_w > 0)),
            soc_pct=float(soc) if soc is not None else None,
            target_soc_pct=target_soc,
            minimum_soc_pct=float(profile.minimum_soc_pct),
            battery_capacity_kwh=profile.capacity_kwh,
            departure=departure,
            deadline_hard=profile.deadline_hard,
            power_w=state.power_w,
            current_a=float(state.current_a or 0.0),
            phases=phases,
            phase=ev_phase,
            vehicle=str(extra.get("vehicle", self.config.ev.vehicle)),
            tag=str(extra.get("tag", self.config.ev.tag)),
            session_id=str(extra["session_id"]) if extra.get("session_id") else None,
            mode=self.config.ev.mode,
            status_reason=self._ev_status_reason,
            soc_source=soc_source,
            soc_updated_at=soc_updated_at,
            soc_stale=soc_stale,
            range_km=range_km,
            extra=dict(extra),
        )
        return ev

    def _thermal_state(self, states: list[AssetState]) -> ThermalState | None:
        # Meten staat los van besturen: een alleen-lezen pomp (bijvoorbeeld
        # Weheat) levert wel temperaturen en vermogen, maar krijgt geen plan.
        state = next((item for item in states if item.asset_id == self.config.heat_pump.asset_id), None)
        if state is None:
            state = next((item for item in states if item.kind is AssetKind.HEAT_PUMP), None)
        if state is None:
            return None
        extra = state.extra
        return ThermalState(
            asset_id=state.asset_id,
            buffer_temp_c=_optional_float(extra.get("buffer_temp_c")),
            dhw_temp_c=_optional_float(extra.get("dhw_temp_c")),
            indoor_temp_c=_optional_float(extra.get("indoor_temp_c")),
            outdoor_temp_c=_optional_float(extra.get("outdoor_temp_c")),
            setpoint_c=_float_or(extra.get("setpoint_c"), 20.0),
            buffer_setpoint_c=_float_or(extra.get("buffer_setpoint_c"), 45.0),
            dhw_setpoint_c=_float_or(extra.get("dhw_setpoint_c"), 55.0),
            on=bool(extra.get("on", state.power_w > 0)),
            power_w=state.power_w,
            sg_ready_state=int(_float_or(extra.get("sg_ready_state"), 2.0)),
            phase=self._asset_phase(self.config.heat_pump.asset_id),
        )

    def _ev_profile(self):
        return self.config.ev.profile(self._active_vehicle_override or self.config.ev.active_vehicle)

    def _next_departure(self, now: datetime) -> datetime | None:
        return self._ev_profile().departure_for(now, self.tz)

    # -- prijzen en voorspellingen -------------------------------------------

    def _horizon_slots(self, now: datetime) -> list[TimeSlot]:
        start = floor_to(now, 15)
        configured = MAX_PLANNING_HORIZON_H * 4
        configured_end = start + timedelta(minutes=15 * configured)
        known_end: datetime | None = None
        for slot in self.prices.slots:
            if slot.end <= start:
                continue
            source = getattr(slot.source, "value", slot.source)
            if source != "fallback":
                known_end = slot.end if known_end is None else max(known_end, slot.end)
        # Plan niet verder dan de laatst gepubliceerde marktprijs. Zonder
        # bekende prijzen (bijv. bij de allereerste start) blijft de ingestelde
        # horizon als veilige bovengrens gelden.
        end = configured_end if known_end is None else min(configured_end, known_end)
        count = max(4, int((end - start).total_seconds() / 900.0))
        return [
            TimeSlot(start=start + timedelta(minutes=15 * index), end=start + timedelta(minutes=15 * (index + 1)))
            for index in range(count)
        ]

    async def refresh_prices(self) -> PriceSeries:
        now = datetime.now(UTC)
        start = floor_to(now, 15) - timedelta(hours=1)
        end = start + timedelta(hours=MAX_PLANNING_HORIZON_H + 3)
        try:
            series = await self.price_service.get_prices(start, end)
            self.warnings.extend(
                warning for warning in series.warnings[-3:] if "geen marktprijs" not in warning
            )
        except Exception as exc:
            logger.warning("Prijzen ophalen mislukt: %s", exc)
            self.warnings.append(f"Prijzen ophalen mislukt: {exc}")
            series = self.store.price_series(start, end)
            if not series.slots:
                engine = TariffEngine(self.config, self.tz)
                table = self.price_service.engine.tax_table(start)
                market = max(
                    0.0,
                    self.config.tariffs.fixed_import_eur_kwh / table.vat_factor
                    - table.energy_tax_electricity_excl_vat,
                )
                series = engine.build(
                    [
                        MarketPrice(slot, slot + timedelta(minutes=15), market, self.config.tariffs.price_source)
                        for slot in slot_grid(start, end)
                    ],
                    start,
                    end,
                )
        if series.slots:
            self.store.save_prices(series)
            self.prices = series
        return series

    def _prices_for_slots(self, slots: list[TimeSlot], now: datetime) -> list[PriceSlot]:
        lookup = {slot.start: slot for slot in self.prices.slots}
        engine = TariffEngine(self.config, self.tz)
        result: list[PriceSlot] = []
        fallback_market = max(0.0, self.config.tariffs.fixed_import_eur_kwh / 1.21)
        for slot in slots:
            price = lookup.get(slot.start)
            if price is None or price.end != slot.end:
                price = engine.price_for(slot.start, slot.end, fallback_market)
            result.append(price)
        return result

    def _load_arrays(
        self,
        slots: list[TimeSlot],
        forecast: ForecastSeries | None = None,
    ) -> tuple[list[float], list[float], list[float]]:
        """Gebruik actuele metingen, forecast en een geleerd baseloadprofiel.

        Het eerste kwartier krijgt altijd de echte PV- en baseloadmeting. Voor
        de volgende kwartieren gebruikt de planner eerst een beschikbare
        forecast, daarna het geleerde PV-profiel en anders de gemeten PV-vorm
        van gisteren (persistence); ontbreekt ook die, dan 0 W. Zonder forecast
        blijft de planner dus volledig werken.
        """
        if not slots:
            return [], [], []
        pv = [0.0 for _ in slots]
        baseload = self._historical_baseload_w(slots)
        pv_source: str | None = None
        if forecast is not None and self.config.forecast.use_pv and forecast.pv_available:
            pv = [
                max(0.0, forecast.pv_at(slot.start + (slot.end - slot.start) / 2))
                for slot in slots
            ]
            pv_source = "forecast"
        elif self.config.optimizer.use_learned_pv_profile:
            self._ensure_home_model()
            model = self.home_model
            if (
                model is not None
                and model.status != "insufficient"
                and model.pv_coverage >= 0.5
            ):
                pv = [model.pv_w(slot.start, self.tz) for slot in slots]
                pv_source = "learned"
        if pv_source is None:
            pv = self._persisted_pv_w(slots)
        measured_pv = max(0.0, float(self.house.pv_power_w))
        measured_baseload = max(0.0, float(self.house.baseload_w))
        pv[0] = measured_pv
        if measured_baseload > 0.0:
            baseload[0] = measured_baseload
        return pv, baseload, [12.0 for _ in slots]

    def _persisted_pv_w(self, slots: list[TimeSlot]) -> list[float]:
        """PV-vorm van gisteren als goedkope persistence-fallback.

        Zonder forecast en zonder geleerd PV-profiel zou de MILP voor alle
        toekomstige kwartieren 0 W aan PV zien, waardoor het plan per kwartier
        verspringt zodra de echte meting binnenkomt. De gemeten vorm van
        gisteren (per kwartier van de dag) maakt het plan realistischer en
        stabieler. Ontbrekende of foutieve data valt terug op 0 W; deze laag
        blokkeert of vervangt de forecast nooit.
        """
        if not slots or self.store is None:
            return [0.0 for _ in slots]
        first_local = slots[0].start.astimezone(self.tz)
        day_start_local = first_local.replace(hour=0, minute=0, second=0, microsecond=0)
        day_start = day_start_local.astimezone(UTC)
        try:
            rows = self.store.energy_intervals(day_start - timedelta(days=1), day_start)
        except Exception:
            logger.warning(
                "PV-persistence lezen mislukt; 0 W-fallback gebruikt.",
                exc_info=True,
            )
            return [0.0 for _ in slots]
        buckets: dict[tuple[int, int], list[float]] = {}
        for row in rows:
            try:
                moment = datetime.fromisoformat(
                    str(row["interval_start"]).replace("Z", "+00:00")
                ).astimezone(self.tz)
                kwh = float(row.get("solar_kwh") or 0.0)
            except (TypeError, ValueError):
                continue
            buckets.setdefault(
                (int(moment.hour), int(moment.minute)), []
            ).append(kwh * 4.0 * 1000.0)
        result: list[float] = []
        for slot in slots:
            local = slot.start.astimezone(self.tz)
            values = buckets.get((local.hour, local.minute))
            result.append(sum(values) / len(values) if values else 0.0)
        return result

    def _ensure_home_model(self) -> None:
        """Laad of train het per-woning model; faal nooit hard."""
        now = datetime.now(UTC)
        if self.home_model is not None and now - self.home_model.trained_at < timedelta(hours=24):
            return
        if time.monotonic() - self._home_model_attempt_at < 3600.0:
            return
        self._home_model_attempt_at = time.monotonic()
        try:
            model = HomeModelStore.load(self.store)
            if model is None or now - model.trained_at >= timedelta(hours=24):
                model = train_home_model(self.store, self.tz, now=now)
                HomeModelStore.save(self.store, model)
            self.home_model = model
        except Exception:
            logger.warning("Thuismodel laden/trainen mislukt; fallback gebruikt.", exc_info=True)

    def refresh_home_model(self) -> HomeModel:
        """Forceer een nieuwe training en opslag (voor diagnostics/tests)."""
        model = train_home_model(self.store, self.tz)
        HomeModelStore.save(self.store, model)
        self.home_model = model
        return model

    def _historical_baseload_w(self, slots: list[TimeSlot]) -> list[float]:
        """Gemiddeld gemeten baseloadprofiel per weekdag/weekend en kwartier."""
        fallback = [default_profile_w(slot.start.astimezone(self.tz)) for slot in slots]
        self._ensure_home_model()
        if self.home_model is not None and self.home_model.status != "insufficient":
            return [self.home_model.baseload_w(slot.start, self.tz) for slot in slots]
        if self.store is None or not slots:
            return fallback
        end = datetime.now(UTC)
        try:
            rows = self.store.energy_intervals(end - timedelta(days=14), end)
        except Exception:
            logger.warning("Historisch baseloadprofiel lezen mislukt; profielfallback gebruikt.", exc_info=True)
            return fallback
        buckets: dict[tuple[int, int, int], list[float]] = {}
        for row in rows:
            try:
                moment = datetime.fromisoformat(
                    str(row["interval_start"]).replace("Z", "+00:00")
                ).astimezone(self.tz)
                kwh = float(row.get("baseload_kwh") or 0.0)
            except (TypeError, ValueError):
                continue
            key = (int(moment.weekday() >= 5), moment.hour, moment.minute)
            buckets.setdefault(key, []).append(kwh * 4.0 * 1000.0)
        averages = {
            key: sum(values) / len(values) for key, values in buckets.items() if values
        }
        result: list[float] = []
        for slot, default in zip(slots, fallback, strict=True):
            local = slot.start.astimezone(self.tz)
            key = (int(local.weekday() >= 5), local.hour, local.minute)
            result.append(averages.get(key, default))
        return result

    # -- MPC ------------------------------------------------------------------

    # -- batterijgezondheid: LFP-kalibratie & temperatuur --------------------

    def _effective_max_soc_pct(self, now: datetime) -> float:
        """Max. SOC, tijdelijk 100 % tijdens een kalibratiedag."""
        if self._calibration_active(now):
            return 100.0
        return float(self.config.battery.max_soc_pct)

    def _calibration_last(self) -> datetime | None:
        raw = self.store.get_setting("calibration_last")
        if not raw:
            return None
        try:
            return ensure_utc(datetime.fromisoformat(raw))
        except (TypeError, ValueError):
            return None

    def _calibration_weekday(self, now: datetime) -> int:
        day = int(self.config.battery.calibration_day)
        if 0 <= day <= 6:
            return day
        today = now.date().isoformat()
        if self._calib_weekday_cache is not None and self._calib_weekday_cache[0] == today:
            return self._calib_weekday_cache[1]
        totals: dict[int, list[float]] = {day: [] for day in range(7)}
        for slot in self.store.price_series(now - timedelta(days=28), now).slots:
            totals[slot.start.weekday()].append(float(slot.import_eur_kwh))
        means = {day: sum(values) / len(values) for day, values in totals.items() if values}
        weekday = min(means, key=lambda day: means[day]) if means else 6
        self._calib_weekday_cache = (today, weekday)
        return weekday

    def _calibration_active(self, now: datetime) -> bool:
        cfg = self.config.battery
        if not cfg.calibration_enabled or not cfg.enabled:
            return False
        last = self._calibration_last()
        if last is not None and (now.date() - last.date()).days < int(cfg.calibration_interval_days):
            return False
        return now.weekday() == self._calibration_weekday(now)

    def _check_calibration_complete(self, now: datetime) -> None:
        if not self._calibration_active(now):
            self._calibration_hold_since = None
            return
        battery = self.house.battery
        soc = battery.soc_pct if battery is not None else None
        hold_s = max(0.0, float(self.config.battery.calibration_hold_h)) * 3600.0
        if self._calibration_hold_since is None:
            if soc is not None and float(soc) >= 99.5:
                self._calibration_hold_since = now
            return
        elapsed_s = (now - self._calibration_hold_since).total_seconds()
        if elapsed_s >= hold_s:
            self.store.set_setting("calibration_last", now.isoformat())
            self._calibration_hold_since = None
            logger.info("LFP-kalibratie voltooid op %s", now.date().isoformat())
            return
        # De geplande ontlading na de hold kan de SoC net onder 99,5 % brengen
        # voordat deze controle de hold ziet afronden. Alleen een diepe dip
        # (onder het normale plafond minus 5 procentpunt) breekt de hold af.
        normal_max = max(0.0, min(100.0, float(self.config.battery.max_soc_pct)))
        if soc is not None and float(soc) < max(0.0, normal_max - 5.0):
            self._calibration_hold_since = None

    def _apply_calibration_target(self, data: OptimizationInput, now: datetime) -> bool:
        """Laad tijdens een kalibratiedag op naar 100 % en houd kort vast.

        Het doel ligt op het einde van de goedkoopste laadkwartieren plus
        ``calibration_hold_h``. Daarna geldt het normale ``max_soc_pct`` weer:
        de MILP ontlaadt het surplus boven dat plafond binnen de ontlaadgrace.
        Zo blijft de accu niet de rest van de dag op 100 % staan. De
        runtime-completion-check bewaakt de daadwerkelijke hold.
        """
        if not self._calibration_active(now):
            return False
        if data.battery is None or not data.params.battery_enabled:
            return False
        capacity = max(0.1, float(data.battery.capacity_kwh))
        data.params.battery_max_soc_pct = 100.0

        soc_pct = float(data.battery.soc_pct)
        charge_eff = max(0.05, min(1.0, float(data.battery.charge_efficiency or 0.95)))
        need_kwh = max(0.0, (1.0 - soc_pct / 100.0) * capacity / charge_eff)
        hold_h = max(0.0, float(self.config.battery.calibration_hold_h))
        per_slot_kwh = max(0.01, float(data.battery.max_charge_w) * 0.25 / 1000.0)
        n_slots = max(1, math.ceil(need_kwh / per_slot_kwh))
        ranked = sorted(
            range(len(data.slots)),
            key=lambda index: float(data.prices[index].import_eur_kwh),
        )
        topup_end = max(ensure_utc(data.slots[index].end) for index in ranked[:n_slots])
        deadline = min(
            topup_end + timedelta(hours=hold_h),
            ensure_utc(data.slots[-1].end),
        )
        # soc_kwh[target_index] is het SoC-punt op de deadline (de start van de
        # volgende kwartier-slot). Zo blijft de accu tot de deadline op 100 % en
        # begint de ontlading daarna.
        target_index = len(data.slots)
        target_end = ensure_utc(data.slots[-1].end)
        for index, slot in enumerate(data.slots):
            if ensure_utc(slot.end) >= deadline:
                target_index = index + 1
                target_end = ensure_utc(slot.end)
                break

        normal_max_soc = max(0.0, min(100.0, float(self.config.battery.max_soc_pct)))
        post_target_grace_slots = 0
        if normal_max_soc < 100.0 - 1e-9:
            surplus_kwh = (100.0 - normal_max_soc) / 100.0 * capacity
            max_discharge_w = max(0.0, float(data.battery.max_discharge_w))
            efficiency = max(0.05, min(1.0, float(data.battery.efficiency)))
            eta_discharge = (
                max(0.05, min(1.0, float(data.battery.discharge_efficiency)))
                if data.battery.discharge_efficiency is not None
                else math.sqrt(efficiency)
            )
            dt_h = 0.25
            if data.slots:
                dt_h = max(
                    0.01,
                    (
                        ensure_utc(data.slots[0].end) - ensure_utc(data.slots[0].start)
                    ).total_seconds()
                    / 3600.0,
                )
            if max_discharge_w > 0.0 and surplus_kwh > 0.0:
                per_slot_kwh = max(
                    0.01, max_discharge_w * dt_h / 1000.0 * eta_discharge
                )
                post_target_grace_slots = max(1, math.ceil(surplus_kwh / per_slot_kwh))

        data.params.battery_target_kwh = capacity
        data.params.battery_target_index = target_index
        data.params.battery_target_hard = True
        data.params.battery_target_max_price_eur_kwh = 0.0
        data.params.battery_post_target_max_soc_pct = (
            normal_max_soc if post_target_grace_slots > 0 else None
        )
        data.params.battery_post_target_grace_slots = post_target_grace_slots
        self._battery_target_info = {
            "target_kwh": round(capacity, 2),
            "requested_kwh": round(capacity, 2),
            "target_soc_pct": 100.0,
            "requested_soc_pct": 100.0,
            "index": target_index,
            "start": now.isoformat(),
            "end": target_end.isoformat(),
            "start_label": now.astimezone(self.tz).strftime("%H:%M"),
            "end_label": target_end.astimezone(self.tz).strftime("%H:%M"),
            "window_h": 0.0,
            "baseload_kwh": 0.0,
            "heat_pump_kwh": 0.0,
            "ev_kwh": 0.0,
            "pv_kwh": 0.0,
            "net_kwh": 0.0,
            "need_kwh": round(capacity, 2),
            "reserve_kwh": 0.0,
            "available_kwh": round(capacity, 2),
            "shortfall_kwh": 0.0,
            "feasible": True,
            "score_eur": 0.0,
            "reason": (
                "LFP-kalibratie: laden naar 100 % voor top-balancing, daarna "
                "ontladen tot het normale max. SoC."
            ),
        }
        return True

    def _battery_temperature_warnings(self) -> list[str]:
        battery = self.house.battery
        if battery is None or battery.temperature_c is None:
            return []
        temp = float(battery.temperature_c)
        cfg = self.config.battery
        warnings: list[str] = []
        if temp <= float(cfg.temp_charge_block_low_c):
            warnings.append(f"Accutemperatuur {temp:.0f} °C: laden geblokkeerd (kans op lithium-plating).")
        elif temp <= float(cfg.temp_warn_low_c):
            warnings.append(f"Accutemperatuur {temp:.0f} °C: koud, laden voorzichtig.")
        if temp >= float(cfg.temp_charge_block_high_c):
            warnings.append(f"Accutemperatuur {temp:.0f} °C: laden geblokkeerd (oververhitting).")
        elif temp >= float(cfg.temp_warn_high_c):
            warnings.append(f"Accutemperatuur {temp:.0f} °C: warm, versnelde veroudering.")
        return warnings

    def _temp_blocks_charge(self) -> bool:
        battery = self.house.battery
        if battery is None or battery.temperature_c is None:
            return False
        temp = float(battery.temperature_c)
        cfg = self.config.battery
        return temp <= float(cfg.temp_charge_block_low_c) or temp >= float(cfg.temp_charge_block_high_c)

    def _apply_dynamic_target(self, data: OptimizationInput) -> None:
        """Kies een duur venster en zet een haalbaar, hard SOC-doel.

        Het venster wordt gekozen op *vermeden kosten* (prijs x verwachte
        netto afname), niet alleen op de hoogste gemiddelde prijs. Vóór de
        solve wordt gecontroleerd of het doel met de huidige SOC, laadtijd,
        efficiëntie en toegestane netlading haalbaar is. Als dat niet zo is,
        wordt het doel verlaagd en wordt de reden in de planstatus gezet.
        """
        cfg = self.config.battery
        self_consumption = self.config.optimizer.strategy is StrategyName.SELF_CONSUMPTION
        if (
            self._calibration_active(ensure_utc(data.now))
            and data.battery is not None
            and data.params.battery_enabled
        ):
            # Het kalibratiedoel staat al in data.params en _battery_target_info;
            # het dynamische doel mag dat niet wissen of overschrijven.
            return
        self._battery_target_info = None
        if (not bool(cfg.dynamic_target) and not self_consumption) or data.battery is None or not data.params.battery_enabled:
            return
        if self._temp_blocks_charge():
            return
        if not bool(data.params.use_milp):
            self._battery_target_info = {"feasible": False, "reason": "Harde doelstelling vereist de MILP-optimizer."}
            return
        count = len(data.slots)
        if count < 2:
            return
        window = max(1, min(count, round(cfg.target_window_h * 4)))
        capacity = max(0.1, float(data.battery.capacity_kwh))
        min_soc = max(0.0, float(data.params.battery_min_soc_pct))
        max_soc = max(min_soc, float(data.params.battery_max_soc_pct))
        reserve_soc = min(max_soc, max(min_soc, float(data.params.battery_reserve_soc_pct)))
        max_kwh = capacity * max_soc / 100.0
        reserve_kwh = capacity * reserve_soc / 100.0
        stored_kwh = max(0.0, min(max_kwh, float(data.battery.soc_pct) / 100.0 * capacity))
        max_charge_w = max(0.0, float(data.battery.max_charge_w))
        efficiency = max(0.05, min(1.0, float(data.battery.efficiency)))
        eta_charge = float(math.sqrt(efficiency))
        max_charge_price = max(0.0, float(data.params.battery_max_charge_price_eur_kwh))
        grid_charge_allowed = bool(
            data.params.battery_allow_grid_charge and data.params.battery_grid_charge_tax_ack
        )

        def charge_energy_before(target_index: int) -> float:
            """Maximaal opslagbare energie uit toegestane laads slots vóór het doel."""
            if target_index <= 0 or max_charge_w <= 0:
                return 0.0
            total = 0.0
            for index in range(target_index):
                slot = data.slots[index]
                pv_w = max(0.0, float(data.pv_w[index]))
                price = float(data.prices[index].import_eur_kwh)
                grid_allowed_here = grid_charge_allowed and (max_charge_price <= 0.0 or price <= max_charge_price + 1e-9)
                if grid_allowed_here:
                    total += max_charge_w * eta_charge * float(slot.duration_h) / 1000.0
                elif pv_w > 0.0:
                    total += pv_w * eta_charge * float(slot.duration_h) / 1000.0
                if total >= max(0.0, max_kwh - stored_kwh):
                    break
            return max(0.0, total)

        def window_energy(start_index: int, end_index: int) -> tuple[float, float, float, float, float]:
            window_slots = data.slots[start_index:end_index]
            baseload_kwh = sum(
                max(0.0, float(data.baseload_w[index])) * float(slot.duration_h) / 1000.0
                for index, slot in zip(range(start_index, end_index), window_slots, strict=True)
            )
            pv_kwh = sum(
                max(0.0, float(data.pv_w[index])) * float(slot.duration_h) / 1000.0
                for index, slot in zip(range(start_index, end_index), window_slots, strict=True)
            )
            heat_pump_w = self._historical_heat_pump_w(
                window_slots, include=data.params.heat_pump_enabled
            )
            heat_pump_kwh = sum(
                power * float(slot.duration_h) / 1000.0
                for power, slot in zip(heat_pump_w, window_slots, strict=True)
            )
            ev_kwh = 0.0
            ev = data.ev
            if cfg.target_include_ev and ev is not None and ev.connected and ev.energy_needed_kwh:
                departure = ensure_utc(ev.departure) if ev.departure is not None else None
                if departure is not None and window_slots[0].start <= departure <= window_slots[-1].end:
                    ev_kwh = float(ev.energy_needed_kwh)
            return baseload_kwh, pv_kwh, heat_pump_kwh, ev_kwh, baseload_kwh + heat_pump_kwh + ev_kwh - pv_kwh

        best: dict[str, float] | None = None
        for start_index in range(1, count - window + 1):
            end_index = start_index + window
            baseload_kwh, pv_kwh, heat_pump_kwh, ev_kwh, net_kwh = window_energy(start_index, end_index)
            if net_kwh <= 0.0:
                continue
            requested_kwh = min(max_kwh, reserve_kwh + net_kwh * (1.0 + cfg.target_margin_pct / 100.0))
            if requested_kwh <= reserve_kwh + 0.1:
                continue
            available_kwh = charge_energy_before(start_index)
            feasible_kwh = min(requested_kwh, max_kwh, stored_kwh + available_kwh)
            if feasible_kwh < reserve_kwh + 0.1:
                continue
            average_price = sum(
                max(0.0, float(data.prices[index].import_eur_kwh))
                for index in range(start_index, end_index)
            ) / window
            avoided_eur = average_price * max(0.0, net_kwh)
            # Een volledig haalbaar doel is meer waard dan een hogere prijs
            # waarvan het doel noodgedwongen moet worden verlaagd.
            coverage = feasible_kwh / requested_kwh if requested_kwh > 0.0 else 0.0
            score = avoided_eur * coverage
            if best is None or score > best["score"] + 1e-9:
                best = {
                    "start": float(start_index),
                    "end": float(end_index),
                    "score": score,
                    "requested_kwh": requested_kwh,
                    "target_kwh": feasible_kwh,
                    "available_kwh": available_kwh,
                    "baseload_kwh": baseload_kwh,
                    "pv_kwh": pv_kwh,
                    "heat_pump_kwh": heat_pump_kwh,
                    "ev_kwh": ev_kwh,
                    "net_kwh": net_kwh,
                }
        if best is None:
            return
        start = int(best["start"])
        target_kwh = round(float(best["target_kwh"]), 4)
        requested_kwh = round(float(best["requested_kwh"]), 4)
        data.params.battery_target_kwh = target_kwh
        data.params.battery_target_index = start
        data.params.battery_target_hard = True
        # De harde SOC-conditie is leidend. De prijscap wordt al in de
        # haalbaarheidscheck toegepast; een tweede, afgeleide cap zou het doel
        # onbedoeld onhaalbaar maken.
        data.params.battery_target_max_price_eur_kwh = 0.0
        local_start = data.slots[start].start.astimezone(self.tz)
        local_end = data.slots[int(best["end"]) - 1].end.astimezone(self.tz)
        shortfall = max(0.0, requested_kwh - target_kwh)
        self._battery_target_info = {
            "target_kwh": round(target_kwh, 2),
            "requested_kwh": round(requested_kwh, 2),
            "target_soc_pct": round(target_kwh / capacity * 100.0, 1),
            "requested_soc_pct": round(requested_kwh / capacity * 100.0, 1),
            "index": start,
            "start": local_start.isoformat(),
            "end": local_end.isoformat(),
            "start_label": local_start.strftime("%H:%M"),
            "end_label": local_end.strftime("%H:%M"),
            "window_h": round(window / 4.0, 2),
            "baseload_kwh": round(float(best["baseload_kwh"]), 2),
            "heat_pump_kwh": round(float(best["heat_pump_kwh"]), 2),
            "ev_kwh": round(float(best["ev_kwh"]), 2),
            "pv_kwh": round(float(best["pv_kwh"]), 2),
            "net_kwh": round(float(best["net_kwh"]), 2),
            "need_kwh": round(float(best["net_kwh"]) * (1.0 + cfg.target_margin_pct / 100.0), 2),
            "reserve_kwh": round(reserve_kwh, 2),
            "available_kwh": round(float(best["available_kwh"]), 2),
            "shortfall_kwh": round(shortfall, 3),
            "feasible": shortfall <= 1e-6,
            "score_eur": round(float(best["score"]), 4),
            "reason": "" if shortfall <= 1e-6 else "Doel verlaagd: onvoldoende laadtijd of goedkope/toegestane laadcapaciteit vóór het venster.",
        }

    def _historical_heat_pump_w(
        self, slots: list[TimeSlot], *, include: bool
    ) -> list[float]:
        if not include:
            return [0.0 for _ in slots]
        fallback = (
            float(self.house.thermal.power_w)
            if self.house.thermal is not None and self.house.thermal.on
            else 0.0
        )
        if self.store is None:
            return [fallback for _ in slots]
        end = datetime.now(UTC)
        rows = self.store.energy_intervals(end - timedelta(days=14), end)
        buckets: dict[tuple[int, int, int], list[float]] = {}
        for row in rows:
            try:
                moment = datetime.fromisoformat(
                    str(row["interval_start"]).replace("Z", "+00:00")
                ).astimezone(self.tz)
            except (TypeError, ValueError):
                continue
            kwh = float(row.get("heat_pump_kwh") or 0.0)
            if kwh <= 0.0:
                continue
            key = (int(moment.weekday() >= 5), moment.hour, moment.minute)
            buckets.setdefault(key, []).append(kwh * 4.0 * 1000.0)
        averages = {
            key: sum(values) / len(values) for key, values in buckets.items() if values
        }
        result: list[float] = []
        for slot in slots:
            local = slot.start.astimezone(self.tz)
            key = (int(local.weekday() >= 5), local.hour, local.minute)
            result.append(averages.get(key, fallback))
        return result

    def _warn_target_shortfall(self, plan: Plan, data: OptimizationInput) -> None:
        info = self._battery_target_info
        if info is None:
            return
        if "target_soc_pct" not in info:
            reason = str(info.get("reason") or "Dynamisch laaddoel niet toegepast.")
            if reason not in plan.warnings:
                plan.warnings.append(reason)
            return
        if data.battery is None:
            return
        if float(info.get("shortfall_kwh") or 0.0) > 0.0:
            reason = str(info.get("reason") or "Doel verlaagd wegens onvoldoende laadcapaciteit.")
            if reason not in plan.warnings:
                plan.warnings.append(reason)
        target_soc = float(info["target_soc_pct"])
        index = int(info["index"])
        if index > 0:
            actual = plan.slots[index - 1].soc_pct if index - 1 < len(plan.slots) else None
        else:
            actual = data.battery.soc_pct
        if actual is not None and actual + max(1.0, target_soc * 0.02) < target_soc:
            message = (
                f"Dynamisch laaddoel niet gehaald: {actual:.0f}% om "
                f"{info['start_label']} in plaats van {target_soc:.0f}%."
            )
            if message not in plan.warnings:
                plan.warnings.append(message)
        if not data.params.use_milp:
            note = "Dynamisch laaddoel wordt alleen door de MILP ondersteund."
            if note not in plan.warnings:
                plan.warnings.append(note)

    async def run_optimizer(self) -> Plan | None:
        now = datetime.now(UTC)
        if self.config.optimizer.strategy is StrategyName.OFF:
            self.plan = None
            self.optimizer_status = OptimizerStatus(
                last_run=now,
                next_run=None,
                solver="off",
                feasible=True,
                strategy=StrategyName.OFF,
                error="",
                dry_run=self.config.optimizer.dry_run,
            )
            # De dead-man bewaakt de besturingscyclus; ook zonder planner moet
            # die blijven lopen, anders grijpt de watchdog onterecht in.
            self.deadman.touch(now)
            return None
        if not self.config.setup_completed:
            self.optimizer_status = OptimizerStatus(
                last_run=now,
                next_run=now + timedelta(seconds=self.config.optimizer.interval_s),
                strategy=self.config.optimizer.strategy,
                error="Setup nog niet voltooid; doorloop de prijsbron-wizard.",
                feasible=False,
            )
            return None
        if not self.config.assets:
            self.optimizer_status = OptimizerStatus(
                last_run=now,
                next_run=now + timedelta(seconds=self.config.optimizer.interval_s),
                strategy=self.config.optimizer.strategy,
                error="Geen apparaten geconfigureerd; voeg je P1-meter toe.",
                feasible=False,
            )
            return None
        slots = self._horizon_slots(now)
        prices = self._prices_for_slots(slots, now)
        forecast = await self.forecast.get(slots[0].start, slots[-1].end)
        self._forecast_series = forecast
        if (
            forecast is not None
            and forecast.pv_available
            and self.config.forecast.use_pv
        ):
            self.forecast.record_actual(
                forecast.pv_at(now),
                max(0.0, float(self.house.pv_power_w)),
            )
        pv, baseload, _ = self._load_arrays(slots, forecast)
        ev = self.house.ev
        if ev is not None and not ev.connected:
            ev = ev.model_copy(update={"departure": None, "energy_needed_kwh": 0.0})
        thermal = self.house.thermal
        if (
            thermal is not None
            and forecast is not None
            and self.config.forecast.use_temperature
        ):
            temperature = forecast.temperature_at(slots[0].start + (slots[0].end - slots[0].start) / 2)
            if temperature is not None:
                thermal = thermal.model_copy(update={"outdoor_temp_c": temperature})
        data = OptimizationInput(
            now=now,
            slots=slots,
            prices=prices,
            pv_w=pv,
            baseload_w=baseload,
            battery=self.house.battery,
            ev=ev,
            thermal=thermal,
            params=self._optimizer_params(ev),
        )
        self._check_calibration_complete(now)
        self._apply_calibration_target(data, now)
        self._apply_dynamic_target(data)
        self._battery_plan_missing = bool(
            self.config.battery.enabled and not data.params.battery_enabled
        )
        started = time.perf_counter()
        try:
            plan = await asyncio.to_thread(self._solve, data)
        except Exception as exc:
            logger.exception("Optimizer mislukt")
            self.optimizer_status = OptimizerStatus(
                last_run=now,
                next_run=now + timedelta(seconds=self.config.optimizer.interval_s),
                strategy=self.config.optimizer.strategy,
                error=str(exc),
                feasible=False,
            )
            self.warnings.append(f"Optimizer mislukt: {exc}")
            return self.plan
        solve_ms = (time.perf_counter() - started) * 1000.0
        plan.solve_ms = round(plan.solve_ms or solve_ms, 2)
        try:
            for issue in validate_plan(
                plan, self.config, battery_max_soc_pct=self._effective_max_soc_pct(now)
            ):
                if issue not in plan.warnings:
                    plan.warnings.append(issue)
        except Exception:
            logger.warning("Planvalidatie mislukt", exc_info=True)
        self.plan = plan
        self.optimizer_status = OptimizerStatus(
            last_run=now,
            next_run=now + timedelta(seconds=self.config.optimizer.interval_s),
            last_solve_ms=plan.solve_ms,
            solver=plan.solver,
            feasible=plan.feasible,
            objective_eur=plan.objective_eur,
            strategy=plan.strategy,
            error="" if plan.feasible else "; ".join(plan.warnings[:2]),
            dry_run=self.config.optimizer.dry_run,
        )
        try:
            self.store.save_plan(plan)
        except Exception:
            logger.warning("Plan opslaan mislukt", exc_info=True)
        self._warn_target_shortfall(plan, data)
        if self._battery_export_guard:
            message = (
                "Batterij-export uitgeschakeld: er is geen belastingcorrectie "
                "voor netstroom in de batterij geconfigureerd."
            )
            if message not in plan.warnings:
                plan.warnings.append(message)
            if message not in self.warnings:
                self.warnings.append(message)
        battery_warning = (
            "Batterij niet in plan: besturing (SET_POWER) is niet beschikbaar "
            "of de batterij is offline."
        )
        if self.config.battery.enabled and not data.params.battery_enabled:
            if battery_warning not in plan.warnings:
                plan.warnings.append(battery_warning)
            if battery_warning not in self.warnings:
                self.warnings.append(battery_warning)
        elif battery_warning in self.warnings:
            # Voorraadwaarschuwing uit een eerdere run opruimen zodra de
            # batterij weer bestuurbaar is; anders blijft /api/health onterecht
            # degraded na een trage Deye-start.
            self.warnings = [warning for warning in self.warnings if warning != battery_warning]
        self.deadman.touch(now)
        if self.config.optimizer.dry_run:
            logger.info("MPC dry-run: plan %s, € %.4f, solver %s", plan.plan_id, plan.objective_eur, plan.solver)
        else:
            await self._apply_plan(plan)
        for warning in plan.warnings[-3:]:
            if warning.startswith("Dynamisch laaddoel"):
                continue
            if warning not in self.warnings:
                self.warnings.append(warning)
        return plan

    def _planner_off_battery_mode(self) -> tuple[Literal["setpoint", "self_consumption", "hold"], str]:
        """Bepaal hoe de accu wordt overgedragen als de planner uit staat.

        De voorkeur is de lokale CT-loop van de omvormer: dan blijft eigen
        verbruik doorgaan zonder dat de HEMS plant. Kent de adapter die modus
        niet, dan valt de accu terug op een expliciete hold van 0 W.
        """
        asset = self.config.asset(self.config.battery.asset_id)
        adapter_type = ""
        if asset is not None:
            adapter = next(
                (item for item in self.config.adapters if item.id == asset.adapter),
                None,
            )
            adapter_type = adapter.type if adapter is not None else ""
        if "self_consumption" in battery_control_modes(adapter_type):
            return "self_consumption", "Planner uit: accu overgedragen aan de omvormer"
        return "hold", "Planner uit: accu passief (adapter kent geen lokale CT)"

    async def _enter_planner_off(self) -> None:
        """Zet de planner uit en geef elke bestuurbare asset één eindopdracht.

        Er blijft geen plan of setpoint achter: de accu gaat naar de omvormer,
        een lopende slimme EV-sessie stopt, SG-Ready gaat naar normaal en een
        eventuele curtailment wordt opgeheven. De veiligheidslus en de
        dead-man blijven gewoon draaien.
        """
        now = datetime.now(UTC)
        self.plan = None
        self._last_dispatch_quarter = None
        self.optimizer_status = OptimizerStatus(
            last_run=now,
            next_run=None,
            solver="off",
            feasible=True,
            strategy=StrategyName.OFF,
            error="",
            dry_run=self.config.optimizer.dry_run,
        )
        commands: list[ControlCommand] = []
        if self.config.battery.enabled and self.house.battery is not None:
            mode, reason = self._planner_off_battery_mode()
            commands.append(
                ControlCommand(
                    asset_id=self.config.battery.asset_id,
                    action=CommandAction.SET_POWER,
                    value=0.0,
                    mode=mode,
                    source=ControlSource.OPTIMIZER,
                    reason=reason,
                    created_at=now,
                )
            )
        hp_caps = self._asset_capabilities(self.config.heat_pump.asset_id)
        if self.config.heat_pump.enabled and (
            Capability.SG_READY in hp_caps or Capability.SET_ON_OFF in hp_caps
        ):
            commands.append(
                ControlCommand(
                    asset_id=self.config.heat_pump.asset_id,
                    action=CommandAction.SG_READY,
                    value=2.0,
                    source=ControlSource.OPTIMIZER,
                    reason="Planner uit: SG-Ready normaal",
                    created_at=now,
                )
            )
        pv_asset = next(
            (asset for asset in self.config.assets if asset.kind is AssetKind.PV_INVERTER),
            None,
        )
        if pv_asset is not None and Capability.CURTAIL in self._asset_capabilities(pv_asset.id):
            commands.append(
                ControlCommand(
                    asset_id=pv_asset.id,
                    action=CommandAction.CURTAIL,
                    value=0.0,
                    source=ControlSource.OPTIMIZER,
                    reason="Planner uit: curtailment opheffen",
                    created_at=now,
                )
            )
        for command in commands:
            if not self._command_supported(command):
                continue
            try:
                result = await self._apply_control(command)
                self.store.log_command(command, result)
            except Exception as exc:
                logger.warning("Eindopdracht bij planner uit mislukt", exc_info=True)
                self.warnings.append(f"Eindopdracht bij planner uit mislukt: {exc}")
                continue
            if result.ok:
                continue
            self.warnings.append(
                f"Eindopdracht bij planner uit op {command.asset_id}: {result.message}"
            )
            if (
                command.asset_id == self.config.battery.asset_id
                and command.mode == "self_consumption"
            ):
                # Mislukt de overdracht aan de omvormer, dan mag het oude
                # setpoint niet blijven staan: val terug op een expliciete 0 W.
                await self._fallback_battery_hold(now)
        if (
            self.config.ev.enabled
            and self.config.ev.mode == "smart"
            and self._ev_session_active()
        ):
            with contextlib.suppress(Exception):
                await self.write_ev_current(0.0, "Planner uit: EV-sessie gestopt")
        self.deadman.touch(now)

    async def _fallback_battery_hold(self, now: datetime) -> None:
        """Zet de accu op 0 W als overdragen aan de omvormer niet lukt."""
        command = ControlCommand(
            asset_id=self.config.battery.asset_id,
            action=CommandAction.SET_POWER,
            value=0.0,
            mode="hold",
            source=ControlSource.OPTIMIZER,
            reason="Planner uit: overdracht mislukt, accu passief",
            created_at=now,
        )
        if not self._command_supported(command):
            return
        try:
            result = await self._apply_control(command)
            self.store.log_command(command, result)
        except Exception as exc:
            logger.warning("Terugval naar 0 W mislukt", exc_info=True)
            self.warnings.append(f"Terugval naar 0 W mislukt: {exc}")
            return
        if result.ok:
            self.warnings.append(
                "Accu-overdracht mislukt; de accu staat nu expliciet op 0 W."
            )
        else:
            self.warnings.append(
                f"Terugval naar 0 W mislukt: {result.message}. Controleer de accu."
            )

    async def _apply_planner_mode_change(self, previous: StrategyName) -> None:
        """Voer de overgang tussen planner-modi uit.

        De planner uitzetten mag geen oud plan of blijvend setpoint achterlaten;
        hem weer aanzetten moet direct een nieuw plan opleveren in plaats van
        te wachten op de volgende MPC-ronde.
        """
        current = self.config.optimizer.strategy
        if current is previous:
            return
        if current is StrategyName.OFF:
            await self._enter_planner_off()
            return
        self._last_dispatch_quarter = None
        task = asyncio.create_task(self.run_optimizer())
        task.add_done_callback(
            lambda done: done.exception() if not done.cancelled() else None
        )

    @staticmethod
    def _solve(data: OptimizationInput) -> Plan:
        from ..core.optimizer import optimize

        return optimize(data)

    def _asset_phase(self, asset_id: str) -> int | None:
        asset = self.config.asset(asset_id)
        return asset.phase if asset is not None else None

    def _asset_capabilities(self, asset_id: str) -> set[Capability]:
        """Capabilities die de adapter nu echt kan (niet alleen de config)."""
        adapter = self.adapters.adapter_for_asset(asset_id)
        if adapter is not None:
            try:
                return adapter.capabilities(asset_id)
            except Exception:
                logger.debug("capabilities van %s lezen mislukt", asset_id, exc_info=True)
        asset = next((item for item in self.config.assets if item.id == asset_id), None)
        return set(asset.capabilities) if asset is not None else set()

    def _command_supported(self, command: ControlCommand) -> bool:
        mapping = {
            CommandAction.SET_POWER: Capability.SET_POWER,
            CommandAction.SET_CURRENT: Capability.SET_CURRENT,
            CommandAction.SET_ON_OFF: Capability.SET_ON_OFF,
            CommandAction.SET_CHARGING_PROFILE: Capability.SET_CHARGING_PROFILE,
            CommandAction.SET_SOC_TARGET: Capability.SET_SOC_TARGET,
            CommandAction.SET_PHASE_MODE: Capability.SET_PHASE_MODE,
            CommandAction.CURTAIL: Capability.CURTAIL,
            CommandAction.SG_READY: Capability.SG_READY,
        }
        capability = mapping.get(command.action)
        return capability is None or capability in self._asset_capabilities(command.asset_id)

    def _optimizer_params(self, ev: EvState | None) -> OptimizationParams:
        cfg = self.config
        battery_caps = self._asset_capabilities(cfg.battery.asset_id)
        battery_online = bool(self.house.battery is not None and self.house.battery.online)
        ev_caps = self._asset_capabilities(cfg.ev.asset_id)
        hp_caps = self._asset_capabilities(cfg.heat_pump.asset_id)
        pv_curtail = any(
            Capability.CURTAIL in self._asset_capabilities(asset.id)
            for asset in cfg.assets
            if asset.kind is AssetKind.PV_INVERTER
        )
        ev_min_current = cfg.ev.min_current_a
        ev_max_current = cfg.ev.max_current_a
        battery_allow_export = bool(cfg.battery.allow_export)
        saldering_active = self.price_service.engine.saldering_active(datetime.now(UTC))
        self._battery_export_guard = bool(
            battery_allow_export
            and cfg.battery.allow_grid_charge
            and cfg.battery.grid_charge_tax_ack
            and cfg.tariffs.tax_correction != "supplier"
            and not saldering_active
        )
        if self._battery_export_guard:
            # Zonder aantoonbare belastingcorrectie mag netstroom die in de
            # batterij zit niet als batterij-export naar het net terug.
            battery_allow_export = False
        planner = self.tasks.planner
        grid_charge = self._grid_charge_allowed()
        max_charge_price = float(cfg.battery.max_charge_price_eur_kwh)
        if planner.battery_max_charge_price_eur_kwh is not None:
            task_price = float(planner.battery_max_charge_price_eur_kwh)
            max_charge_price = min(max_charge_price, task_price) if max_charge_price > 0 else task_price
        return OptimizationParams(
            strategy=cfg.optimizer.strategy,
            battery_enabled=(
                cfg.battery.enabled
                and battery_online
                and Capability.SET_POWER in battery_caps
            ),
            battery_min_soc_pct=cfg.battery.min_soc_pct,
            battery_max_soc_pct=self._effective_max_soc_pct(datetime.now(UTC)),
            battery_reserve_soc_pct=cfg.battery.reserve_soc_pct,
            battery_degradation_eur_kwh=cfg.battery.degradation_cost_eur_kwh,
            battery_terminal_value_eur_kwh=cfg.battery.terminal_value_eur_kwh,
            battery_allow_export=battery_allow_export,
            battery_allow_grid_charge=grid_charge,
            battery_grid_charge_tax_ack=cfg.battery.grid_charge_tax_ack,
            battery_max_charge_price_eur_kwh=max_charge_price,
            battery_local_ct=bool(cfg.battery.local_self_consumption),
            battery_reserve_until_pct=(
                float(planner.battery_reserve_pct)
                if planner.battery_reserve_pct is not None
                else 0.0
            ),
            battery_reserve_until=planner.battery_reserve_until,
            ev_enabled=(
                cfg.ev.enabled
                and cfg.ev.mode == "smart"
                and ev is not None
                and ev.connected
                and Capability.SET_CURRENT in ev_caps
            ),
            ev_min_current_a=ev_min_current,
            ev_max_current_a=ev_max_current,
            ev_phases=cfg.ev.phases,
            ev_voltage_v=cfg.ev.voltage_v,
            ev_target_soc_pct=ev.target_soc_pct if ev else self._ev_profile().target_soc_pct,
            ev_minimum_soc_pct=ev.minimum_soc_pct if ev else self._ev_profile().minimum_soc_pct,
            ev_departure=ev.departure if ev else None,
            ev_deadline_hard=self._ev_profile().deadline_hard,
            ev_allow_battery_support=planner.ev_battery_support is not False,
            ev_battery_capacity_kwh=self._ev_profile().capacity_kwh,
            ev_charge_efficiency=cfg.ev.charge_efficiency,
            heat_pump_enabled=(
                cfg.heat_pump.enabled
                and self.house.thermal is not None
                and Capability.SET_ON_OFF in hp_caps
            ),
            heat_pump_max_w=cfg.heat_pump.max_power_w,
            heat_pump_min_w=cfg.heat_pump.min_power_w,
            heat_pump_min_run_slots=cfg.heat_pump.min_run_slots,
            heat_pump_min_off_slots=cfg.heat_pump.min_off_slots,
            grid_fuse_a=cfg.grid.fuse_a,
            grid_phases=cfg.grid.phases,
            grid_voltage_v=cfg.grid.voltage_v,
            grid_safety_margin_a=max(0.0, float(cfg.grid.fuse_a) - planning_limit_a(cfg)),
            max_grid_import_w=cfg.grid.max_import_w,
            max_grid_export_w=cfg.grid.max_export_w,
            allow_export=True,
            allow_curtailment=cfg.optimizer.allow_curtailment and pv_curtail,
            self_consumption_weight_eur_kwh=cfg.optimizer.self_consumption_weight_eur_kwh,
            prefer_full_power=cfg.optimizer.prefer_full_power,
            full_power_penalty_eur_kwh=cfg.optimizer.full_power_penalty_eur_kwh,
            comfort_band_c=cfg.heat_pump.comfort_band_c,
            soft_constraint_penalty_eur_kwh=cfg.optimizer.soft_constraint_penalty_eur_kwh,
            time_limit_s=cfg.optimizer.time_limit_s,
            mip_gap=cfg.optimizer.mip_gap,
            use_milp=cfg.optimizer.use_milp,
        )

    @staticmethod
    def _slot_at(plan: Plan, moment: datetime) -> PlanSlot | None:
        return next((slot for slot in plan.slots if slot.start <= moment < slot.end), None)

    async def _dispatch_quarter(self, now: datetime) -> None:
        """Pas het plan voor het nieuwe kwartier toe zonder op de MPC-run te wachten.

        De MPC-lus start niet noodzakelijk op de kwartiergrens. Zonder deze
        dispatcher verloopt de laatste opdracht halverwege het kwartier en gaat
        de batterij enkele minuten op hold voordat de volgende run komt. De
        opdracht forceert de command-gate: een kwartierwissel mag niet door de
        dertigseconden-throttle van een net daarvoor toegepaste MPC-opdracht
        worden tegengehouden.
        """
        if self.config.optimizer.dry_run or self.plan is None:
            return
        quarter = floor_to(now, 15)
        if self._last_dispatch_quarter == quarter:
            return
        slot = self._slot_at(self.plan, now)
        if slot is None:
            return
        self._last_dispatch_quarter = quarter
        await self._apply_slot(self.plan, slot, force=True)

    async def _apply_plan(self, plan: Plan) -> None:
        now = datetime.now(UTC)
        slot = self._slot_at(plan, now) or plan.first_slot
        if slot is None:
            return
        # Een opdracht die over enkele seconden verloopt, alleen nog maar de
        # gate bezet houden, is zinloos; de kwartierdispatcher neemt het over.
        if slot.end - now < timedelta(seconds=max(1.0, self.gate.min_interval_s)):
            return
        # Een nieuw plan moet een eventueel achtergebleven safety-setpoint
        # (bijv. batterij-ondersteuning na DLB) direct overschrijven.
        await self._apply_slot(plan, slot, force=True)

    def _ev_energy_needed_kwh(self, ev: Any) -> float:
        if ev is None or ev.soc_pct is None:
            return 0.0
        capacity = max(0.1, float(ev.battery_capacity_kwh))
        target = min(100.0, max(0.0, float(ev.target_soc_pct)))
        return max(0.0, (target - float(ev.soc_pct)) / 100.0 * capacity)

    def _ev_priority_override(self, now: datetime, ev: Any) -> str | None:
        if ev is None or not ev.connected:
            return None
        if ev.soc_pct is not None and float(ev.soc_pct) <= float(ev.minimum_soc_pct) + 0.5:
            return "EV zit op of onder minimum-SoC"
        departure = ensure_utc(ev.departure) if ev.departure is not None else None
        if departure is None or departure <= now:
            return None
        needed = self._ev_energy_needed_kwh(ev)
        if needed <= 0.0:
            return None
        efficiency = min(1.0, max(0.05, float(self.config.ev.charge_efficiency)))
        phases = max(1, int(ev.phases or self.config.ev.phases))
        max_power_w = float(self.config.ev.max_current_a) * float(self.config.ev.voltage_v) * phases
        hours = (departure - now).total_seconds() / 3600.0
        if needed / efficiency > max_power_w * hours * 0.9:
            return "EV-doel dreigt niet gehaald te worden voor vertrek"
        return None

    def _effective_energy_priority(self, now: datetime, ev: Any) -> tuple[str, str]:
        override = self._ev_priority_override(now, ev)
        if override is not None:
            return "ev_first", override
        return self.config.ev.pv_priority, "Gekozen energieprioriteit"

    def _fuse_guard_values(self, slot: PlanSlot) -> tuple[float, float]:
        """Bepaal EV-stroom en batterijlaadvermogen binnen de zekering.

        De prioriteit bepaalt wie Voorrang krijgt: bij ``ev_first`` blijft de
        EV op het plan en wordt de batterij begrensd; bij ``battery_first``
        wordt de EV teruggeschroefd en blijft de batterij leidend.
        """
        ev_current = float(slot.ev_current_a)
        battery_charge = max(0.0, float(slot.battery_charge_w))
        if not (self.config.ev.mode == "smart" and self.house.ev and self.house.ev.connected):
            return ev_current, battery_charge
        phases = max(1, int(self.config.grid.phases))
        voltage = max(1.0, float(self.config.grid.voltage_v))
        limit_w = planning_limit_a(self.config) * phases * voltage
        base_w = (
            max(0.0, float(slot.baseload_w))
            + max(0.0, float(slot.hp_power_w))
            - max(0.0, float(slot.pv_w))
        )
        ev_phases = max(1, int(self.config.ev.phases))
        ev_w = ev_current * voltage * ev_phases
        priority, _ = self._effective_energy_priority(datetime.now(UTC), self.house.ev)
        if priority == "ev_first":
            battery_charge = min(battery_charge, max(0.0, limit_w - base_w - ev_w))
            return ev_current, battery_charge
        available_w = max(0.0, limit_w - base_w - battery_charge)
        max_current = available_w / (voltage * ev_phases)
        if max_current + 1e-9 < float(self.config.ev.min_current_a):
            max_current = 0.0
        return min(ev_current, max_current), battery_charge

    def _battery_phase_count(self) -> int:
        battery = self.house.battery
        asset = self.config.asset(self.config.battery.asset_id)
        phase = battery.phase if battery is not None else None
        if phase is None and asset is not None:
            phase = asset.phase
        return 1 if phase in (1, 2, 3) else max(1, int(self.config.grid.phases))

    def _battery_charge_headroom_w(self) -> float | None:
        """Maximaal extra laadvermogen op basis van werkelijke fasecurrenten."""
        battery = self.house.battery
        meter = self.house.meter
        if battery is None or not battery.online or meter is None:
            return None
        currents = [meter.current_l1_a, meter.current_l2_a, meter.current_l3_a]
        if any(value is None for value in currents):
            return None
        voltage = max(1.0, float(self.config.grid.voltage_v))
        limit = max(0.0, planning_limit_a(self.config) - 0.2)
        phases = self._battery_phase_count()
        if phases == 1:
            index = 0
            asset = self.config.asset(self.config.battery.asset_id)
            phase = (battery.phase if battery.phase is not None else (asset.phase if asset else None))
            if phase in (1, 2, 3):
                index = int(phase) - 1
            contribution = float(battery.power_w) / voltage
            maximum = (limit - (float(currents[index]) - contribution)) * voltage
        else:
            contribution = float(battery.power_w) / (phases * voltage)
            maximum = min(
                (limit - (float(currents[index]) - contribution)) * phases * voltage
                for index in range(3)
            )
        cap = max(0.0, float(self.config.battery.max_charge_w))
        return max(0.0, min(cap, maximum))

    def _adjust_battery_for_headroom(self, slot: PlanSlot, battery_value: float) -> float:
        if battery_value <= 0.0:
            return battery_value
        headroom = self._battery_charge_headroom_w()
        if headroom is None:
            return battery_value
        expected_ev = max(0.0, float(slot.ev_power_w))
        actual_ev = (
            max(0.0, float(self.house.ev.power_w))
            if self.house.ev is not None
            else 0.0
        )
        unused_ev = max(0.0, expected_ev - actual_ev)
        target = min(headroom, max(0.0, battery_value + unused_ev))
        return round(target, 1)

    async def _apply_slot(self, plan: Plan, slot: PlanSlot, *, force: bool = False) -> None:
        if self.safety_status.emergency_active:
            return
        now = datetime.now(UTC)
        commands: list[ControlCommand] = []
        if (
            self.config.battery.enabled
            and self.house.battery
            and self.house.battery.online
        ):
            grid_charge_allowed = self._grid_charge_allowed()
            ev_active = self._ev_session_active()
            battery_mode: Literal["setpoint", "self_consumption", "hold"]
            battery_payload: dict[str, Any] = {"allow_grid_charge": grid_charge_allowed}
            plan_mode = slot.battery_mode
            ev = self.house.ev
            manual_assist = (
                ev_active
                and self._ev_assist_active
                and self.config.ev.mode == "fast"
                and ev is not None
                and float(ev.power_w) > 100.0
            )
            if manual_assist and ev is not None:
                assist = min(
                    float(ev.power_w),
                    max(0.0, float(self.config.battery.max_discharge_w)),
                )
                assist = min(assist, max(0.0, float(self.house.battery.max_discharge_w)))
                battery_value = -round(assist, 1) if assist >= 100.0 else 0.0
                battery_mode = "setpoint"
                battery_reason = "EV handmatige boost: accu ondersteunt"
                battery_payload = {
                    "allow_grid_charge": bool(self.config.battery.allow_grid_charge)
                }
            elif plan_mode == "self_consumption":
                # Zelfconsumptie: de omvormer regelt het eigen verbruik zelf
                # (lokale CT-loop). De HEMS doet niets, behalve de geplande
                # netlaad-blokken (die komen als `setpoint` binnen).
                battery_value = 0.0
                battery_mode = "self_consumption"
                battery_reason = f"Plan: {slot.battery_reason or 'lokaal eigen verbruik'}"
            elif plan_mode == "hold":
                battery_value = 0.0
                battery_mode = "hold"
                battery_reason = f"Plan: {slot.battery_reason or 'accu Hold'}"
            elif ev_active:
                # Tijdens een EV-sessie volgt de accu het plan, tenzij de
                # zelfvoorzienend-planner hierboven al local CT of hold koos.
                battery_value = round(
                    float(slot.battery_charge_w) - float(slot.battery_discharge_w), 1
                )
                if self.config.ev.mode == "pv" and battery_value > 0.0:
                    # PV-overschot is voor de EV, niet voor de accu.
                    battery_value = 0.0
                    battery_reason = "EV PV: PV-overschot naar auto"
                else:
                    battery_reason = "EV actief: batterij volgt plan"
                battery_mode = "hold" if abs(battery_value) < 1.0 else "setpoint"
                battery_payload = {
                    "allow_grid_charge": bool(self.config.battery.allow_grid_charge)
                }
            else:
                battery_value = round(
                    self._fuse_guard_values(slot)[1] - slot.battery_discharge_w, 1
                )
                if battery_value > 0.0:
                    battery_value = self._adjust_battery_for_headroom(slot, battery_value)
                # Behoud de bestaande expliciete local-CT-regel voor de
                # overige strategieën. In zelfvoorzienend komt de mode uit het
                # plan en is deze tak alleen voor een gepland laadsetpoint.
                explicit_self_consumption = (
                    slot.reason == "self_consumption"
                    or (
                        self.config.optimizer.strategy is StrategyName.SELF_CONSUMPTION
                        and slot.reason == "idle"
                    )
                )
                local_self_consumption = bool(
                    self.config.battery.local_self_consumption
                    and explicit_self_consumption
                    and slot.grid_export_w <= 1.0
                    and slot.curtail_w <= 1.0
                    and slot.battery_charge_w <= 1.0
                    and slot.battery_discharge_w <= 1.0
                    and slot.ev_power_w <= 1.0
                )
                battery_mode = "self_consumption" if local_self_consumption else "setpoint"
                battery_reason = (
                    f"MPC {plan.strategy.value} · lokaal eigen verbruik"
                    if local_self_consumption
                    else (
                        f"Plan: {slot.battery_reason}"
                        if slot.battery_reason
                        else f"MPC {plan.strategy.value}"
                    )
                )
                battery_payload = {"allow_grid_charge": grid_charge_allowed}
            battery_value, battery_mode, battery_reason = self._task_battery(
                battery_value, battery_mode, battery_reason
            )
            if battery_value > 0.0 and self._temp_blocks_charge():
                battery_value = 0.0
                battery_mode = "hold"
                battery_reason = "Accutemperatuur buiten veilig laadbereik"
            battery_payload["max_soc_pct"] = self._effective_max_soc_pct(now)
            commands.append(
                ControlCommand(
                    asset_id=self.config.battery.asset_id,
                    action=CommandAction.SET_POWER,
                    value=battery_value,
                    mode=battery_mode,
                    source=ControlSource.OPTIMIZER,
                    reason=battery_reason,
                    payload=battery_payload,
                    created_at=now,
                    valid_until=slot.end,
                )
            )
        hp_caps = self._asset_capabilities(self.config.heat_pump.asset_id)
        if (
            self.config.heat_pump.enabled
            and self.house.thermal
            and Capability.SET_ON_OFF in hp_caps
        ):
            hp_on = slot.hp_on if self.tasks.overrides.hp_on is None else self.tasks.overrides.hp_on
            commands.append(
                ControlCommand(
                    asset_id=self.config.heat_pump.asset_id,
                    action=CommandAction.SET_ON_OFF,
                    value=1.0 if hp_on else 0.0,
                    source=ControlSource.OPTIMIZER,
                    reason=self._task_reason(
                        f"MPC {plan.strategy.value}", "hp_on"
                    ),
                    created_at=now,
                    valid_until=slot.end,
                )
            )
        pv_asset = next((asset for asset in self.config.assets if asset.kind is AssetKind.PV_INVERTER), None)
        if pv_asset is not None:
            commands.append(
                ControlCommand(
                    asset_id=pv_asset.id,
                    action=CommandAction.CURTAIL,
                    value=round(slot.curtail_w, 1),
                    source=ControlSource.OPTIMIZER,
                    reason="MPC curtailment" if slot.curtail_w > 0 else "MPC curtailment opheffen",
                    created_at=now,
                )
            )
        for command in commands:
            if not self._command_supported(command):
                continue
            if not self.gate.allow(
                command.asset_id,
                command.action.value,
                float(command.value or 0.0),
                now,
                force=force,
            ):
                continue
            result = await self._apply_control(command)
            try:
                self.store.log_command(command, result)
            except Exception:
                logger.debug("Commando loggen mislukt", exc_info=True)
            if not result.ok:
                self.warnings.append(f"Commando {command.action.value} op {command.asset_id}: {result.message}")

    def _is_battery_group_command(self, command: ControlCommand) -> bool:
        """Alleen planner-/gebruikerscommando's voor de groep, niet de DLB."""
        if command.action is not CommandAction.SET_POWER:
            return False
        if command.source is ControlSource.SAFETY:
            return False
        if command.asset_id != self.config.battery.asset_id:
            return False
        asset = self.config.asset(command.asset_id)
        return (
            asset is not None
            and asset.kind is AssetKind.BATTERY
            and len(self.battery_group.asset_ids) > 1
        )

    def _control_plane_event(self, event: str, payload: dict[str, Any]) -> None:
        with contextlib.suppress(Exception):
            self.store.audit("control_plane", event, payload)

    async def _apply_control(self, command: ControlCommand) -> CommandResult:
        """Pas een commando toe via de control-plane."""
        return await self.control_plane.submit_intent(
            Intent.from_command(command), self._apply_control_direct
        )

    def control_plane_status(self) -> dict[str, Any]:
        return self.control_plane.status()

    async def _apply_control_direct(self, command: ControlCommand) -> CommandResult:
        """Pas een commando rechtstreeks toe; batterijgroepen worden verdeeld."""
        if not self._is_battery_group_command(command):
            return await self.adapters.apply(command)
        value = float(command.value or 0.0)
        if command.mode == "hold":
            results = await self.battery_group.hold(
                source=command.source,
                reason=command.reason or "batterijgroep Hold",
                valid_until=command.valid_until,
            )
        elif command.mode == "self_consumption" or abs(value) < 0.1:
            results = await self.battery_group.release(
                source=command.source,
                reason=command.reason or "batterijgroep 0 W",
                mode=command.mode,
            )
        else:
            results = await self.battery_group.apply_power(
                value,
                states=self.house.assets,
                valid_until=command.valid_until,
                source=command.source,
                reason=command.reason,
                mode=command.mode,
                payload=command.payload,
            )
        if not results:
            return CommandResult(
                asset_id=command.asset_id,
                command_id=command.command_id or "battery-group",
                ok=False,
                message="Geen online batterij met SET_POWER in de groep",
            )
        failed = [result.message for result in results if not result.ok]
        return CommandResult(
            asset_id=command.asset_id,
            command_id=command.command_id or "battery-group",
            ok=any(result.ok for result in results),
            applied=any(result.applied for result in results),
            message=(
                f"Groep: {sum(1 for result in results if result.ok)}/{len(results)} units ok"
                + (f"; {failed[0]}" if failed else "")
            ),
        )

    # -- lussen ---------------------------------------------------------------

    async def _ev_control_loop(self) -> None:
        while not self._stop.is_set():
            started = time.monotonic()
            try:
                await self._ev_control_step()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("EV-regellus fout")
                self._ev_status_reason = "regelfout"
            interval = max(2.0, float(self.config.ev.control_interval_s))
            elapsed = time.monotonic() - started
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stop.wait(), timeout=max(0.5, interval - elapsed))

    def _zero_export_applicable(self) -> bool:
        cfg = self.config.battery
        if not cfg.zero_export_enabled or not cfg.enabled:
            return False
        if cfg.grid_control != "hems":
            return False
        asset = self.config.asset(cfg.asset_id)
        adapter = (
            next((item for item in self.config.adapters if item.id == asset.adapter), None)
            if asset is not None
            else None
        )
        return not (
            adapter is not None
            and adapter.type == "deye"
            and cfg.local_self_consumption
        )

    def _sync_zero_export_task(self) -> None:
        if not self._running or self._stop.is_set():
            return
        if not self._zero_export_applicable():
            task = self._zero_export_task
            self._zero_export_task = None
            if task is not None and not task.done():
                task.cancel()
            return
        if self._zero_export_task is None or self._zero_export_task.done():
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                return
            self._zero_export_task = asyncio.create_task(
                self._zero_export_loop(), name="hems-zero-export"
            )
            self._zero_export_task.add_done_callback(self._task_done)

    async def set_battery_manual(self, mode: str) -> str:
        if mode not in {"auto", "charge", "discharge"}:
            raise ValueError("Onbekende handmatige batterijmodus")
        self.manual_battery_mode = mode
        task = self._manual_battery_task
        self._manual_battery_task = None
        if task is not None and not task.done() and task is not asyncio.current_task():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await asyncio.gather(task, return_exceptions=True)
        if mode == "auto":
            # Laat de volgende planstap/het volgende kwartier weer leidend zijn.
            asset = self.config.battery.asset_id
            if Capability.SET_POWER in self._asset_capabilities(asset):
                with contextlib.suppress(Exception):
                    await self._apply_control(
                        ControlCommand(
                            asset_id=asset,
                            action=CommandAction.SET_POWER,
                            value=0.0,
                            source=ControlSource.USER,
                            reason="Handmatige batterijmodus uit",
                        )
                    )
            return mode
        if not self.config.battery.enabled:
            raise ValueError("Batterij is niet ingeschakeld")
        if Capability.SET_POWER not in self._asset_capabilities(self.config.battery.asset_id):
            raise ValueError("Batterijbesturing is niet beschikbaar")
        self._manual_battery_task = asyncio.create_task(
            self._manual_battery_loop(), name="hems-manual-battery"
        )
        self._manual_battery_task.add_done_callback(self._task_done)
        return mode

    def _fuse_limited_manual_battery(self, battery_w: float) -> float:
        if not (self.config.ev.enabled and self.house.ev and self.house.ev.connected):
            return battery_w
        phases = max(1, int(self.config.grid.phases))
        voltage = max(1.0, float(self.config.grid.voltage_v))
        limit_w = effective_grid_limit_a(self.config) * phases * voltage
        hp_w = self.house.thermal.power_w if self.house.thermal else 0.0
        ev_w = self.house.ev.power_w
        other_w = self.house.baseload_w + max(0.0, ev_w) + max(0.0, hp_w) - self.house.pv_power_w
        return max(0.0, min(battery_w, limit_w - other_w))

    async def _limit_ev_for_battery(self, battery_w: float) -> None:
        ev = self.house.ev
        if not self.config.ev.enabled or not ev or not ev.connected:
            return
        if Capability.SET_CURRENT not in self._asset_capabilities(self.config.ev.asset_id):
            return
        phases = max(1, int(self.config.grid.phases))
        voltage = max(1.0, float(self.config.grid.voltage_v))
        limit_w = planning_limit_a(self.config) * phases * voltage
        hp_w = self.house.thermal.power_w if self.house.thermal else 0.0
        other_w = self.house.baseload_w + max(0.0, battery_w) + max(0.0, hp_w) - self.house.pv_power_w
        available_w = max(0.0, limit_w - max(0.0, other_w))
        ev_phases = max(1, int(self.config.ev.phases))
        max_current = available_w / (voltage * ev_phases)
        if max_current + 1e-9 < float(self.config.ev.min_current_a):
            max_current = 0.0
        if ev.current_a <= max_current + 0.1:
            return
        now = datetime.now(UTC)
        await self.adapters.apply(
            ControlCommand(
                asset_id=self.config.ev.asset_id,
                action=CommandAction.SET_CURRENT,
                value=round(max_current, 1),
                source=ControlSource.USER,
                reason="Zekeringbewaking vóór handmatig batterijladen",
                created_at=now,
                valid_until=now + timedelta(seconds=20),
            )
        )

    async def _manual_battery_loop(self) -> None:
        while not self._stop.is_set() and self.manual_battery_mode != "auto":
            try:
                await self._manual_battery_step()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Handmatige batterijmodus fout")
                self.warnings.append("Handmatige batterijmodus fout; zie logboek.")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stop.wait(), timeout=5.0)

    async def _manual_battery_step(self) -> None:
        mode = self.manual_battery_mode
        if mode == "auto" or self.settings.safe_mode or self.config.optimizer.dry_run:
            return
        battery = self.house.battery
        if battery is None or not battery.online:
            return
        if self.safety_status.dlb_active:
            return
        cfg = self.config.battery
        soc = float(battery.soc_pct)
        if mode == "charge" and self._temp_blocks_charge():
            await self.set_battery_manual("auto")
            self.warnings.append("Handmatig laden gestopt: accutemperatuur buiten veilig laadbereik.")
            return
        if mode == "charge" and soc >= float(cfg.max_soc_pct) - 0.5:
            await self.set_battery_manual("auto")
            self.warnings.append("Handmatig laden gestopt: max. SOC bereikt.")
            return
        if mode == "discharge" and soc <= max(float(cfg.reserve_soc_pct), float(cfg.min_soc_pct)) + 0.5:
            await self.set_battery_manual("auto")
            self.warnings.append("Handmatig ontladen gestopt: reserve-SOC bereikt.")
            return
        target = float(cfg.max_charge_w) if mode == "charge" else -float(cfg.max_discharge_w)
        if mode == "charge":
            if self.config.ev.pv_priority == "ev_first":
                target = self._fuse_limited_manual_battery(target)
            else:
                await self._limit_ev_for_battery(target)
        now = datetime.now(UTC)
        command = ControlCommand(
            asset_id=cfg.asset_id,
            action=CommandAction.SET_POWER,
            value=round(target, 1),
            source=ControlSource.USER,
            reason="Handmatig laden" if mode == "charge" else "Handmatig ontladen",
            payload={"allow_grid_charge": mode == "charge"},
            created_at=now,
            valid_until=now + timedelta(seconds=15),
        )
        await self._apply_control(command)

    async def _zero_export_loop(self) -> None:
        while not self._stop.is_set():
            if not self._zero_export_applicable():
                break
            started = time.monotonic()
            try:
                await self._zero_export_step()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Zero-exportregellus fout")
            interval = max(1.0, float(self.config.battery.zero_export_interval_s))
            elapsed = time.monotonic() - started
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stop.wait(), timeout=max(0.5, interval - elapsed))

    @staticmethod
    def _meter_phase_power(meter: Any) -> dict[int, float]:
        """Fasevermogen uit de P1-meting; fallback via stroom maal spanning."""
        extra = getattr(meter, "extra", None) or {}
        values: dict[int, float] = {}
        for phase in (1, 2, 3):
            raw = extra.get(f"power_l{phase}_w")
            if raw is not None:
                with contextlib.suppress(TypeError, ValueError):
                    values[phase] = float(raw)
        if values:
            return values
        total = float(getattr(meter, "net_power_w", 0.0) or 0.0)
        sign = 1.0 if total >= 0 else -1.0
        currents = meter.per_phase_current() if hasattr(meter, "per_phase_current") else []
        for index, current in enumerate(currents, start=1):
            voltage = float(getattr(meter, f"voltage_l{index}_v", 230.0) or 230.0)
            values[index] = sign * abs(float(current)) * voltage
        return values

    async def _zero_export_phase_step(
        self,
        cfg: Any,
        slot: Any,
        plan_power_w: float,
    ) -> bool:
        """Per-fase zero-export voor meerdere units op verschillende fasen."""
        units = self.battery_group.units(self.house.assets)
        phased = [unit for unit in units if unit.phase in (1, 2, 3)]
        if not phased:
            return False
        phase_power = self._meter_phase_power(self.house.meter)
        if not phase_power:
            return False
        total_weight = sum(
            max(unit.max_charge_w, unit.max_discharge_w) for unit in phased
        ) or 1.0
        targets: dict[str, float] = {}
        for phase in (1, 2, 3):
            phase_units = [unit for unit in phased if unit.phase == phase]
            if not phase_units:
                continue
            weight = (
                sum(max(unit.max_charge_w, unit.max_discharge_w) for unit in phase_units)
                / total_weight
            )
            plan_phase = float(plan_power_w) * weight
            net = float(phase_power.get(phase, 0.0))
            target = plan_phase - net * float(cfg.zero_export_gain)
            max_charge = sum(unit.max_charge_w for unit in phase_units if unit.online)
            max_discharge = sum(unit.max_discharge_w for unit in phase_units if unit.online)
            target = max(-max_discharge, min(max_charge, target))
            soc_weight = sum(unit.capacity_kwh for unit in phase_units) or 1.0
            soc = sum(unit.soc_pct * unit.capacity_kwh for unit in phase_units) / soc_weight
            if target > 0 and soc >= float(cfg.max_soc_pct) - 0.5:
                target = 0.0
            if target < 0 and soc <= max(float(cfg.min_soc_pct), float(cfg.reserve_soc_pct)) + 0.5:
                target = 0.0
            if abs(target) < float(cfg.zero_export_deadband_w):
                target = 0.0
            if abs(target - self._zero_export_phase_last.get(phase, 0.0)) < 25.0:
                continue
            split = split_power(self.config, phase_units, target)
            if split:
                targets.update(split)
                self._zero_export_phase_last[phase] = target
        if not targets:
            return True
        now = datetime.now(UTC)
        results = await self.battery_group.apply_targets(
            targets,
            valid_until=now + timedelta(seconds=max(10.0, 3.0 * float(cfg.zero_export_interval_s))),
            source=ControlSource.OPTIMIZER,
            reason="Zero-export per fase",
        )
        if any(result.ok for result in results):
            return True
        self.warnings.append("Zero-export per fase mislukt")
        return True

    async def _zero_export_step(self) -> None:
        cfg = self.config.battery
        if not cfg.zero_export_enabled or self.config.optimizer.dry_run:
            return
        if self.manual_battery_mode != "auto":
            return
        if not cfg.enabled or Capability.SET_POWER not in self._asset_capabilities(cfg.asset_id):
            return
        battery = self.house.battery
        if battery is None or not battery.online or self.house.meter is None:
            return
        if self.safety_status.dlb_active:
            return
        asset = self.config.asset(cfg.asset_id)
        adapter = next((item for item in self.config.adapters if item.id == asset.adapter), None) if asset else None
        if adapter is not None and adapter.type == "deye" and cfg.local_self_consumption:
            return
        slot = self._slot_at(self.plan, datetime.now(UTC)) if self.plan is not None else None
        if slot is None:
            return
        plan_power = float(slot.battery_charge_w) - float(slot.battery_discharge_w)
        if (
            cfg.zero_export_per_phase
            and len(self.battery_group.asset_ids) > 1
            and self.house.meter is not None
            and int(self.house.meter.phases) > 1
            and float(slot.grid_export_w) <= 50.0
            and float(slot.battery_charge_w) <= 50.0
        ):
            handled = await self._zero_export_phase_step(cfg, slot, plan_power)
            if handled:
                return
        decision = self.battery_zero_export.decide(
            enabled=True,
            net_power_w=float(self.house.meter.net_power_w),
            plan_power_w=float(slot.battery_charge_w) - float(slot.battery_discharge_w),
            soc_pct=float(battery.soc_pct),
            reserve_pct=float(cfg.reserve_soc_pct),
            min_soc_pct=float(cfg.min_soc_pct),
            max_soc_pct=float(cfg.max_soc_pct),
            max_charge_w=float(cfg.max_charge_w),
            max_discharge_w=float(cfg.max_discharge_w),
            deadband_w=float(cfg.zero_export_deadband_w),
            gain=float(cfg.zero_export_gain),
            export_planned=float(slot.grid_export_w) > 50.0,
            charge_planned=float(slot.battery_charge_w) > 50.0,
        )
        if decision is None:
            return
        if abs(decision.power_w - self._zero_export_last) < 25.0:
            return
        now = datetime.now(UTC)
        command = ControlCommand(
            asset_id=cfg.asset_id,
            action=CommandAction.SET_POWER,
            value=round(decision.power_w, 1),
            source=ControlSource.OPTIMIZER,
            reason=f"Zero-export: {decision.reason}",
            created_at=now,
            valid_until=now + timedelta(seconds=max(10.0, 3.0 * cfg.zero_export_interval_s)),
        )
        result = await self._apply_control(command)
        with contextlib.suppress(Exception):
            self.store.log_command(command, result)
        if result.ok:
            self._zero_export_last = decision.power_w
        else:
            self.warnings.append(f"Zero-exportcommando mislukt: {result.message}")

    async def _soc_loop(self) -> None:
        while not self._stop.is_set():
            try:
                await self.vehicle_soc.refresh(self.config, self._ev_profile())
                plugs = await self.vehicle_soc.refresh_plugs(self.config)
                plugged = next((vehicle_id for vehicle_id, on in plugs.items() if on), None)
                if plugged and plugged != self._ev_profile().id:
                    self._active_vehicle_override = plugged
                    await self.vehicle_soc.refresh(
                        self.config, self.config.ev.profile(plugged), force=True
                    )
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Auto-SoC verversen mislukt")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stop.wait(), timeout=30.0)

    def _ev_session_active(self) -> bool:
        ev = self.house.ev
        return bool(
            ev is not None
            and ev.connected
            and (ev.charging or abs(float(ev.power_w)) > 100.0)
        )

    async def _ev_control_step(self) -> None:
        if self.safety_status.emergency_active:
            self._ev_status_reason = "noodafschakeling"
            return
        if not self.config.ev.enabled or self.config.optimizer.dry_run:
            self._ev_status_reason = "dry-run" if self.config.optimizer.dry_run else ""
            return
        if self.config.ev.mode != "fast":
            self._ev_assist_active = False
        active = self._ev_session_active()
        if active != self._ev_battery_guard_active:
            self._ev_battery_guard_active = active
            # Bij start van een sessie de batterij direct op het plan zetten
            # (en bij stop direct terug naar plan/CT-loop).
            if self.plan is not None:
                slot = self._slot_at(self.plan, datetime.now(UTC))
                if slot is not None:
                    await self._apply_slot(self.plan, slot, force=True)
        now = datetime.now(UTC)
        plan_slot = self._slot_at(self.plan, now) if self.plan is not None else None
        overrides = self.tasks.overrides
        await self._ev_controller.tick(
            config=self.config,
            house=self.house,
            plan_slot=plan_slot,
            safety=self.safety_status,
            task_pause=bool(overrides.ev_pause),
            task_max_current=overrides.ev_max_current_a,
            now=now,
        )
        self._ev_status_reason = self._ev_controller.status_reason

    async def write_ev_current(self, current_a: float, reason: str) -> CommandResult:
        """Schrijf de EV-stroom; dit is het enige EV-stroompad in de runtime."""
        now = datetime.now(UTC)
        command = ControlCommand(
            asset_id=self.config.ev.asset_id,
            action=CommandAction.SET_CURRENT,
            value=round(max(0.0, float(current_a)), 1),
            source=ControlSource.OPTIMIZER,
            reason=reason,
            created_at=now,
            valid_until=now + timedelta(seconds=max(15.0, 3.0 * self.config.ev.control_interval_s)),
        )
        result = await self.adapters.apply(command)
        with contextlib.suppress(Exception):
            self.store.log_command(command, result)
        if not result.ok:
            self.warnings.append(f"EV-commando mislukt: {result.message}")
        return result

    async def write_ev_phases(self, phases: int, reason: str) -> CommandResult:
        """Voer een 1/3-fasewissel uit via de control-plane."""
        if Capability.SET_PHASE_MODE not in self._asset_capabilities(self.config.ev.asset_id):
            return CommandResult(
                asset_id=self.config.ev.asset_id,
                command_id="ev-phase",
                ok=False,
                applied=False,
                message="Laadpaal ondersteunt geen fasekeuze",
            )
        command = ControlCommand(
            asset_id=self.config.ev.asset_id,
            action=CommandAction.SET_PHASE_MODE,
            value=float(3 if int(phases) >= 3 else 1),
            source=ControlSource.OPTIMIZER,
            reason=reason,
            created_at=datetime.now(UTC),
        )
        result = await self._apply_control(command)
        with contextlib.suppress(Exception):
            self.store.log_command(command, result)
        if not result.ok:
            self.warnings.append(f"Fasewissel EV mislukt: {result.message}")
        return result

    async def _guard_battery_headroom(self, now: datetime) -> bool:
        """Verlaag batterijlaadstroom eerst als de fasegrens wordt overschreden."""
        if self.config.optimizer.dry_run or self.settings.safe_mode:
            return False
        if self.manual_battery_mode != "auto":
            return False
        battery = self.house.battery
        meter = self.house.meter
        if battery is None or not battery.online or meter is None:
            return False
        if float(battery.power_w) <= 100.0:
            return False
        currents = [meter.current_l1_a, meter.current_l2_a, meter.current_l3_a]
        if any(value is None for value in currents):
            return False
        limit = max(0.0, effective_grid_limit_a(self.config) - 0.1)
        max_current = max(float(value) for value in currents)
        if max_current <= limit + 0.05:
            return False
        phases = self._battery_phase_count()
        voltage = max(1.0, float(self.config.grid.voltage_v))
        reduction_w = (max_current - limit) * phases * voltage * 1.2
        target = max(0.0, float(battery.power_w) - reduction_w)
        if float(battery.power_w) - target < 100.0:
            return False
        command = ControlCommand(
            asset_id=self.config.battery.asset_id,
            action=CommandAction.SET_POWER,
            value=round(target, 1),
            mode="hold" if target <= 0.0 else "setpoint",
            source=ControlSource.OPTIMIZER,
            reason="Fase-hoofdruimte: batterij terug voor EV",
            created_at=now,
            valid_until=now + timedelta(seconds=30),
        )
        result = await self._apply_control(command)
        with contextlib.suppress(Exception):
            self.store.log_command(command, result)
        if not result.ok:
            self.warnings.append(f"Batterij-hoofdruimteregeling mislukt: {result.message}")
        # Alleen een daadwerkelijk aanvaarde batterijopdracht mag de
        # EV-verlagingen van de veiligheidslaag in deze tik onderdrukken.
        return bool(result.ok)

    # -- taken ---------------------------------------------------------------

    def _grid_charge_allowed(self) -> bool:
        allowed = bool(
            self.config.battery.allow_grid_charge
            and self.config.battery.grid_charge_tax_ack
        )
        if self.tasks.planner.battery_grid_charge is False:
            return False
        return allowed

    def _task_reason(self, reason: str, *keys: str) -> str:
        names: list[str] = []
        for key in keys:
            for name in self.tasks.overrides.sources.get(key, []):
                if name not in names:
                    names.append(name)
        return f"{reason} · taak: {', '.join(names)}" if names else reason

    def _task_battery(
        self,
        value: float,
        mode: Literal["setpoint", "self_consumption", "hold"],
        reason: str,
    ) -> tuple[float, Literal["setpoint", "self_consumption", "hold"], str]:
        overrides = self.tasks.overrides
        if not overrides.active:
            return value, mode, reason
        if overrides.battery_block_discharge and (value < 0.0 or mode == "self_consumption"):
            value = 0.0
            mode = "hold"
        if overrides.battery_mode == "hold":
            value = 0.0
            mode = "hold"
        elif overrides.battery_mode == "setpoint":
            value = float(overrides.battery_power_w or 0.0)
            mode = "hold" if abs(value) < 1.0 else "setpoint"
        return value, mode, self._task_reason(reason, "battery_mode", "battery_block_discharge")

    async def _tasks_loop(self) -> None:
        while not self._stop.is_set():
            try:
                tick = self.tasks.tick()
                await self._apply_tasks_tick(tick)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Takenlus mislukt")
                self.warnings.append("Takenlus mislukt; zie log")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stop.wait(), timeout=self.tasks.interval_s)

    async def _apply_tasks_tick(self, tick: TasksTick) -> None:
        if self.config.optimizer.dry_run:
            return
        for event in tick.step.events:
            try:
                await self._apply_task_event(event)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.exception("Taakactie mislukt")
                self.warnings.append(f"Taak {event.task_name!r}: {exc}")
                self.tasks.record_failure(event.task_id, str(exc))
        if tick.overrides_changed:
            with contextlib.suppress(Exception):
                self.store.audit("tasks", "overrides", self.tasks.status()["overrides"])
            if self.plan is not None:
                now = datetime.now(UTC)
                slot = self._slot_at(self.plan, now)
                if slot is not None and slot.end - now > timedelta(seconds=2):
                    await self._apply_slot(self.plan, slot, force=True)
        if self.config.optimizer.strategy is StrategyName.OFF:
            await self._apply_task_overrides_without_plan()
        if tick.planner_changed:
            with contextlib.suppress(Exception):
                self.store.audit("tasks", "planner", self.tasks.status()["planner"])
        # Oók tijdens een veiligheidsnoodfase mogen Taken stekkers en de
        # warmtepomp schakelen: de veiligheidslaag stuurt sinds 1.171.0 alleen
        # nog EV en batterij aan.
        await self._apply_plug_holds(self.tasks.overrides)

    async def _apply_plug_holds(self, overrides: Any) -> None:
        """Pas aangehouden stekkerstanden toe en herstel ze wanneer ze vervallen.

        Een taak kan een slimme stekker "vasthouden" (bijvoorbeeld uit tijdens
        het laden). Verandert de gewenste stand of vervalt de taak, dan wordt de
        stekker automatisch teruggezet. Een uit-taak herstelt naar "aan"; een
        aan-taak herstelt naar de stand van vóór de taak (of "uit" als die
        onbekend was).

        De stand wordt pas als afgerond beschouwd als de adapter de gewenste
        schakelaarstand meldt. Een niet-bevestigde opdracht wordt met een korte
        backoff herhaald; de administratie overleeft een herstart via
        ``plug_holds.json``.
        """
        target = {str(asset_id): bool(on) for asset_id, on in dict(getattr(overrides, "plug_holds", {}) or {}).items()}
        hp_asset_id = self.config.heat_pump.asset_id
        if (
            self.config.heat_pump.enabled
            and getattr(overrides, "hp_on", None) is not None
            and self.config.asset(hp_asset_id) is not None
            and Capability.SET_ON_OFF in self._asset_capabilities(hp_asset_id)
        ):
            target[str(hp_asset_id)] = bool(overrides.hp_on)
        now = datetime.now(UTC)
        now_monotonic = time.monotonic()
        states = self._plug_hold_states
        dirty = False

        # Een verdwenen asset kan niet meer worden hersteld; ruim de state op.
        for asset_id in list(states):
            if self.config.asset(asset_id) is None:
                self._warn_plug_hold(asset_id, "apparaat bestaat niet meer; vasthouden vervalt")
                states.pop(asset_id, None)
                dirty = True

        for asset_id, held in target.items():
            if self.config.asset(asset_id) is None:
                continue
            state = states.get(asset_id)
            if state is not None:
                if state.desired != held:
                    state.desired = held
                    state.last_sent_value = None
                    state.last_sent_at = 0.0
                    state.attempts = 0
                    state.warned = False
                    dirty = True
                continue
            actual = self._plug_switch_state(asset_id)
            restore_to = True if held is False else (actual if actual is not None else False)
            states[asset_id] = _PlugHoldState(desired=held, restore_to=restore_to)
            dirty = True

        for asset_id, state in states.items():
            if asset_id in target:
                continue
            if state.desired != state.restore_to:
                state.desired = state.restore_to
                state.last_sent_value = None
                state.last_sent_at = 0.0
                state.attempts = 0
                state.warned = False
                dirty = True

        # Bewaar de hold-administratie vóórdat we een schakelopdracht versturen.
        # Valt de app tijdens een trage of hangende HA-call weg, dan weet de
        # volgende start nog steeds dat en waarheen hersteld moet worden.
        if dirty:
            self._save_plug_hold_states()
            dirty = False

        for asset_id, state in list(states.items()):
            actual = self._plug_switch_state(asset_id)
            observable = self._plug_switch_observable(asset_id)
            if observable and actual is not None and actual == state.desired:
                if asset_id not in target:
                    states.pop(asset_id, None)
                    dirty = True
                    continue
                # Bevestigd. Een latere afwijking (bijvoorbeeld handmatig
                # omschakelen) mag direct opnieuw worden gecorrigeerd.
                state.last_sent_value = None
                state.last_sent_at = 0.0
                state.attempts = 0
                state.warned = False
                continue
            if not observable and state.last_sent_value == state.desired:
                # Adapter levert geen schakelaarstand terug (bijvoorbeeld de
                # simulator). We kunnen niet verifiëren; stuur de opdracht één
                # keer en vertrouw erop dat de adapter hem uitvoert.
                if asset_id not in target:
                    states.pop(asset_id, None)
                    dirty = True
                continue

            if state.last_sent_value != state.desired:
                force_gate = False
                allowed = True
            else:
                force_gate = True
                allowed = (now_monotonic - state.last_sent_at) >= max(0.0, float(self._plug_hold_retry_s))
            if not allowed:
                continue

            reason = "Taak: apparaat vastgehouden" if asset_id in target else "Taak vervallen: apparaat hersteld"
            attempted = await self._command_plug(asset_id, state.desired, reason, now, force_gate=force_gate)
            state.attempts += 1
            if attempted:
                state.last_sent_value = state.desired
                state.last_sent_at = now_monotonic
            if state.attempts >= PLUG_HOLD_WARN_AFTER and not state.warned:
                self._warn_plug_hold(
                    asset_id,
                    f"stand {'aan' if state.desired else 'uit'} is nog niet bevestigd; HEMS blijft proberen",
                )
                state.warned = True

        if dirty:
            self._save_plug_hold_states()

    def _plug_hold_file(self):
        return self.settings.data_dir / "plug_holds.json"

    def _plug_switch_state(self, asset_id: str) -> bool | None:
        state = next((item for item in self.house.assets if item.asset_id == asset_id), None)
        if state is None:
            return None
        raw = state.extra.get("switch_on")
        if isinstance(raw, bool):
            return raw
        asset = self.config.asset(asset_id)
        if asset is not None and asset.kind is AssetKind.HEAT_PUMP:
            raw = state.extra.get("on")
            return raw if isinstance(raw, bool) else None
        return None

    def _plug_switch_observable(self, asset_id: str) -> bool:
        """Of de adapter een schakelaarstand terugmeldt die we kunnen verifiëren."""

        state = next((item for item in self.house.assets if item.asset_id == asset_id), None)
        if state is None:
            return False
        if "switch_on" in state.extra:
            return True
        asset = self.config.asset(asset_id)
        return asset is not None and asset.kind is AssetKind.HEAT_PUMP and "on" in state.extra

    def _warn_plug_hold(self, asset_id: str, text: str) -> None:
        message = f"Stekker {asset_id}: {text}"
        if message not in self.warnings:
            self.warnings.append(message)

    def _load_plug_hold_states(self) -> None:
        path = self._plug_hold_file()
        try:
            if not path.exists():
                return
            payload = json.loads(path.read_text(encoding="utf-8"))
            holds = payload.get("holds") if isinstance(payload, dict) else {}
            if not isinstance(holds, dict):
                return
            for asset_id, item in holds.items():
                if not isinstance(item, dict):
                    continue
                restore_to = bool(item.get("restore_to", True))
                desired = bool(item.get("desired", restore_to))
                self._plug_hold_states[str(asset_id)] = _PlugHoldState(
                    desired=desired,
                    restore_to=restore_to,
                )
        except Exception as exc:  # een kapotte statefile mag de start niet blokkeren
            logger.warning("Vastgehouden stekkerstanden lezen mislukt", exc_info=True)
            self.warnings.append(f"Vastgehouden stekkerstanden lezen mislukt: {exc}")

    def _save_plug_hold_states(self) -> None:
        path = self._plug_hold_file()
        try:
            if not self._plug_hold_states:
                path.unlink(missing_ok=True)
                return
            path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "version": 1,
                "holds": {
                    asset_id: {"desired": state.desired, "restore_to": state.restore_to}
                    for asset_id, state in self._plug_hold_states.items()
                },
            }
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            temporary.replace(path)
        except Exception as exc:
            logger.warning("Vastgehouden stekkerstanden opslaan mislukt", exc_info=True)
            self.warnings.append(f"Vastgehouden stekkerstanden opslaan mislukt: {exc}")

    async def _command_plug(
        self,
        asset_id: str,
        on: bool,
        reason: str,
        now: datetime,
        *,
        force_gate: bool = False,
    ) -> bool:
        command = ControlCommand(
            asset_id=asset_id,
            action=CommandAction.SET_ON_OFF,
            value=1.0 if on else 0.0,
            source=ControlSource.TASK,
            reason=reason,
            created_at=now,
            valid_until=now + timedelta(seconds=60),
        )
        if not self._command_supported(command):
            return False
        if not self.gate.allow(
            command.asset_id,
            command.action.value,
            float(command.value or 0.0),
            now,
            force=force_gate,
        ):
            return False
        try:
            result = await self._apply_control(command)
            self.store.log_command(command, result)
            if not result.ok:
                self.warnings.append(
                    f"Stekkercommando {command.action.value} op {asset_id}: {result.message}"
                )
        except Exception as exc:
            logger.warning("Stekkercommando mislukt", exc_info=True)
            self.warnings.append(f"Stekkercommando {command.action.value} op {asset_id}: {exc}")
        return True

    async def _apply_task_overrides_without_plan(self) -> None:
        """Pas aangehouden taakacties toe terwijl de planner uit staat.

        Alleen taken met ``run_without_planner`` leveren hier overrides op; die
        wens is expliciet. De veiligheidslus, de DLB en het noodpad houden
        voorrang en de commando's lopen via dezelfde gate en control-plane als
        de normale sturing.
        """
        if self.safety_status.emergency_active:
            return
        overrides = self.tasks.overrides
        if not overrides.active:
            return
        now = datetime.now(UTC)
        valid_until = now + timedelta(seconds=max(60.0, 3.0 * self.tasks.interval_s))
        commands: list[ControlCommand] = []
        battery = self.house.battery
        if (
            self.config.battery.enabled
            and battery is not None
            and battery.online
            and (overrides.battery_mode is not None or overrides.battery_block_discharge)
        ):
            value, mode, reason = self._task_battery(0.0, "hold", "Taak (planner uit)")
            commands.append(
                ControlCommand(
                    asset_id=self.config.battery.asset_id,
                    action=CommandAction.SET_POWER,
                    value=value,
                    mode=mode,
                    source=ControlSource.TASK,
                    reason=reason,
                    created_at=now,
                    valid_until=valid_until,
                )
            )
        hp_caps = self._asset_capabilities(self.config.heat_pump.asset_id)
        if (
            self.config.heat_pump.enabled
            and overrides.hp_on is not None
            and Capability.SET_ON_OFF in hp_caps
        ):
            commands.append(
                ControlCommand(
                    asset_id=self.config.heat_pump.asset_id,
                    action=CommandAction.SET_ON_OFF,
                    value=1.0 if overrides.hp_on else 0.0,
                    source=ControlSource.TASK,
                    reason="Taak (planner uit): warmtepompstand",
                    created_at=now,
                    valid_until=valid_until,
                )
            )
        for command in commands:
            if not self._command_supported(command):
                continue
            if not self.gate.allow(
                command.asset_id,
                command.action.value,
                float(command.value or 0.0),
                now,
            ):
                continue
            try:
                result = await self._apply_control(command)
                self.store.log_command(command, result)
            except Exception as exc:
                logger.warning("Taakcommando zonder plan mislukt", exc_info=True)
                self.warnings.append(f"Taakcommando zonder plan mislukt: {exc}")
                continue
            if not result.ok:
                self.warnings.append(
                    f"Taakcommando {command.action.value} op {command.asset_id}: {result.message}"
                )

    async def _apply_task_event(self, event: TaskEvent) -> None:
        card = event.card
        if card.type == "notify":
            payload = self.tasks.notify(
                event.task_id,
                event.task_name,
                str(card.args.get("message") or ""),
                str(card.args.get("level") or "info"),
            )
            self.store.audit("tasks", "notification", payload)
            return
        asset_id = str(card.args.get("asset") or "")
        asset = self.config.asset(asset_id)
        if asset is None:
            raise ValueError(f"onbekend apparaat {asset_id!r}")
        now = datetime.now(UTC)
        if card.type == "plug_set_on":
            command = ControlCommand(
                asset_id=asset_id,
                action=CommandAction.SET_ON_OFF,
                value=1.0 if card.args.get("on") == "on" else 0.0,
                source=ControlSource.TASK,
                reason=f"Taak: {event.task_name}",
                created_at=now,
                valid_until=now + timedelta(seconds=30),
            )
        elif card.type == "asset_set_power":
            value = max(0.0, float(card.args.get("w") or 0.0))
            if asset.limits.max_power_w is not None:
                value = min(value, max(0.0, float(asset.limits.max_power_w)))
            command = ControlCommand(
                asset_id=asset_id,
                action=CommandAction.SET_POWER,
                value=round(value, 1),
                source=ControlSource.TASK,
                reason=f"Taak: {event.task_name}",
                created_at=now,
                valid_until=now + timedelta(seconds=30),
            )
        else:
            return
        if not self._command_supported(command):
            raise ValueError(f"{asset_id} ondersteunt {command.action.value} niet")
        result = await self._apply_control(command)
        with contextlib.suppress(Exception):
            self.store.log_command(command, result)
        if result.ok:
            self.tasks.record_success(event.task_id)
        else:
            self.tasks.record_failure(event.task_id, result.message)
            self.warnings.append(f"Taak {event.task_name!r}: {result.message}")

    async def _safety_loop(self) -> None:
        interval = max(0.5, self.config.safety.interval_s)
        while not self._stop.is_set():
            started = time.monotonic()
            try:
                await self.refresh_house()
                now = datetime.now(UTC)
                guarded = False
                if not self.safety_status.emergency_active:
                    await self._dispatch_quarter(now)
                    guarded = await self._guard_battery_headroom(now)
                ev = self.house.ev
                status, commands = self.safety.evaluate(
                    self.house.meter, ev, self.plan, self.house.assets, now
                )
                if guarded:
                    commands = [
                        command
                        for command in commands
                        if not (
                            command.asset_id == self.config.ev.asset_id
                            and command.action is CommandAction.SET_CURRENT
                        )
                    ]
                for command in commands:
                    if not self._command_supported(command):
                        continue
                    urgent = _safety_command_urgent(command)
                    if not urgent and not self.gate.allow(
                        command.asset_id,
                        command.action.value,
                        float(command.value or 0.0),
                        now,
                    ):
                        continue
                    command.command_id = f"safe-{int(now.timestamp())}-{command.asset_id}"
                    result = await self._apply_control(command)
                    with contextlib.suppress(Exception):
                        self.store.log_command(command, result)
                previous_dlb = self.safety_status.dlb_active
                previous_emergency = self.safety_status.emergency_active
                self.safety_status = status
                if (
                    (previous_dlb and not status.dlb_active) or (previous_emergency and not status.emergency_active)
                ) and self.plan is not None and self.config.ev.mode == "smart":
                    # Alleen de planner mag na DLB opnieuw een plan toepassen.
                    # In fast/pv-modi bepaalt de laadpaal/gebruiker start/stop.
                    recovery_slot = self._slot_at(self.plan, datetime.now(UTC))
                    if recovery_slot is not None:
                        await self._apply_slot(self.plan, recovery_slot, force=True)
                        self._last_dispatch_quarter = floor_to(datetime.now(UTC), 15)
                self._last_safety_at = time.monotonic()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Veiligheidslus fout")
                self.warnings.append("Veiligheidslus fout; zie logboek.")
            elapsed = time.monotonic() - started
            await asyncio.sleep(max(0.1, interval - elapsed))

    async def _wait_for_devices(self, timeout_s: float = 30.0) -> None:
        """Wacht na een herstart tot de eerste nuttige meting binnen is."""
        if not self.config.assets:
            return
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self.house.meter is not None:
                battery_ok = not self.config.battery.enabled or (
                    self.house.battery is not None
                    and self.house.battery.online
                    and Capability.SET_POWER
                    in self._asset_capabilities(self.config.battery.asset_id)
                )
                if battery_ok:
                    return
            await asyncio.sleep(1.0)
            await self.refresh_house(force=True)
        self.warnings.append(
            "Apparaten waren bij de start nog niet online; de planning volgt zodra ze meten."
        )

    async def _mpc_loop(self) -> None:
        while not self._stop.is_set():
            started = time.monotonic()
            plan = None
            try:
                # Day-aheadprijzen komen gedurende de middag binnen. Ververs
                # daarom regelmatig, ook zonder nieuwe MPC-run of herstart.
                if time.monotonic() - self._last_price_refresh >= 300.0:
                    await self.refresh_prices()
                    self._last_price_refresh = time.monotonic()
                await self.refresh_house(force=True)
                plan = await self.run_optimizer()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("MPC-lus fout")
                self.warnings.append("MPC-lus fout; zie logboek.")
            elapsed = time.monotonic() - started
            wait = max(10.0, self.config.optimizer.interval_s - elapsed)
            if plan is None or not plan.feasible:
                wait = min(60.0, wait)
            if self.config.battery.enabled and (
                self._battery_plan_missing
                or Capability.SET_POWER
                not in self._asset_capabilities(self.config.battery.asset_id)
            ):
                wait = min(60.0, wait)
            if any(getattr(slot.source, "value", slot.source) == "fallback" for slot in self.prices.slots):
                wait = min(wait, 300.0)
            self._next_mpc_at = datetime.now(UTC) + timedelta(seconds=wait)
            self.optimizer_status.next_run = self._next_mpc_at
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stop.wait(), timeout=wait)

    async def _ledger_loop(self) -> None:
        while not self._stop.is_set():
            try:
                now = datetime.now(UTC)
                await self.refresh_house()
                if time.monotonic() - self._last_sample >= max(10, self.config.ledger.sample_interval_s):
                    self.ledger.record_snapshot(self.house.meter, self.house.assets)
                    self._last_sample = time.monotonic()
                for adapter in self.adapters.adapters.values():
                    for event in adapter.drain_events():
                        self._handle_event(event)
                self.ledger.finalize(now)
                self._refresh_active_sessions()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Grootboeklus fout")
                self.warnings.append("Grootboeklus fout; zie logboek.")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stop.wait(), timeout=10.0)

    def _refresh_active_sessions(self) -> None:
        """Werk de kostprijs van actieve sessies periodiek bij.

        Een sessie wordt pas bij loskoppelen afgerond, maar de gebruiker wil
        tijdens het laden al kosten en vergoeding zien.
        """
        if time.monotonic() - self._last_active_session_refresh < 60.0:
            return
        self._last_active_session_refresh = time.monotonic()
        for session in self.store.active_ev_sessions():
            if session.energy_kwh <= 0.0:
                continue
            with contextlib.suppress(Exception):
                self.ledger.ev_costs.finalize_session(session.session_id)

    def _handle_event(self, event: AdapterEvent) -> None:
        try:
            if event.kind in ("ev_session_started", "ev_meter", "ev_session_stopped"):
                profile = self._ev_profile()
                ev = self.house.ev
                if profile.name and not event.data.get("vehicle"):
                    event.data["vehicle"] = profile.name
                if (
                    event.kind == "ev_meter"
                    and event.data.get("soc_pct") is None
                    and ev is not None
                    and ev.soc_pct is not None
                ):
                    event.data["soc_pct"] = float(ev.soc_pct)
            self.ledger.handle_event(event)
        except Exception:
            logger.exception("EV-event verwerken mislukt: %s", event.kind)

    async def _discovery_loop(self) -> None:
        # Achtergronddetectie: nooit automatisch een veiligheidskritieke meter
        # koppelen; de UI toont het resultaat en de gebruiker bevestigt.
        while not self._stop.is_set():
            try:
                await self.discovery.scan(timeout_s=3.0)
                self.discovered_at = self.discovery.scanned_at
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Achtergronddiscovery mislukt")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stop.wait(), timeout=300.0)

    async def scan_discovery(self, subnet: str | None = None) -> list[dict[str, object]]:
        await self.discovery.scan(subnet=subnet, timeout_s=4.0)
        self.discovered_at = self.discovery.scanned_at
        return [device.model_dump(mode="json") for device in self.discovery.results]

    async def _watchdog_loop(self) -> None:
        while not self._stop.is_set():
            try:
                should_trigger, status = self.deadman.check()
                safety_age = (
                    time.monotonic() - self._last_safety_at if self._last_safety_at is not None else float("inf")
                )
                safety_limit = max(30.0, self.config.safety.interval_s * 10)
                if safety_age > safety_limit:
                    should_trigger = True
                    status = status.model_copy(
                        update={
                            "ok": False,
                            "triggered": True,
                            "reason": f"veiligheidslus {safety_age:.0f} s stil",
                        }
                    )
                self.watchdog_status = status
                if should_trigger:
                    self._safe_applied = True
                    self.plan = None
                    results = await self.adapters.safe_defaults()
                    self.control_plane.record_emergency(
                        self.watchdog_status.reason or "dead-man geactiveerd", results
                    )
                    self.warnings.append("Dead-man geactiveerd: veilige standen toegepast.")
                    logger.error("Dead-man: %s resultaten", [result.message for result in results])
                elif not status.triggered and self._safe_applied:
                    self._safe_applied = False
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Watchdog fout")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stop.wait(), timeout=5.0)

    # -- status en configuratie ----------------------------------------------

    def _battery_control_status(self) -> dict[str, Any] | None:
        for adapter in self.adapters.adapters.values():
            if adapter.type != "deye":
                continue
            control_status = getattr(adapter, "control_status", None)
            if callable(control_status):
                with contextlib.suppress(Exception):
                    return control_status()
        return None

    def _deye_self_consumption_reminder(self) -> str | None:
        """Eenmalige herinnering dat de Deye zelf op zelfconsumptie moet staan."""
        if self.config.battery.deye_self_consumption_ack:
            return None
        if not self.config.battery.enabled:
            return None
        asset = self.config.asset(self.config.battery.asset_id)
        if asset is None:
            return None
        adapter = next(
            (item for item in self.config.adapters if item.id == asset.adapter),
            None,
        )
        if adapter is None or adapter.type != "deye":
            return None
        return (
            "Stel de Deye-omvormer in het omvormermenu in op zelfconsumptie: dat "
            "is de veilige fallback wanneer de HEMS (Remote Mode) niet aanstuurt. "
            "Bevestig dit onder Instellingen → Accu."
        )

    def status(self) -> RuntimeStatus:
        self.warnings = self.warnings[-200:]
        warnings: list[str] = []
        for warning in (self.warnings + self._adapter_warnings)[-25:]:
            if warning not in warnings:
                warnings.append(warning)
        reminder = self._deye_self_consumption_reminder()
        if reminder is not None and reminder not in warnings:
            warnings.append(reminder)
        for temp_warning in self._battery_temperature_warnings():
            if temp_warning not in warnings:
                warnings.append(temp_warning)
        target_info = self._battery_target_info
        if target_info is not None:
            try:
                target_end = ensure_utc(datetime.fromisoformat(str(target_info.get("end"))))
                if target_end <= datetime.now(UTC):
                    target_info = None
            except (TypeError, ValueError):
                target_info = None
        now = datetime.now(UTC)
        return RuntimeStatus(
            started_at=self.started_at,
            now=now,
            setup_required=not self.config.setup_completed,
            mode=self.mode,
            demo=self.demo,
            safe_mode=self.settings.safe_mode,
            battery_manual=self.manual_battery_mode,
            strategy=self.config.optimizer.strategy,
            house=self.house,
            optimizer=self.optimizer_status,
            safety=self.safety_status,
            watchdog=self.watchdog_status,
            adapters=self.adapters.health_map(),
            battery_target=target_info,
            vehicle_soc=self.vehicle_soc.state.as_dict(),
            battery_control=self._battery_control_status(),
            active_vehicle=self._ev_profile().id,
            ev_assist=self._ev_assist_active,
            tasks=self.tasks.status(),
            data_health={"meter": meter_health(self.house.meter, now)},
            control_plane=self.control_plane_status(),
            warnings=warnings,
            version=VERSION,
        )

    def latest_plan(self) -> Plan | None:
        if self.config.optimizer.strategy is StrategyName.OFF:
            return None
        if self.plan is not None:
            return self.plan
        return self.store.latest_plan()

    def update_config(self, config: HemsConfig) -> bool:
        """Pas niet-adapterinstellingen live toe. Retourneert True als herstart nodig is."""
        old_adapters = [
            (adapter.id, adapter.type, adapter.enabled, repr(sorted(adapter.options.items())))
            for adapter in self.config.adapters
        ]
        old_assets = [(asset.id, asset.adapter, asset.kind) for asset in self.config.assets]
        new_adapters = [
            (adapter.id, adapter.type, adapter.enabled, repr(sorted(adapter.options.items())))
            for adapter in config.adapters
        ]
        new_assets = [(asset.id, asset.adapter, asset.kind) for asset in config.assets]
        restart = old_adapters != new_adapters or old_assets != new_assets
        self.config = config
        self.battery_group.config = config
        self.tz = ZoneInfo(config.site.timezone or DEFAULT_TZ.key)
        self.price_service = PriceService(config, self.tz)
        self.forecast = self._build_forecast()
        self._forecast_series = None
        self._ev_assist_active = False
        self._last_dispatch_quarter = None
        self.tasks.reload()
        self.safety = SafetyController(config)
        self.control_plane = ControlPlane(config, event_sink=self._control_plane_event)
        self.gate = CommandGate(config.safety.write_throttle_s)
        self.ledger.config = config
        self.ledger.ev_costs.config = config
        self.restart_required = restart
        self._sync_zero_export_task()
        return restart

    async def _sync_mqtt(self) -> None:
        ev_asset = next((asset for asset in self.config.assets if asset.kind is AssetKind.EV_CHARGER), None)
        self.mqtt.asset_id = self.config.ev.asset_id or (ev_asset.id if ev_asset else "ev_charger")
        self.mqtt.asset_name = ev_asset.name if ev_asset else "EV-laadpaal"
        await self.mqtt.apply_config(self.config.mqtt)

    def _mqtt_payload(self) -> dict[str, Any]:
        now = datetime.now(UTC)
        ev = self.house.ev
        today_start, _ = local_day_bounds(now.astimezone(self.tz).date(), self.tz)
        today_rows = self.store.energy_intervals(today_start, now)
        today_kwh = sum(float(row.get("ev_kwh") or 0.0) for row in today_rows)
        sessions = self.store.recent_ev_sessions(1)
        session = sessions[0] if sessions else None
        if ev is None:
            status = "geen laadpaal"
        elif ev.status_reason:
            status = ev.status_reason
        elif ev.charging:
            status = "laden"
        elif ev.connected:
            status = "verbonden"
        else:
            status = "vrij"
        return {
            "power_w": max(0.0, float(ev.power_w)) if ev is not None else 0.0,
            "charging": bool(ev.charging) if ev is not None else False,
            "connected": bool(ev.connected) if ev is not None else False,
            "soc_pct": ev.soc_pct if ev is not None else None,
            "status": status,
            "energy_total_kwh": self.store.ev_energy_total_kwh(),
            "energy_today_kwh": today_kwh,
            "session_energy_kwh": session.energy_kwh if session is not None else 0.0,
            "session_cost_eur": session.cost.total_eur if session is not None else 0.0,
        }

    async def apply_config(self, config: HemsConfig) -> bool:
        """Pas configuratie live toe en herlaad adapters zonder app-herstart."""
        previous_strategy = self.config.optimizer.strategy
        needs_reload = self.update_config(config)
        await self._sync_mqtt()
        if needs_reload:
            try:
                await self._safe_defaults_for_restart()
            except Exception as exc:
                self.warnings.append(f"Veilige stand voor adapterherlaad mislukt: {exc}")
            async with self._read_lock:
                errors = await self.adapters.reload(config)
            self._ev_controller.reset()
            self.warnings.extend(errors)
            self.restart_required = False
            self.deadman.touch()
            self._last_house_read = 0.0
            try:
                await self.refresh_house(force=True)
            except Exception as exc:
                self.warnings.append(f"Huistoestand na adapterherlaad mislukt: {exc}")
        # De strategie kan via PUT /api/strategy én via PUT /api/config zijn
        # gewijzigd; beide wegen komen hier langs, zodat de overgang altijd
        # plaatsvindt.
        await self._apply_planner_mode_change(previous_strategy)
        return False


def _float_or(value: Any, default: float) -> float:
    """Gebruik een numerieke waarde of een veilige default bij None/rommel."""
    if value is None:
        return float(default)
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
