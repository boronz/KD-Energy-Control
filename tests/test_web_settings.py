"""Structuurtests voor de apparaatconfiguratie in Instellingen."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "web" / "index.html"
APP_JS = ROOT / "web" / "static" / "app.js"
STYLES = ROOT / "web" / "static" / "styles.css"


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
        "slimm": "smart_plug",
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


def test_all_wizards_open_in_the_shared_modal() -> None:
    html = _index()
    assert 'id="wizardModal"' in html
    assert 'id="wizardModalBody"' in html
    for wizard_id in ("setupWizard", "deviceWizard", "vehicleWizard", "compensationWizard", "ereWizard"):
        assert f'id="{wizard_id}"' in html
    js = APP_JS.read_text(encoding="utf-8")
    assert "function openWizardModal(" in js
    assert "function closeWizardFromModal(" in js
    css = STYLES.read_text(encoding="utf-8")
    assert ".wizard-modal .wizard { display: block; }" in css


def test_smart_devices_have_own_tab_and_main_menu_is_a_dropdown() -> None:
    html = _index()
    assert 'data-settings="slimm"' in html
    assert 'data-section="slimm"' in html
    assert 'data-device-section="koppelingen"' not in html
    assert 'class="subnav device-subnav"' not in html
    assert 'data-hash="laden"' in html
    assert 'data-hash="warmtepomp"' in html


def test_weheat_states_that_it_runs_via_home_assistant() -> None:
    js = APP_JS.read_text(encoding="utf-8")
    assert "Weheat kan alleen via Home Assistant." in js
    assert "Home Assistant-verbinding uit Koppelingen wordt gebruikt" in js
    assert "state.setup.values.ha_reused" in js
    assert "if (setup.requestId !== requestId" in js
    assert "Merken laden…" in js


def test_ere_refresh_keeps_the_wizard_open() -> None:
    js = APP_JS.read_text(encoding="utf-8")
    assert "saveConfig(null, { keepEditing: true })" in js
    assert "if (!keepEditing)" in js


def test_advanced_adapters_are_under_connections() -> None:
    html = _index()
    assert 'id="openAdvancedAdapters"' in html
    assert 'id="adapterForms"' in html
    assert 'id="deviceWizardHome"' in html
