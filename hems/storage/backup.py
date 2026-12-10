"""Volledige configuratie- en SQLite-back-up met gecontroleerde restore."""

from __future__ import annotations

import json
import shutil
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from ..config import HemsConfig, Settings
from .database import Database, DatabaseError, _sqlite_path

FORMAT = "kd-energy-control-full-backup"
MANIFEST = "manifest.json"
CONFIG = "config.json"
DATABASE = "hems.db"
MARKER = "restore-pending.json"


def _backup_dir(settings: Settings) -> Path:
    path = settings.data_dir / "backups"
    path.mkdir(parents=True, exist_ok=True)
    return path


def create_full_backup(settings: Settings, config: HemsConfig, database: Database) -> Path:
    """Schrijf een zip met volledige config en een consistente SQLite-kopie."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = _backup_dir(settings) / f"kd-energy-control-full-{stamp}.zip"
    with tempfile.TemporaryDirectory(prefix="hems-backup-") as temporary:
        temp = Path(temporary)
        db_path = temp / DATABASE
        database.backup_to(db_path)
        config_path = temp / CONFIG
        config_path.write_text(
            json.dumps(config.model_dump(mode="json"), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        manifest = {
            "format": FORMAT,
            "created_at": datetime.now().astimezone().isoformat(),
            "version": config.version,
            "files": [CONFIG, DATABASE],
        }
        (temp / MANIFEST).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name in (MANIFEST, CONFIG, DATABASE):
                archive.write(temp / name, name)
    return target


def _safe_extract(archive: zipfile.ZipFile, target: Path) -> None:
    allowed = {MANIFEST, CONFIG, DATABASE}
    for info in archive.infolist():
        name = info.filename
        if name not in allowed:
            raise ValueError(f"onverwacht bestand in back-up: {name!r}")
        if info.file_size > 512 * 1024 * 1024:
            raise ValueError("back-upbestand is te groot")
        destination = (target / name).resolve()
        if target.resolve() not in destination.parents:
            raise ValueError("ongeldig pad in back-up")
        with archive.open(info) as source, destination.open("wb") as output:
            shutil.copyfileobj(source, output)


def stage_restore(settings: Settings, raw: bytes, max_bytes: int = 512 * 1024 * 1024) -> dict[str, Any]:
    """Valideer een geüploadde back-up en zet hem klaar voor de volgende start."""
    if len(raw) > max_bytes:
        raise ValueError("back-up is te groot")
    if not raw.startswith(b"PK"):
        raise ValueError("bestand is geen zip-back-up")
    staging = settings.data_dir / "restore-staging"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True, exist_ok=True)
    archive_path = staging / "upload.zip"
    archive_path.write_bytes(raw)
    try:
        with zipfile.ZipFile(archive_path) as archive:
            _safe_extract(archive, staging)
        manifest = json.loads((staging / MANIFEST).read_text(encoding="utf-8"))
        if manifest.get("format") != FORMAT:
            raise ValueError("onbekend back-upformaat")
        config = json.loads((staging / CONFIG).read_text(encoding="utf-8"))
        if not isinstance(config, dict):
            raise ValueError("ongeldige configuratie in back-up")
        if not (staging / DATABASE).read_bytes().startswith(b"SQLite format 3\x00"):
            raise ValueError("database in back-up is geen SQLite-bestand")
        if settings.database_url and settings.database_url.startswith(("postgres://", "postgresql://")):
            raise ValueError("restore wordt alleen voor SQLite ondersteund")
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    marker = {
        "created_at": datetime.now().astimezone().isoformat(),
        "staging": str(staging),
        "manifest": manifest,
    }
    (settings.data_dir / MARKER).write_text(json.dumps(marker, indent=2), encoding="utf-8")
    archive_path.unlink(missing_ok=True)
    return {"ok": True, "restart_required": True, "created_at": marker["created_at"]}


def apply_pending_restore(settings: Settings) -> str:
    """Pas een gestageerde restore toe vóór config en database worden geopend."""
    marker_path = settings.data_dir / MARKER
    if not marker_path.exists():
        return ""
    try:
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
        staging = Path(str(marker.get("staging", "")))
        config_source = staging / CONFIG
        database_source = staging / DATABASE
        if not config_source.is_file() or not database_source.is_file():
            raise ValueError("restore-staging is onvolledig")
        if not database_source.read_bytes().startswith(b"SQLite format 3\x00"):
            raise ValueError("restore-database is geen SQLite-bestand")
        config_path = settings.resolved_config_file
        config_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(config_source, config_path)
        db_target = Path(_sqlite_path(settings.resolved_database_url))
        if db_target.exists():
            shutil.copy2(db_target, db_target.with_suffix(db_target.suffix + ".pre-restore"))
        shutil.copy2(database_source, db_target)
        for suffix in ("-wal", "-shm"):
            db_target.with_name(db_target.name + suffix).unlink(missing_ok=True)
        shutil.rmtree(staging, ignore_errors=True)
        marker_path.unlink(missing_ok=True)
        return f"Back-up hersteld uit {staging}"
    except Exception:
        raise DatabaseError("back-up kon niet worden hersteld") from None


__all__ = ["apply_pending_restore", "create_full_backup", "stage_restore"]
