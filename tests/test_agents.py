from __future__ import annotations

from pathlib import Path

from hems.config import VERSION


def test_agents_file_matches_current_version_and_has_governance_sections() -> None:
    text = (Path(__file__).parents[1] / "AGENTS.md").read_text(encoding="utf-8")
    assert f"versie **{VERSION}**" in text
    assert "## 2. Onverhandelbare regels" in text
    assert "## 3. Actuele planstatus" in text
    assert "### Verplicht voorstel, geen automatische wijziging" in text
    assert "## 8. Definition of done" in text
    assert "nooit autonoom" in text
    assert "expliciete goedkeuring" in text
