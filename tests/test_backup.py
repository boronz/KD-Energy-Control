from __future__ import annotations

import io
import json
import sqlite3
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from hems.api.app import create_app
from hems.config import DEFAULT_CONFIG, Settings
from hems.core.ledger import LedgerStore
from hems.runtime.engine import HemsRuntime
from hems.storage.backup import (
    CONFIG,
    DATABASE,
    MARKER,
    apply_pending_restore,
    create_full_backup,
    stage_restore,
)
from hems.storage.database import Database


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'hems.db'}", auth_token="")


def _sqlite_bytes(path: Path) -> bytes:
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE marker(value TEXT)")
    connection.execute("INSERT INTO marker VALUES ('restored')")
    connection.commit()
    connection.close()
    return path.read_bytes()


def _backup_zip(tmp_path: Path) -> bytes:
    db = tmp_path / "source.db"
    db.write_bytes(_sqlite_bytes(db))
    config = dict(DEFAULT_CONFIG.model_dump(mode="json"))
    config["site"] = {**config["site"], "name": "Herstelde woning"}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "manifest.json",
            json.dumps(
                {
                    "format": "kd-energy-control-full-backup",
                    "created_at": "2026-12-10T00:00:00+00:00",
                    "version": 1,
                    "files": [CONFIG, DATABASE],
                }
            ),
        )
        archive.writestr(CONFIG, json.dumps(config))
        archive.write(db, DATABASE)
    return buffer.getvalue()


def test_create_full_backup_contains_config_and_database(tmp_path) -> None:
    settings = _make_settings(tmp_path)
    settings.ensure_directories()
    Database(settings.resolved_database_url).connect()
    store = LedgerStore(Database(settings.resolved_database_url))
    path = create_full_backup(settings, DEFAULT_CONFIG, store.db)
    assert path.is_file()
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
    assert {CONFIG, DATABASE, "manifest.json"} <= names


def test_staged_restore_is_applied_before_start(tmp_path) -> None:
    settings = _make_settings(tmp_path)
    settings.ensure_directories()
    raw = _backup_zip(tmp_path)
    result = stage_restore(settings, raw)
    assert result["restart_required"] is True
    assert (settings.data_dir / MARKER).is_file()

    message = apply_pending_restore(settings)
    assert "hersteld" in message
    assert not (settings.data_dir / MARKER).exists()
    config = json.loads(settings.resolved_config_file.read_text(encoding="utf-8"))
    assert config["site"]["name"] == "Herstelde woning"
    db_path = Path(str(settings.resolved_database_url).removeprefix("sqlite:///"))
    assert db_path.is_file()
    connection = sqlite3.connect(db_path)
    try:
        assert connection.execute("SELECT value FROM marker").fetchone()[0] == "restored"
    finally:
        connection.close()


def test_restore_rejects_path_traversal_and_unknown_files(tmp_path) -> None:
    settings = _make_settings(tmp_path)
    settings.ensure_directories()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("../evil", "x")
    try:
        stage_restore(settings, buffer.getvalue())
    except ValueError as exc:
        assert "onverwacht bestand" in str(exc)
    else:
        raise AssertionError("pad-traversal had geweigerd moeten worden")


def test_backup_and_restore_api_require_admin(tmp_path) -> None:
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'api.db'}", auth_token="geheim")
    store = LedgerStore(Database(settings.resolved_database_url))
    runtime = HemsRuntime(settings, DEFAULT_CONFIG.model_copy(deep=True), store)
    client = TestClient(create_app(runtime, settings, store, start_runtime=False))
    with client:
        assert client.get("/api/system/backup/full").status_code == 403
        assert client.post("/api/system/restore", content=b"PK").status_code == 403
