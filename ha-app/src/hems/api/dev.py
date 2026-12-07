"""Alleen-lezen ontwikkel-API voor data-inspectie tijdens het bouwen.

Deze router is bewust losgekoppeld van de productie-API:

* hij wordt alleen geladen als ``HEMS_DEV_API=1`` **en** een beheerderstoken is
  ingesteld;
* alle endpoints zijn read-only;
* geheimen worden geredigeerd;
* de OpenAPI-specificatie is alleen in deze modus beschikbaar.

Verwijderen van deze module mag de app niet breken zolang
:func:`build_dev_router` niet wordt geïncludeerd.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ..config import VERSION
from ..core.evaluation import evaluate_latest_plan
from ..core.timeutil import UTC, parse_datetime

if TYPE_CHECKING:
    from ..core.ledger import LedgerStore
    from ..runtime.engine import HemsRuntime

_SECRET_PARTS = ("token", "password", "secret", "api_key", "apikey")
_REDACT_KEYS = {"postcode"}


def _jsonable(value: Any) -> Any:
    """Zet pydantic-modellen om naar JSON-compatibele data."""
    dump = getattr(value, "model_dump", None)
    if callable(dump):
        return dump(mode="json")
    return value


def redact(value: Any) -> Any:
    """Verwijder tokens, wachtwoorden, secrets en postcode recursief."""
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            lowered = str(key).lower()
            if any(part in lowered for part in _SECRET_PARTS) or lowered in _REDACT_KEYS:
                cleaned[str(key)] = ""
            else:
                cleaned[str(key)] = redact(item)
        return cleaned
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


def _period(start: str | None, end: str | None, days: int) -> tuple[datetime, datetime]:
    finish = parse_datetime(end) if end else datetime.now(UTC)
    begin = parse_datetime(start) if start else finish - timedelta(days=days)
    if begin >= finish:
        raise HTTPException(status_code=400, detail="start moet voor end liggen")
    return begin, finish


def _plan_payload(plan: Any) -> dict[str, Any]:
    if plan is None:
        return {"available": False, "plan": None}
    return {"available": True, "plan": _jsonable(plan)}


def build_dev_router(
    runtime: HemsRuntime,
    store: LedgerStore,
    *,
    is_admin: Callable[[Request], bool],
) -> APIRouter:
    """Bouw de read-only dev-router; de aanroeper regelt de feature flag."""

    def require_admin(request: Request) -> None:
        if not is_admin(request):
            raise HTTPException(status_code=403, detail="Dev-API vereist beheerdersrechten")

    router = APIRouter(
        prefix="/api/dev",
        tags=["dev"],
        dependencies=[Depends(require_admin)],
    )

    @router.get("/snapshot")
    def snapshot(
        days: int = Query(1, ge=1, le=30),
        include_plan: bool = True,
        include_config: bool = True,
        include_ledger: bool = True,
    ) -> dict[str, Any]:
        """Compacte momentopname van runtime, optimizer, plan en grootboek."""
        now = datetime.now(UTC)
        status = runtime.status()
        start = now - timedelta(days=days)
        ledger: dict[str, Any] | None = None
        if include_ledger:
            ledger = {
                "period": {"start": start.isoformat(), "end": now.isoformat()},
                "summary": _jsonable(store.summary(start, now)),
                "daily": store.daily_costs(start, now),
            }
        return {
            "generated_at": now.isoformat(),
            "version": VERSION,
            "dev_api": True,
            "runtime": {
                "mode": status.mode,
                "safe_mode": status.safe_mode,
                "setup_required": status.setup_required,
                "strategy": status.strategy.value,
                "warnings": status.warnings,
                "adapters": status.adapters,
                "safety": _jsonable(status.safety),
                "watchdog": _jsonable(status.watchdog),
                "house": _jsonable(status.house),
                "battery_target": status.battery_target,
                "vehicle_soc": status.vehicle_soc,
                "battery_control": status.battery_control,
            },
            "optimizer": _jsonable(status.optimizer),
            "home_model": _jsonable(runtime.home_model) if runtime.home_model else None,
            "plan": _plan_payload(runtime.latest_plan()) if include_plan else None,
            "config": redact(_jsonable(runtime.config)) if include_config else None,
            "ledger": ledger,
        }

    @router.get("/plan")
    def plan() -> dict[str, Any]:
        """Laatste plan, inclusief alle kwartierslots."""
        return _plan_payload(runtime.latest_plan())

    @router.get("/plan/history")
    def plan_history(limit: int = Query(20, ge=1, le=100)) -> dict[str, Any]:
        """Metadata van recente plannen."""
        return {"plans": store.plan_history(limit)}

    @router.get("/forecast")
    def forecast_status() -> dict[str, Any]:
        """Status en punten van de optionele forecastlaag."""
        status = runtime.forecast.status()
        series = runtime.forecast.current()
        return {
            **status,
            "points": [
                {
                    "start": point.start.isoformat(),
                    "end": point.end.isoformat(),
                    "pv_w": round(point.pv_w, 3),
                    "temperature_c": point.temperature_c,
                }
                for point in (series.points if series is not None else ())
            ],
        }

    @router.get("/evaluation")
    def evaluation() -> dict[str, Any]:
        """Plan-versus-werkelijkheid van het laatste plan."""
        result = evaluate_latest_plan(store)
        return {
            "available": result is not None,
            "evaluation": _jsonable(result) if result is not None else None,
        }

    @router.get("/ledger")
    def ledger(
        start: str | None = None,
        end: str | None = None,
        days: int = Query(1, ge=1, le=90),
    ) -> dict[str, Any]:
        """Kwartierintervallen en toerekeningen voor een periode."""
        begin, finish = _period(start, end, days)
        return {
            "start": begin.isoformat(),
            "end": finish.isoformat(),
            "intervals": store.energy_intervals(begin, finish),
            "allocations": store.allocations_between(begin, finish),
        }

    @router.get("/prices")
    def prices(
        start: str | None = None,
        end: str | None = None,
        days: int = Query(1, ge=1, le=30),
    ) -> dict[str, Any]:
        """Bewaarde prijsreeks voor een periode."""
        begin, finish = _period(start, end, days)
        return _jsonable(store.price_series(begin, finish))

    @router.get("/samples")
    def samples(
        asset_id: str | None = None,
        start: str | None = None,
        end: str | None = None,
        days: int = Query(1, ge=1, le=30),
        limit: int = Query(5000, ge=1, le=50000),
    ) -> dict[str, Any]:
        """Ruwe apparaatmetingen; nodig om batterij/thermiek te kalibreren."""
        begin, finish = _period(start, end, days)
        rows = store.asset_samples_between(begin, finish, asset_id)
        return {
            "start": begin.isoformat(),
            "end": finish.isoformat(),
            "asset_id": asset_id,
            "count": len(rows),
            "samples": rows[-limit:],
        }

    @router.get("/ev-sessions")
    def ev_sessions(
        start: str | None = None,
        end: str | None = None,
        days: int = Query(30, ge=1, le=365),
        limit: int = Query(100, ge=1, le=1000),
    ) -> dict[str, Any]:
        """EV-sessies voor patroonleren; zonder periode de recente sessies."""
        if start or end:
            begin, finish = _period(start, end, days)
            sessions = store.ev_sessions_between(begin, finish)[-limit:]
        else:
            sessions = store.recent_ev_sessions(limit)
        return {"sessions": [_jsonable(session) for session in sessions]}

    @router.get("/config")
    def config() -> dict[str, Any]:
        """Configuratie met geheimen geredigeerd."""
        return {"config": redact(_jsonable(runtime.config))}

    return router


__all__ = ["build_dev_router", "redact"]
