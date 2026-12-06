"""Universele Home Assistant-adapter voor meerdere assets.

Eén adapter beheert één HA-verbinding en meerdere assets. Elke asset heeft zijn
eigen entitymapping in ``asset.options["entities"]`` en eventueel eigen
services in ``asset.options["services"]``. De adapter leest alle benodigde
entiteiten in één ``/api/states``-call en bouwt per asset een ``AssetState``.
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import time
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from hems.adapters.base import Adapter, AdapterSnapshot
from hems.adapters.ha_bridge import HABridgeError
from hems.config import AdapterConfig
from hems.core.domain import (
    AssetConfig,
    AssetKind,
    AssetState,
    Capability,
    CommandAction,
    CommandResult,
    ControlCommand,
    DeviceHealth,
    MeterReading,
)
from hems.core.timeutil import DEFAULT_TZ, UTC

SWITCH_DOMAINS = {"switch", "light", "fan", "input_boolean"}


class HomeAssistantAdapter(Adapter):
    type = "homeassistant"

    def __init__(self, adapter_id: str, config: AdapterConfig, assets: list[AssetConfig], tz: ZoneInfo = DEFAULT_TZ) -> None:
        super().__init__(adapter_id, config, assets, tz)
        opts = self.options
        self.url = str(opts.get("url", "")).strip().rstrip("/")
        self.token = str(opts.get("token", "")).strip()
        self.verify_ssl = self._option_bool(opts, "verify_tls", True)
        self.timeout_s = max(0.5, self._option_float(opts, "timeout_s", 8.0))
        self.min_interval_s = max(0.0, self._option_float(opts, "min_interval_s", 2.0))
        self.stale_after_s = max(10.0, self._option_float(opts, "stale_after_s", 60.0))
        self._client: Any = None
        self._owns_client = False
        self._cache: dict[str, dict[str, Any]] = {}
        self._cache_ts = 0.0
        self._last_ok: datetime | None = None
        self._last_error = ""
        self._stop = asyncio.Event()

    # ------------------------------------------------------------------
    # Levenscyclus
    # ------------------------------------------------------------------
    async def start(self) -> None:
        self._started = True
        self._stop = asyncio.Event()
        if not self.url or not self.token:
            self._set_health(DeviceHealth.UNKNOWN, "Home Assistant-URL/token ontbreekt")
            self._warning("homeassistant: gedeelde HA-URL en token ontbreken")
            return
        self._set_health(DeviceHealth.UNKNOWN, "wacht op eerste HA-poll")

    async def stop(self) -> None:
        self._stop.set()
        client, self._client = self._client, None
        if client is not None and self._owns_client:
            with contextlib.suppress(Exception):
                await client.aclose()
        self._started = False
        self._set_health(DeviceHealth.OFFLINE, "gestopt")

    def _ensure_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not self.url or not self.token:
            raise HABridgeError("Home Assistant-url of token ontbreekt")
        import httpx

        self._client = httpx.AsyncClient(
            base_url=self.url,
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
            timeout=self.timeout_s,
            verify=self.verify_ssl,
        )
        self._owns_client = True
        return self._client

    # ------------------------------------------------------------------
    # Lezen
    # ------------------------------------------------------------------
    def _assets(self) -> list[AssetConfig]:
        return [asset for asset in self.assets if asset.enabled and asset.options.get("entities")]

    def _entities_for(self, asset: AssetConfig) -> dict[str, str]:
        raw = dict(asset.options.get("entities") or {})
        return {str(key): str(value) for key, value in raw.items() if str(value).strip()}

    async def _refresh(self) -> None:
        entities = {
            entity
            for asset in self._assets()
            for entity in self._entities_for(asset).values()
        }
        if not entities:
            self._set_health(DeviceHealth.UNKNOWN, "geen HA-entiteiten geconfigureerd")
            return
        client = self._ensure_client()
        response = await client.get("/api/states")
        status = int(getattr(response, "status_code", 0) or 0)
        if status in (401, 403):
            raise HABridgeError("Home Assistant weigert het token")
        if status >= 400:
            raise HABridgeError(f"/api/states gaf HTTP {status}")
        payload = response.json()
        if inspect.isawaitable(payload):
            payload = await payload
        if not isinstance(payload, list):
            raise HABridgeError("/api/states gaf geen lijst")
        self._cache = {
            str(row["entity_id"]): row
            for row in payload
            if isinstance(row, dict) and row.get("entity_id") and str(row["entity_id"]) in entities
        }
        missing = entities - set(self._cache)
        if missing:
            raise HABridgeError(f"{len(missing)} HA-entiteit(en) niet gevonden: {', '.join(sorted(missing)[:3])}")
        self._cache_ts = time.monotonic()
        self._last_ok = datetime.now(UTC)
        self._last_error = ""
        self._set_health(DeviceHealth.ONLINE, "Home Assistant online")

    def _raw(self, asset: AssetConfig, key: str) -> dict[str, Any] | None:
        entity_id = self._entities_for(asset).get(key)
        return self._cache.get(entity_id) if entity_id else None

    def _value(self, asset: AssetConfig, key: str) -> float | None:
        payload = self._raw(asset, key)
        if not payload:
            return None
        state = str(payload.get("state", "")).strip().lower()
        if state in {"", "unknown", "unavailable", "none", "null"}:
            return None
        try:
            return float(state)
        except ValueError:
            return None

    def _bool(self, asset: AssetConfig, key: str) -> bool | None:
        payload = self._raw(asset, key)
        if not payload:
            return None
        state = str(payload.get("state", "")).strip().lower()
        if state in {"on", "true", "1", "yes", "open", "home", "charging"}:
            return True
        if state in {"off", "false", "0", "no", "closed", "not_home", "idle", "standby"}:
            return False
        return None

    def _text(self, asset: AssetConfig, key: str) -> str | None:
        payload = self._raw(asset, key)
        if not payload:
            return None
        state = str(payload.get("state", "")).strip()
        return None if state.lower() in {"", "unknown", "unavailable", "none", "null"} else state

    async def read(self) -> AdapterSnapshot:
        now = datetime.now(UTC)
        try:
            if not self.url or not self.token:
                return self._offline("Home Assistant is niet geconfigureerd", now)
            if (time.monotonic() - self._cache_ts >= self.min_interval_s) or not self._cache:
                await self._refresh()
            if self._last_ok is None:
                return self._offline(self._last_error or "nog geen HA-poll", now)
            age = (now - self._last_ok).total_seconds()
            if age > self.stale_after_s:
                return self._offline(f"HA-poll is {age:.0f} s oud", now)
            states = [self._asset_state(asset, now) for asset in self.assets]
            meters = [meter for asset in self.assets if asset.kind is AssetKind.GRID_METER and (meter := self._meter(asset, now))]
            return self._snapshot(states, meters[0] if meters else None, [])
        except Exception as exc:
            self._last_error = str(exc)
            self._set_health(DeviceHealth.OFFLINE, f"HA-leesfout: {exc}")
            return self._offline(f"HA-leesfout: {exc}", now)

    def _offline(self, reason: str, now: datetime) -> AdapterSnapshot:
        return self._snapshot(
            [
                self._state(asset, online=False, health=DeviceHealth.OFFLINE, detail=reason)
                for asset in self.assets
            ],
            None,
            [reason],
        )

    def _asset_state(self, asset: AssetConfig, now: datetime) -> AssetState:
        if asset.kind is AssetKind.GRID_METER:
            power = self._value(asset, "power") or 0.0
            return self._state(
                asset,
                power_w=power,
                energy_kwh=self._value(asset, "import_energy"),
                phases=asset.limits.phases or 1,
                extra={"grid_power_w": power, "entities": self._entities_for(asset)},
            )
        if asset.kind is AssetKind.PV_INVERTER:
            pv_power = self._value(asset, "power")
            return self._state(asset, power_w=max(0.0, pv_power or 0.0), phases=asset.limits.phases, extra={"pv_power_w": pv_power})
        if asset.kind is AssetKind.BATTERY:
            battery_power = self._value(asset, "battery_power")
            soc = self._value(asset, "battery_soc")
            return self._state(asset, power_w=battery_power or 0.0, soc_pct=soc, extra={"battery_power_w": battery_power, "battery_soc_pct": soc})
        if asset.kind is AssetKind.EV_CHARGER:
            ev_power = self._value(asset, "ev_power")
            soc = self._value(asset, "ev_soc")
            connected = self._bool(asset, "ev_connected")
            return self._state(
                asset,
                power_w=ev_power or 0.0,
                soc_pct=soc,
                extra={"ev_power_w": ev_power, "soc_pct": soc, "connected": connected, "charging": bool(ev_power and ev_power > 0)},
            )
        if asset.kind is AssetKind.SMART_PLUG:
            plug_power = self._value(asset, "plug_power")
            energy = self._value(asset, "plug_energy")
            switch = self._bool(asset, "plug_switch")
            return self._state(
                asset,
                power_w=max(0.0, plug_power or 0.0),
                energy_kwh=energy,
                extra={"plug_power_w": plug_power, "plug_energy_kwh": energy, "switch_on": switch, "state": self._text(asset, "plug_switch")},
            )
        if asset.kind is AssetKind.HEAT_PUMP:
            hp_power_in = self._value(asset, "hp_power_in") or self._value(asset, "hp_power")
            hp_power_out = self._value(asset, "hp_power_out")
            cop = self._value(asset, "hp_cop")
            if cop is None and hp_power_in and hp_power_out is not None:
                cop = hp_power_out / hp_power_in
            energy_electric = self._value(asset, "hp_energy_electric")
            energy_heat = self._value(asset, "hp_energy_heat")
            return self._state(
                asset,
                power_w=hp_power_in or 0.0,
                extra={
                    "on": self._bool(asset, "hp_on"),
                    "power_w": hp_power_in,
                    "power_out_w": hp_power_out,
                    "cop": round(cop, 2) if cop is not None else None,
                    "cop_seasonal": round(energy_heat / energy_electric, 2)
                    if energy_heat is not None and energy_electric
                    else None,
                    "state": self._text(asset, "hp_state"),
                    "indoor_temp_c": self._value(asset, "hp_room"),
                    "outdoor_temp_c": self._value(asset, "hp_air_in"),
                    "buffer_temp_c": self._value(asset, "hp_water_out"),
                    "dhw_temp_c": self._value(asset, "hp_dhw_top"),
                    "setpoint_c": self._value(asset, "hp_room_target"),
                    "buffer_setpoint_c": self._value(asset, "hp_thermostat_setpoint"),
                    "dhw_setpoint_c": self._value(asset, "hp_dhw_target"),
                    "rpm": self._value(asset, "hp_rpm"),
                    "compressor_pct": self._value(asset, "hp_compressor"),
                },
            )
        return self._state(asset, online=False, detail="onbekend HA-assettype")

    def _meter(self, asset: AssetConfig, now: datetime) -> MeterReading | None:
        power = self._value(asset, "power")
        if power is None:
            return None
        import_energy = self._value(asset, "import_energy")
        export_energy = self._value(asset, "export_energy")
        return MeterReading(
            ts=now,
            power_import_w=max(0.0, power),
            power_export_w=max(0.0, -power),
            import_energy_kwh=import_energy,
            export_energy_kwh=export_energy,
            phases=asset.limits.phases or 1,
            source="homeassistant",
            extra={"entities": self._entities_for(asset)},
        )

    # ------------------------------------------------------------------
    # Schrijven
    # ------------------------------------------------------------------
    async def apply(self, command: ControlCommand) -> CommandResult:
        try:
            if self.safe_mode:
                return self._failure(command, "Veilige modus: HA-schrijfacties zijn geblokkeerd")
            asset = self.asset(command.asset_id)
            if asset is None:
                return self._failure(command, f"onbekend asset {command.asset_id!r}")
            if command.action is not CommandAction.SET_ON_OFF:
                return self._failure(command, f"homeassistant ondersteunt {command.action.value!r} niet")
            on = bool(command.value if command.value is not None else command.payload.get("on"))
            if asset.kind is AssetKind.SMART_PLUG:
                key, prefix = "plug_switch", "plug"
            elif asset.kind is AssetKind.HEAT_PUMP:
                key, prefix = "hp_on", "hp"
            else:
                key, prefix = "ev_switch", "ev"
            entity = self._entities_for(asset).get(key)
            if not entity:
                return self._failure(command, f"geen schakelaar-entiteit voor {asset.kind.value}")
            service = self._service(asset, f"{prefix}_turn_on" if on else f"{prefix}_turn_off", entity)
            if service is None:
                return self._failure(command, f"geen schakelservice voor {entity}")
            await self._post_service(str(service["domain"]), str(service["service"]), str(service.get("entity_id") or entity), {})
            return self._result(command, ok=True, applied=True, message=f"Home Assistant {entity} {'aan' if on else 'uit'}")
        except Exception as exc:
            return self._failure(command, f"Home Assistant schakelen mislukt: {exc}")

    def _service(self, asset: AssetConfig, key: str, entity: str) -> dict[str, Any] | None:
        services = dict(asset.options.get("services") or {})
        service = services.get(key)
        if isinstance(service, dict) and service.get("domain") and service.get("service"):
            return service
        domain = entity.split(".", 1)[0]
        if domain in SWITCH_DOMAINS:
            return {"domain": domain, "service": "turn_on" if key.endswith("on") else "turn_off", "entity_id": entity}
        return None

    async def _post_service(self, domain: str, service: str, entity_id: str, data: dict[str, Any]) -> None:
        client = self._ensure_client()
        response = await client.post(f"/api/services/{domain}/{service}", json={"entity_id": entity_id, **data})
        status = int(getattr(response, "status_code", 0) or 0)
        if status >= 400:
            raise HABridgeError(f"POST {domain}.{service} gaf HTTP {status}")

    def capabilities(self, asset_id: str) -> set[Capability]:
        caps = super().capabilities(asset_id)
        if not self.url or not self.token:
            caps.discard(Capability.SET_ON_OFF)
        return caps

    def diagnostics(self) -> dict[str, Any]:
        base = super().diagnostics()
        base.update({"url": self.url, "assets": list(self._cache.keys()), "last_ok": self._last_ok.isoformat() if self._last_ok else None})
        return base


__all__ = ["HomeAssistantAdapter"]
