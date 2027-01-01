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


def test_energy_house_card_sits_between_hour_plan_and_ledger() -> None:
    html = _index()
    card = html.index('id="energyHouseCard"')
    assert html.index('class="panel hour-card"') < card < html.index('class="overview-split"')
    assert 'id="ehStage"' in html
    assert 'id="ehLayerSolar"' in html
    assert 'id="ehLayerBattery"' in html
    assert 'id="ehLayerHeatPump"' in html
    assert 'id="ehLayerEv"' in html
    assert 'id="ehApps"' in html
    assert 'id="ehCompact"' in html
    assert 'static/energy-house/house.png' in html
    assert 'static/energy-house/solar.png' in html
    assert 'static/energy-house/battery.png' in html
    assert 'static/energy-house/heat-pump.png' in html
    assert 'static/energy-house/ev-charger.png' in html
    assert 'eh-i-house' in html


def test_energy_house_frontend_loads_and_scales_the_scene() -> None:
    js = APP_JS.read_text(encoding="utf-8")
    assert 'api("energy-house")' in js
    assert "function renderEnergyHouse(" in js
    assert "function fitEnergyHouseScene(" in js
    assert 'cardWidth < 820' in js
    assert "eh-pipe" in js
    assert "reverse: Number(current.grid_w) > 5" in js
    assert "reverse: Number(current.battery_w) < -5" in js
    assert "layout.hidden > 0" in js
    assert 'state.pollTick % 2 === 0' in js
    css = STYLES.read_text(encoding="utf-8")
    assert ".eh-pipe.is-idle" in css
    assert ".eh-pipe.is-hidden" in css
    assert ".energy-house-card.is-compact .eh-stage-wrap" in css
    assert (ROOT / "web" / "static" / "energy-house" / "LUCIDE-LICENSE.txt").exists()


def test_home_assistant_entity_mapping_is_manually_selectable() -> None:
    js = APP_JS.read_text(encoding="utf-8")
    assert "const HA_MAPPING_FIELDS = {" in js
    assert 'key: "plug_power"' in js
    assert 'key: "plug_energy"' in js
    assert 'key: "plug_switch"' in js
    assert 'grid_meter: [' in js
    assert "function haMappingFields(" in js
    assert "function haServicesFor(" in js
    assert 'plugin.id === "homeassistant" && setup.mappingEditable !== false' in js
    assert 'data-ha-entity-map="${field.key}"' in js
    assert '["ha_entity", "homeassistant"].includes(setup.plugin?.id)' in js
    assert "runSetupDiscovery({ silent: true, preserveMapping: true })" in js
    assert 'const preferredKind = ["grid_meter", "ev_charger", "heat_pump", "smart_plug"]' in js


def test_task_modals_are_not_nested_inside_login_modal() -> None:
    """De loginmodal mag de Taken-popups niet verbergen via een ontbrekende div."""

    from html.parser import HTMLParser

    class ParentParser(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.stack: list[tuple[str, str, str]] = []
            self.parents: dict[str, list[str]] = {}
            self.ids: set[str] = set()

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            data = dict(attrs)
            identifier = data.get("id") or ""
            if identifier:
                self.parents[identifier] = [f"{name}#{item or ''}" for name, item, _ in self.stack]
                self.ids.add(identifier)
            if tag not in {"input", "br", "img", "meta", "link", "hr", "path"}:
                self.stack.append((tag, identifier, data.get("class") or ""))

        def handle_endtag(self, tag: str) -> None:
            for index in range(len(self.stack) - 1, -1, -1):
                if self.stack[index][0] == tag:
                    del self.stack[index:]
                    break

    parser = ParentParser()
    parser.feed(_index())
    for identifier in ("loginModal", "taskPickerModal", "taskResultModal"):
        assert parser.parents[identifier] == ["html#", "body#"]
        assert identifier in parser.ids
    assert "loginError" in parser.ids


def test_task_add_button_is_not_swallowed_by_connection_suppression() -> None:
    js = APP_JS.read_text(encoding="utf-8")
    start = js.index("function onEditorClick(event)")
    end = js.index("\nfunction ", start + 10)
    editor = js[start:end]
    assert editor.index('data-canvas-add') < editor.index("state.tasks.suppressClick")
    assert 'if (event.target.closest("#taskCanvas")) return;' in editor
    assert "const rootAddBlocked = draft.kind === \"event\"" in js
    assert 'disabled title="Een gebeurtenis heeft al een Als-kaart' in js


def test_saldering_controls_are_removed_and_supplier_correction_remains() -> None:
    html = _index()
    js = APP_JS.read_text(encoding="utf-8")

    assert 'data-config="tariffs.saldering_enabled"' not in html
    assert 'data-config="tariffs.saldering_applies_dynamic"' not in html
    assert "Salderingsregeling toepassen" not in html
    assert "Dynamische saldering" not in html
    assert "Terugleveren en correctie" in html
    assert 'data-config="tariffs.tax_correction"' in html
    assert "Leverancierscorrectie batterij" in html
    assert 'data-config="tariffs.enforce_export_minimum"' in html

    assert "saldering_enabled" not in js
    assert "saldering_applies_dynamic" not in js
    assert 'saldering: "saldering"' not in js
