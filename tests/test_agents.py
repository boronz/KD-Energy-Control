from __future__ import annotations

import tomllib
from pathlib import Path

import yaml

from hems.config import VERSION


def test_agents_file_matches_current_version_and_has_governance_sections() -> None:
    text = (Path(__file__).parents[1] / "AGENTS.md").read_text(encoding="utf-8")
    assert f"versie **{VERSION}**" in text
    assert "## 2. Onverhandelbare regels" in text
    assert "## 3. Actuele planstatus" in text
    assert "### Automatische planstatus, regels alleen na goedkeuring" in text
    assert "## 8. Definition of done" in text
    assert "Sectie 3 (Actuele planstatus)" in text
    assert "spelregels" in text
    assert "expliciete goedkeuring" in text


def test_ha_app_version_matches_root_release() -> None:
    """HA Supervisor ziet alleen een update bij een nieuwe config.yaml-versie."""
    root = Path(__file__).parents[1]
    manifest = yaml.safe_load((root / "ha-app" / "config.yaml").read_text(encoding="utf-8"))
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    assert manifest["version"] == VERSION
    assert project["project"]["version"] == VERSION



def test_ha_app_direct_api_port_and_guard_defaults() -> None:
    root = Path(__file__).parents[1]
    manifest = yaml.safe_load((root / "ha-app" / "config.yaml").read_text(encoding="utf-8"))
    assert manifest["ports"]["8099/tcp"] == 8098
    assert manifest["options"]["direct_api"] is False
