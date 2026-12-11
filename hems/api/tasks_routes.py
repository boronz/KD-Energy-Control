"""HTTP-routes voor gebruikersTaken.

De routes zijn bewust dun: validatie, opslag en uitleg zitten in
:mod:`hems.core.tasks` en de runtime. Schrijfacties worden door de
beveiligingsmiddleware al tot beheerders beperkt.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel

from ..config import Settings, save_config
from ..core.tasks import Task, explain_task, validate_task
from ..core.tasks.cards import get_card, is_available
from ..core.tasks.yaml_io import TaskYamlError, export_filename, tasks_from_yaml, tasks_to_yaml

if TYPE_CHECKING:  # pragma: no cover - alleen voor typecontrole
    from ..core.ledger import LedgerStore
    from ..runtime.engine import HemsRuntime


class TaskEnabledRequest(BaseModel):
    enabled: bool


class TaskTestRequest(BaseModel):
    task: Task


class TaskImportRequest(BaseModel):
    yaml: str
    mode: Literal["add", "replace"] = "add"
    dry_run: bool = False


def _task_errors(runtime: HemsRuntime, task: Task) -> list[str]:
    config = runtime.config
    errors = validate_task(task, config.assets)
    capabilities = runtime.tasks.capabilities()
    missing: list[str] = []
    for card in task.nodes:
        spec = get_card(card.type)
        if spec is not None and not is_available(spec, capabilities):
            missing.append(spec.label)
    if missing:
        errors.append(
            "deze installatie mist de benodigde onderdelen voor: "
            + ", ".join(sorted(set(missing)))
        )
    return errors


def _parse_import(runtime: HemsRuntime, text: str) -> list[Task]:
    try:
        tasks = tasks_from_yaml(text)
    except TaskYamlError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    errors: list[str] = []
    for task in tasks:
        problems = _task_errors(runtime, task)
        if problems:
            errors.append(f"{task.name}: " + "; ".join(problems))
    if errors:
        raise HTTPException(status_code=400, detail="; ".join(errors))
    return tasks


def _public_task(runtime: HemsRuntime, task: Task) -> dict[str, Any]:
    payload = task.model_dump(mode="json")
    errors = _task_errors(runtime, task)
    payload["valid"] = not errors
    payload["errors"] = errors
    return payload


def register_task_routes(
    app: FastAPI,
    runtime: HemsRuntime,
    settings: Settings,
    store: LedgerStore,
) -> None:
    """Registreer alle taken-endpoints op de app."""

    @app.get("/api/tasks")
    async def list_tasks() -> dict[str, Any]:
        config = runtime.config
        return {
            "enabled": bool(config.features.tasks),
            "interval_s": float(config.tasks.interval_s),
            "max_tasks": int(config.tasks.max_tasks),
            "tasks": [_public_task(runtime, task) for task in config.tasks.items],
            "status": runtime.tasks.status(),
            "templates": runtime.tasks.templates(),
        }

    @app.get("/api/tasks/catalog")
    async def task_catalog() -> dict[str, Any]:
        return {
            "cards": runtime.tasks.catalog(),
            "assets": [
                {
                    "id": asset.id,
                    "name": asset.name,
                    "kind": asset.kind.value,
                    "capabilities": [capability.value for capability in asset.capabilities],
                }
                for asset in runtime.config.assets
                if asset.enabled
            ],
            "capabilities": runtime.tasks.capabilities().model_dump(mode="json"),
        }

    @app.get("/api/tasks/templates")
    async def task_templates() -> list[dict[str, Any]]:
        return runtime.tasks.templates()

    @app.get("/api/tasks/notifications")
    async def task_notifications() -> list[dict[str, Any]]:
        return list(runtime.tasks.notifications)

    @app.delete("/api/tasks/notifications")
    async def clear_task_notifications() -> dict[str, Any]:
        runtime.tasks.notifications.clear()
        return {"ok": True}

    @app.post("/api/tasks/enabled")
    async def set_tasks_enabled(body: TaskEnabledRequest) -> dict[str, Any]:
        config = runtime.config.model_copy(deep=True)
        config.features.tasks = bool(body.enabled)
        try:
            save_config(config, settings.resolved_config_file)
        except OSError as exc:
            raise HTTPException(status_code=500, detail=f"Taken opslaan mislukt: {exc}") from exc
        await runtime.apply_config(config)
        store.audit("tasks", "enabled", {"enabled": config.features.tasks})
        return {"ok": True, "enabled": bool(config.features.tasks)}

    @app.post("/api/tasks/validate")
    async def validate_task_route(body: TaskTestRequest) -> dict[str, Any]:
        errors = _task_errors(runtime, body.task)
        return {"valid": not errors, "errors": errors}

    @app.post("/api/tasks/test")
    async def test_task(body: TaskTestRequest) -> dict[str, Any]:
        errors = _task_errors(runtime, body.task)
        context = runtime.tasks.build_context()
        explanation = explain_task(body.task, context) if not errors else None
        return {
            "valid": not errors,
            "errors": errors,
            "explanation": explanation,
            "at": context.now.isoformat(),
        }

    @app.get("/api/tasks/export.yaml")
    async def export_tasks_yaml() -> Response:
        return Response(
            content=tasks_to_yaml(runtime.config.tasks.items),
            media_type="application/yaml",
            headers={
                "Content-Disposition": f'attachment; filename="{export_filename()}"',
            },
        )

    @app.post("/api/tasks/import")
    async def import_tasks_yaml(body: TaskImportRequest) -> dict[str, Any]:
        tasks = _parse_import(runtime, body.yaml)
        config = runtime.config
        existing = list(config.tasks.items)
        if body.mode == "replace":
            new_items = list(tasks)
        else:
            duplicates = [
                task.id
                for task in tasks
                if any(item.id == task.id for item in existing)
            ]
            if duplicates:
                raise HTTPException(
                    status_code=409,
                    detail=f"Taak-id bestaat al: {', '.join(duplicates)}",
                )
            new_items = [*existing, *tasks]
        maximum = int(config.tasks.max_tasks)
        if len(new_items) > maximum:
            raise HTTPException(
                status_code=400,
                detail=f"Maximaal {maximum} taken toegestaan",
            )
        public = [_public_task(runtime, task) for task in tasks]
        if body.dry_run:
            return {
                "ok": True,
                "dry_run": True,
                "mode": body.mode,
                "count": len(tasks),
                "tasks": public,
            }
        updated = config.model_copy(deep=True)
        updated.tasks.items = new_items
        try:
            save_config(updated, settings.resolved_config_file)
        except OSError as exc:
            raise HTTPException(
                status_code=500, detail=f"Taken importeren mislukt: {exc}"
            ) from exc
        await runtime.apply_config(updated)
        store.audit(
            "tasks",
            "imported",
            {"mode": body.mode, "count": len(tasks), "ids": [task.id for task in tasks]},
        )
        return {
            "ok": True,
            "mode": body.mode,
            "count": len(tasks),
            "tasks": public,
        }

    @app.get("/api/tasks/{task_id}")
    async def get_task(task_id: str) -> dict[str, Any]:
        task = runtime.tasks.task(task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="Taak niet gevonden")
        trace = runtime.tasks.trace(task_id)
        return {
            "task": _public_task(runtime, task),
            "trace": trace.as_dict() if trace is not None else None,
        }

    @app.get("/api/tasks/{task_id}/trace")
    async def task_trace(task_id: str) -> dict[str, Any]:
        trace = runtime.tasks.trace(task_id)
        if trace is None:
            raise HTTPException(status_code=404, detail="Nog geen evaluatie voor deze taak")
        return trace.as_dict()

    @app.post("/api/tasks", status_code=201)
    async def create_task(task: Task) -> dict[str, Any]:
        config = runtime.config
        if any(existing.id == task.id for existing in config.tasks.items):
            raise HTTPException(status_code=409, detail=f"Taak-id {task.id!r} bestaat al")
        if len(config.tasks.items) >= int(config.tasks.max_tasks):
            raise HTTPException(
                status_code=400,
                detail=f"Maximaal {config.tasks.max_tasks} taken toegestaan",
            )
        errors = _task_errors(runtime, task)
        if errors:
            raise HTTPException(status_code=400, detail="; ".join(errors))
        updated = config.model_copy(deep=True)
        updated.tasks.items = [*updated.tasks.items, task]
        try:
            save_config(updated, settings.resolved_config_file)
        except OSError as exc:
            raise HTTPException(status_code=500, detail=f"Taak opslaan mislukt: {exc}") from exc
        await runtime.apply_config(updated)
        store.audit("tasks", "created", {"task_id": task.id, "name": task.name})
        return {"ok": True, "task": _public_task(runtime, task)}

    @app.put("/api/tasks/{task_id}")
    async def update_task(task_id: str, task: Task) -> dict[str, Any]:
        if task.id != task_id:
            raise HTTPException(status_code=400, detail="Taak-id in de URL en de body verschillen")
        config = runtime.config
        if not any(existing.id == task_id for existing in config.tasks.items):
            raise HTTPException(status_code=404, detail="Taak niet gevonden")
        errors = _task_errors(runtime, task)
        if errors:
            raise HTTPException(status_code=400, detail="; ".join(errors))
        updated = config.model_copy(deep=True)
        updated.tasks.items = [
            task if existing.id == task_id else existing for existing in updated.tasks.items
        ]
        try:
            save_config(updated, settings.resolved_config_file)
        except OSError as exc:
            raise HTTPException(status_code=500, detail=f"Taak opslaan mislukt: {exc}") from exc
        await runtime.apply_config(updated)
        store.audit("tasks", "updated", {"task_id": task.id, "name": task.name})
        return {"ok": True, "task": _public_task(runtime, task)}

    @app.delete("/api/tasks/{task_id}")
    async def delete_task(task_id: str) -> dict[str, Any]:
        config = runtime.config
        remaining = [task for task in config.tasks.items if task.id != task_id]
        if len(remaining) == len(config.tasks.items):
            raise HTTPException(status_code=404, detail="Taak niet gevonden")
        updated = config.model_copy(deep=True)
        updated.tasks.items = remaining
        try:
            save_config(updated, settings.resolved_config_file)
        except OSError as exc:
            raise HTTPException(status_code=500, detail=f"Taak verwijderen mislukt: {exc}") from exc
        await runtime.apply_config(updated)
        store.audit("tasks", "deleted", {"task_id": task_id})
        return {"ok": True, "deleted": task_id}


__all__ = ["register_task_routes"]
