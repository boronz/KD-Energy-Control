from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from hems.api.app import create_app
from hems.config import DEFAULT_CONFIG, Settings
from hems.core.ledger import LedgerStore
from hems.runtime.engine import HemsRuntime
from hems.storage.database import Database

BEARER = {"Authorization": "Bearer geheim"}


def make_client(
    tmp_path: Path,
    *,
    dev_api: bool,
    token: str = "geheim",
) -> tuple[TestClient, HemsRuntime]:
    settings = Settings(
        data_dir=tmp_path,
        database_url=f"sqlite:///{tmp_path / 'dev-api.db'}",
        auth_token=token,
        dev_api=dev_api,
    )
    store = LedgerStore(Database(settings.resolved_database_url))
    config = DEFAULT_CONFIG.model_copy(deep=True)
    config.optimizer.dry_run = True
    runtime = HemsRuntime(settings, config, store)
    return TestClient(create_app(runtime, settings, store, start_runtime=False)), runtime


def test_dev_api_is_off_by_default(tmp_path) -> None:
    client, _ = make_client(tmp_path, dev_api=False)
    with client:
        assert client.get("/api/dev/snapshot").status_code == 404
        assert client.get("/api/dev/openapi.json").status_code == 404
        assert client.get("/openapi.json").status_code == 404


def test_dev_api_requires_admin_token(tmp_path) -> None:
    client, _ = make_client(tmp_path, dev_api=True)
    with client:
        assert client.get("/api/dev/snapshot").status_code == 403
        assert client.get("/api/dev/openapi.json").status_code == 403
        assert client.get("/api/dev/snapshot", headers=BEARER).status_code == 200


def test_dev_api_without_token_does_not_start(tmp_path) -> None:
    client, _ = make_client(tmp_path, dev_api=True, token="")
    with client:
        assert client.get("/api/dev/snapshot").status_code == 404
        assert client.get("/api/dev/openapi.json").status_code == 404


def test_dev_openapi_schema_is_available_with_admin(tmp_path) -> None:
    client, _ = make_client(tmp_path, dev_api=True)
    with client:
        response = client.get("/api/dev/openapi.json", headers=BEARER)
        assert response.status_code == 200
        schema = response.json()
        assert schema["openapi"].startswith("3.")
        assert "/api/dev/snapshot" in schema["paths"]
        assert "/api/dev/ledger" in schema["paths"]


def test_dev_snapshot_redacts_secrets_and_is_read_only(tmp_path) -> None:
    client, runtime = make_client(tmp_path, dev_api=True)
    runtime.config.ere.api_token = "ere-geheim"
    runtime.config.mqtt.password = "mqtt-geheim"
    runtime.config.home_assistant.token = "ha-geheim"
    runtime.config.site.postcode = "1234AB"
    with client:
        response = client.get("/api/dev/snapshot", headers=BEARER)
        assert response.status_code == 200
        payload = response.json()
        assert payload["dev_api"] is True
        assert payload["version"]
        config = payload["config"]
        assert config["ere"]["api_token"] == ""
        assert config["mqtt"]["password"] == ""
        assert config["home_assistant"]["token"] == ""
        assert config["site"]["postcode"] == ""
        assert "ere-geheim" not in response.text
        assert "mqtt-geheim" not in response.text
        assert "ha-geheim" not in response.text
        assert client.post("/api/dev/snapshot", headers=BEARER).status_code == 405


def test_dev_plan_and_ledger_endpoints(tmp_path) -> None:
    client, _ = make_client(tmp_path, dev_api=True)
    with client:
        plan = client.get("/api/dev/plan", headers=BEARER)
        assert plan.status_code == 200
        assert plan.json()["available"] is False
        ledger = client.get("/api/dev/ledger?days=1", headers=BEARER)
        assert ledger.status_code == 200
        assert ledger.json()["intervals"] == []
        prices = client.get("/api/dev/prices?days=1", headers=BEARER)
        assert prices.status_code == 200
        assert "slots" in prices.json()
        samples = client.get("/api/dev/samples?days=1", headers=BEARER)
        assert samples.status_code == 200
        assert samples.json()["samples"] == []
        sessions = client.get("/api/dev/ev-sessions", headers=BEARER)
        assert sessions.status_code == 200
        assert sessions.json()["sessions"] == []
        evaluation = client.get("/api/dev/evaluation", headers=BEARER)
        assert evaluation.status_code == 200
        assert evaluation.json()["available"] is False
