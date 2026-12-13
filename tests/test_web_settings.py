"""Structuurtests voor de apparaatconfiguratie in Instellingen."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "web" / "index.html"
APP_JS = ROOT / "web" / "static" / "app.js"


def _index() -> str:
    return INDEX.read_text(encoding="utf-8")


def test_no_central_devices_and_adapters_tab() -> None:
    html = _index()
    assert 'data-settings="apparaten"' not in html
    assert 'data-section="apparaten"' not in html


def test_devices_are_added_from_their_own_settings_tab() -> None:
    html = _index()
    expected = {
        "net": "grid_meter",
        "batterij": "battery,hybrid_inverter",
        "pv": "pv_inverter",
        "ev": "ev_charger",
        "warmtepomp": "heat_pump",
        "koppelingen": "smart_plug",
    }
    for section, kind in expected.items():
        assert (
            f'data-add-device="{kind}" data-device-section="{section}"' in html
        ), f"ontbrekende toevoegknop voor {section}"


def test_configured_devices_have_a_current_setup_card() -> None:
    js = APP_JS.read_text(encoding="utf-8")
    assert "Huidige setup" in js
    assert "Wijzig setup" in js
    assert "device-current" in js
    assert "deviceSetupCard" in js


def test_wizard_can_open_in_every_device_tab() -> None:
    html = _index()
    for section in ("net", "batterij", "pv", "ev", "warmtepomp", "koppelingen", "adapters"):
        assert f'data-device-wizard-slot="{section}"' in html


def test_advanced_adapters_are_under_connections() -> None:
    html = _index()
    assert 'id="openAdvancedAdapters"' in html
    assert 'id="adapterForms"' in html
    assert 'id="deviceWizardHome"' in html
