"""API-tests voor de takenfunctie."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from hems.api.app import create_app
from hems.config import DEFAULT_CONFIG, Settings
from hems.core.ledger import LedgerStore
from hems.runtime.engine import HemsRuntime
from hems.storage.database import Database


def make_client(tmp_path: Path, token: str = "") -> tuple[TestClient, HemsRuntime]:
    settings = Settings(
        data_dir=tmp_path,
        database_url=f"sqlite:///{tmp_path / 'tasks-api.db'}",
        auth_token=token,
    )
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.optimizer.dry_run = True
    runtime = HemsRuntime(settings, config, store)
    app = create_app(runtime, settings, store, start_runtime=False)
    return TestClient(app), runtime


def template_task(client: TestClient, index: int = 0) -> dict:
    templates = client.get("/api/tasks/templates").json()
    return templates[index]["task"]


def test_tasks_api_lifecycle(tmp_path) -> None:
    client, runtime = make_client(tmp_path)
    with client:
        listing = client.get("/api/tasks").json()
        assert listing["enabled"] is False
        assert listing["tasks"] == []
        assert len(listing["templates"]) == 5

        catalog = client.get("/api/tasks/catalog").json()
        assert len(catalog["cards"]) >= 40
        assert catalog["capabilities"]["ev"] is True
        assert catalog["assets"]

        task = template_task(client)
        tested = client.post("/api/tasks/test", json={"task": task})
        assert tested.status_code == 200
        assert tested.json()["valid"] is True
        assert tested.json()["explanation"]["task_id"] == task["id"]

        created = client.post("/api/tasks", json=task)
        assert created.status_code == 201
        assert created.json()["task"]["id"] == task["id"]
        assert created.json()["task"]["valid"] is True

        duplicate = client.post("/api/tasks", json=task)
        assert duplicate.status_code == 409

        enabled = client.post("/api/tasks/enabled", json={"enabled": True})
        assert enabled.status_code == 200
        assert enabled.json()["enabled"] is True
        assert runtime.config.features.tasks is True

        runtime.tasks.tick()
        detail = client.get(f"/api/tasks/{task['id']}")
        assert detail.status_code == 200
        assert detail.json()["task"]["valid"] is True
        assert detail.json()["trace"] is not None
        trace = client.get(f"/api/tasks/{task['id']}/trace")
        assert trace.status_code == 200
        assert trace.json()["task_id"] == task["id"]

        updated = client.put(
            f"/api/tasks/{task['id']}",
            json={**task, "priority": 70, "name": "Aangepast"},
        )
        assert updated.status_code == 200
        assert updated.json()["task"]["priority"] == 70
        assert updated.json()["task"]["name"] == "Aangepast"

        mismatch = client.put("/api/tasks/andere_id", json=task)
        assert mismatch.status_code == 400

        deleted = client.delete(f"/api/tasks/{task['id']}")
        assert deleted.status_code == 200
        assert client.get(f"/api/tasks/{task['id']}").status_code == 404
        assert client.delete(f"/api/tasks/{task['id']}").status_code == 404


def test_tasks_api_rejects_invalid_task(tmp_path) -> None:
    client, _ = make_client(tmp_path)
    with client:
        task = template_task(client)
        task["conditions"][0] = {
            "id": "c1",
            "type": "price_is_above",
            "args": {"ct": "duur"},
        }
        response = client.post("/api/tasks", json=task)
        assert response.status_code == 400
        assert "getal" in response.json()["detail"]

        tested = client.post("/api/tasks/validate", json={"task": task})
        assert tested.status_code == 200
        assert tested.json()["valid"] is False
        assert tested.json()["errors"]


def test_tasks_api_enforces_max_tasks(tmp_path) -> None:
    client, runtime = make_client(tmp_path)
    with client:
        runtime.config.tasks.max_tasks = 1
        first = template_task(client, 0)
        second = template_task(client, 1)
        assert client.post("/api/tasks", json=first).status_code == 201
        response = client.post("/api/tasks", json=second)
        assert response.status_code == 400
        assert "Maximaal" in response.json()["detail"]


def test_tasks_api_write_requires_admin(tmp_path) -> None:
    client, _ = make_client(tmp_path, token="geheim")
    with client:
        task = template_task(client)
        assert client.post("/api/tasks", json=task).status_code == 403
        assert client.post("/api/tasks/enabled", json={"enabled": True}).status_code == 403
        assert client.post("/api/auth/login", json={"token": "geheim"}).status_code == 200
        assert client.post("/api/tasks", json=task).status_code == 201


def test_task_notifications_api(tmp_path) -> None:
    client, runtime = make_client(tmp_path)
    with client:
        runtime.tasks.notify("taak", "Taak", "Hallo", "info")
        listing = client.get("/api/tasks/notifications").json()
        assert len(listing) == 1
        assert listing[0]["message"] == "Hallo"
        assert client.delete("/api/tasks/notifications").status_code == 200
        assert client.get("/api/tasks/notifications").json() == []


def test_tasks_api_disabled_by_default_and_toggle_off(tmp_path) -> None:
    client, runtime = make_client(tmp_path)
    with client:
        assert client.get("/api/tasks").json()["enabled"] is False
        assert client.post("/api/tasks/enabled", json={"enabled": True}).status_code == 200
        assert runtime.config.features.tasks is True
        assert client.post("/api/tasks/enabled", json={"enabled": False}).status_code == 200
        assert runtime.config.features.tasks is False
