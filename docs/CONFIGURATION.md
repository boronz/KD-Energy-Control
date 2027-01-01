# Configuratie

De configuratie staat in `/data/config.json` (Docker: `./data/config.json`) en is via de
webinterface onder **Instellingen** te wijzigen. De configuratie wordt bij elke wijziging
gevalideerd met Pydantic. Adapter- en assetwijzigingen worden **live herladen**; een
herstart is alleen nodig na een volledige back-up/restore. Tarief-, strategie- en
optimizerwijzigingen werken direct.

Deze pagina is de volledige referentie. Voor de gebruikerskant zie
[README.md](../README.md); voor de status en beperkingen
[STATUS.md](STATUS.md).

## Omgevingsvariabelen

| Variabele | Standaard | Betekenis |
|---|---|---|
| `HEMS_DATA_DIR` | `./data` (image: `/data`) | Config, database, logs, exports. |
| `HEMS_DATABASE_URL` | `sqlite:///<data>/hems.db` | SQLite of `postgresql://...`. |
| `HEMS_HOST` / `HEMS_PORT` | `0.0.0.0` / `8099` | Webinterface. |
| `HEMS_AUTH_TOKEN` | leeg | Beheerderscode. Leeg betekent: iedereen is beheerder. Gevuld: lezen is open (beheerder-endpoints uitgezonderd), schrijven vereist de beheerder. |
| `HEMS_SAFE_MODE` | `false` | Alleen lezen: blokkeert alle schrijfcommando's. |
| `HEMS_DEV_API` | `false` | Tijdelijke read-only dev-API met OpenAPI; vereist `HEMS_AUTH_TOKEN`. Zie [DEV_API.md](DEV_API.md). |
| `HEMS_DIRECT_API` | `false` | Publiceert de directe HA-App-poort 8098; standaard geblokkeerd. |
| `HEMS_TRUST_INGRESS` | `true` | Vertrouw HA Ingress-headers. |
| `HEMS_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`. |
| `HEMS_DEMO` | leeg | Alleen voor tests: forceer simulator aan/uit. Productie start zonder simulator. |
| `HEMS_CONFIG_FILE` | `<data>/config.json` | Optioneel alternatief configuratiepad. |
| `HEMS_OPTIONS_FILE` | leeg (HA App: `/data/options.json`) | HA App-opties. |
| `HEMS_WEB_DIR` | `web/` | Optionele map met de statische webinterface. |

## Home Assistant App-opties

De Supervisor schrijft de opties naar `/data/options.json`. De vijf opties worden bij
elke start toegepast; de inhoudelijke configuratie is daarna leidend via
`config.json`.

| Optie | Betekenis |
|---|---|
| `log_level` | `debug`, `info`, `warning` of `error`. |
| `safe_mode` | Blokkeert schrijfacties naar apparaten. |
| `admin_password` | Beheerderscode; leeg betekent open. |
| `dev_api` | Read-only dev-API; vereist `admin_password`. |
| `direct_api` | Directe poort 8098; standaard geblokkeerd. |

De App ondersteunt géén `grid_operator`, `fuse_a`, `battery_*`, `ev_*`, `pv_*`,
`latitude`/`longitude` of `dry_run` als Supervisor-optie. Die waarden stel je in via de
webinterface of `config.json`.

## Structuur

```json
{
  "version": 1,
  "setup_completed": true,
  "site": {},
  "grid": {},
  "safety": {},
  "tariffs": {},
  "battery": {},
  "ev": {},
  "heat_pump": {},
  "optimizer": {},
  "forecast": {},
  "tasks": {},
  "ledger": {},
  "compensation": {},
  "ere": {},
  "home_assistant": {},
  "mqtt": {},
  "ui": {},
  "adapters": [],
  "assets": []
}
```

Onbekende velden zijn **niet** toegestaan (`extra="forbid"`). Een configuratie van een
andere branch of met een typefout kan dus een validatiefout geven. Alleen de expliciet
gedocumenteerde vervallen velden worden bij het laden verwijderd.

`setup_completed` blijft `false` tot de prijsbron-wizard is afgerond; zolang dat
zo is maakt de planner geen plan. `features.tasks` schakelt de takenlaag in.
`version` is het schema-versienummer en wordt bij de standaardconfiguratie op
`1` gezet.

## Woning en net

```json
{
  "site": {
    "name": "Mijn woning",
    "timezone": "Europe/Amsterdam",
    "postcode": "",
    "country": "NL",
    "latitude": 52.37,
    "longitude": 4.89
  },
  "grid": {
    "operator": "liander",
    "phases": 3,
    "fuse_a": 25,
    "voltage_v": 230,
    "plan_limit_a": null,
    "protection_curve": "B",
    "ambient_c": 25,
    "max_import_w": null,
    "max_export_w": null,
    "heavy_connection": false
  }
}
```

| Veld | Betekenis |
|---|---|
| `site.name` | Naam op het dashboard. |
| `site.timezone` | Lokale tijdzone voor kalenderdagen en grafieken. |
| `site.postcode` / `country` | Optioneel; niet gebruikt voor de planner. |
| `site.latitude` / `longitude` | Locatie voor de optionele forecast. |
| `grid.operator` | `liander`, `enexis`, `stedin` of `custom`. Bepaalt het capaciteitstarief. |
| `grid.phases` | Aantal fasen (1 of 3). |
| `grid.fuse_a` | Hoofdzekering per fase, 5–200 A. |
| `grid.voltage_v` | Fasespanning, normaal 230 V. |
| `grid.plan_limit_a` | Planningslimiet per fase. `null` = `fuse_a − 1 A`. |
| `grid.protection_curve` | `B`, `C`, `D` (automaat) of `gG` (hoofdzekering). |
| `grid.ambient_c` | Statische meterkasttemperatuur voor thermische derating, 0–60 °C. |
| `grid.max_import_w` / `max_export_w` | Optionele extra netlimiet in watt. |
| `grid.heavy_connection` | Gebruikt zwaar capaciteitstarief. |
| `grid.connection` | **Gereserveerd compatibiliteitsveld.** Wordt niet gebruikt; de UI leidt de aansluiting af uit fasen en zekering. |
| `grid.safety_margin_a` | **Verouderd.** Wordt alleen nog gebruikt voor de veiligheids-/zero-exportgrens, niet voor de planner. Gebruik `plan_limit_a`. |

De DLB-drempels staan onder `safety`, niet onder `grid`. Standaard:

- `safety.dlb_start_a` = `fuse_a + 0,5 A` (25,5 A bij 3×25 A);
- `safety.emergency_cutoff_a` = `fuse_a + 2 A` (27 A bij 3×25 A);
- herstel start onder `emergency_cutoff_a − emergency_release_margin_a` (26 A).

## Veiligheid

```json
{
  "safety": {
    "interval_s": 1.0,
    "deadman_timeout_s": 300,
    "write_throttle_s": 30.0,
    "ev_reduction_step_a": 1.0,
    "ev_throttle_grace_s": 8.0,
    "ev_feedback_settle_s": 5.0,
    "dlb_overload_delay_s": 5.0,
    "dlb_emergency_extra_a": 5.0,
    "dlb_overload_max_s": 30.0,
    "dlb_recovery_s": 30.0,
    "dlb_start_a": null,
    "emergency_cutoff_a": null,
    "emergency_release_margin_a": 1.0,
    "emergency_release_s": 30.0,
    "recovery_backoff_max_s": 300.0,
    "recovery_loads_stable_s": 60.0,
    "recovery_ev_min_s": 60.0,
    "recovery_ev_step_a": 1.0,
    "recovery_ev_step_s": 5.0,
    "watchdog_enabled": true
  }
}
```

| Veld | Betekenis |
|---|---|
| `interval_s` | Cyclus van de veiligheidslus, 0,5–30 s. |
| `deadman_timeout_s` | Maximale tijd zonder besturingscyclus voordat de dead-man ingrijpt. |
| `write_throttle_s` | Minimale tijd tussen normale schrijfacties. |
| `ev_reduction_step_a` | Maximale stap waarmee de EV-stroom per ronde wordt verlaagd. |
| `ev_throttle_grace_s` | Grace-tijd voordat de EV naar 0 A gaat. |
| `ev_feedback_settle_s` | Wachttijd op meetfeedback na een EV-commando. |
| `dlb_overload_delay_s` | Bevestigingstijd voordat de DLB bijstuurt. |
| `dlb_emergency_extra_a` | Extra overschrijding waarbij de DLB direct ingrijpt. |
| `dlb_overload_max_s` | Maximale wachttijd bij aanhoudende overbelasting. |
| `dlb_recovery_s` | Minimale hersteltijd voordat de DLB terugschaalt. |
| `dlb_start_a` | Gemeten fasecurrent waarop de DLB start. `null` = `fuse_a + 0,5 A`. |
| `emergency_cutoff_a` | Gemeten fasecurrent voor noodafschakeling. `null` = `fuse_a + 2 A`. |
| `emergency_release_margin_a` | Marge onder de cutoff voordat herstel begint. |
| `emergency_release_s` | Wachttijd onder de release-drempel; verdubbelt na een nieuwe noodafschakeling. |
| `recovery_backoff_max_s` | Maximale verdubbeling van de herstelwachttijd. |
| `recovery_loads_stable_s` | Niet meer gebruikt sinds 1.171.0 (DLB schakelt geen warmtepomp/stekkers meer); blijft voor compatibiliteit in de configuratie. |
| `recovery_ev_min_s` | Stabiliteitstijd voor de EV op minimumstroom. |
| `recovery_ev_step_a` / `recovery_ev_step_s` | Ramp van de EV na herstel. |
| `watchdog_enabled` | Schakelt de bewaking van de veiligheidslus in. |

De oude velden `fuse_margin_a`, `dlb_enabled`, `emergency_margin_a` en
`max_ev_pause_s` worden bij het laden verwijderd. De DLB-velden hierboven zijn
nog actief; ze zijn niet “vervallen”.

## Contract en tarief

| Veld | Betekenis |
|---|---|
| `contract_type` | `dynamic_quarter`, `dynamic_hour` of `fixed`. |
| `supplier` | Weergavenaam van de leverancier. |
| `price_source` | `epexprijzen` of `manual`. |
| `epexprijzen_api_url` | Basis-URL van de open API (standaard `https://epexprijzen.nl/api/v1`). |
| `epexprijzen_provider` | Leveranciersslug, bijvoorbeeld `energyzero`, `zonneplan`, `frank-energie`, `tibber`. |
| `tax_year` | `2026`, `2027` of `null` (automatisch per lokale datum). |
| `supplier_markup_eur_kwh` | Inkoopopslag excl. btw; niet opgeteld bij epexprijzen. |
| `purchase_fee_eur_kwh` | Extra inkoopkosten excl. btw; niet gebruikt bij epexprijzen. |
| `export_fee_eur_kwh` | Vaste terugleververgoeding (excl. btw). |
| `export_fee_pct_of_supply` | Optioneel percentage van het kale leveringstarief. |
| `export_fee_min_pct_of_supply` | Wettelijke minimumondergrens (standaard 0,5). |
| `teruglever_kosten_eur_kwh` | Kosten die van de terugleververgoeding afgaan. |
| `fixed_import_eur_kwh` / `fixed_export_eur_kwh` | All-in tarieven bij handmatig/vast. |
| `standing_charge_eur_day` | Optionele vaste dagvergoeding. |
| `enforce_export_minimum` | Wettelijke minimumondergrens ook op dynamische contracten toepassen. |
| `tax_correction` | Leverancierscorrectie: `none`, `supplier` of `unknown`; alleen `supplier` staat batterij-export toe wanneer netladen aanstaat. |
| `energy_tax_override_eur_kwh_incl_vat` | Optionele override van de energiebelasting. |
| `vat_override_pct` | Optionele override van het btw-percentage. |

De salderingsregeling is per 1 januari 2027 vervallen. Oude configuraties met
`saldering_enabled`, `saldering_remaining_kwh` of `saldering_applies_dynamic`
worden bij het laden gemigreerd; die velden worden verwijderd. De
leverancierscorrectie (`tax_correction`) en de wettelijke minimumondergrens
(`enforce_export_minimum`) blijven actief.

Bij `price_source: epexprijzen` is de API-prijs **all-in**. De motor splitst die voor
weergave in markt, leveranciersopslag, energiebelasting en btw. Bij `manual` zijn
`fixed_import_eur_kwh` en `fixed_export_eur_kwh` de volledige consumentenprijzen.

Een oude configuratie met `price_source: energyzero` of `entsoe` wordt bij het laden
gemigreerd naar `epexprijzen` en `setup_completed` blijft `false`, zodat de wizard
opnieuw moet worden bevestigd.

## Batterij

```json
{
  "battery": {
    "enabled": true,
    "asset_id": "battery",
    "asset_ids": ["battery", "battery_2"],
    "capacity_kwh": 10.24,
    "max_charge_w": 5000,
    "max_discharge_w": 5000,
    "efficiency": 0.95,
    "charge_efficiency": null,
    "discharge_efficiency": null,
    "terminal_value_eur_kwh": null,
    "min_soc_pct": 5,
    "max_soc_pct": 100,
    "reserve_soc_pct": 10,
    "degradation_cost_eur_kwh": 0.02,
    "allow_export": true,
    "local_self_consumption": false,
    "grid_control": "hems",
    "on_control_loss": "idle",
    "allow_grid_charge": false,
    "grid_charge_tax_ack": false,
    "deye_self_consumption_ack": false,
    "calibration_enabled": true,
    "calibration_interval_days": 30,
    "calibration_hold_h": 2.0,
    "calibration_day": -1,
    "temp_warn_low_c": 5.0,
    "temp_charge_block_low_c": 0.0,
    "temp_warn_high_c": 45.0,
    "temp_charge_block_high_c": 50.0,
    "dynamic_target": false,
    "target_window_h": 4.0,
    "target_margin_pct": 15.0,
    "target_include_ev": false,
    "max_charge_price_eur_kwh": 0.0,
    "zero_export_enabled": false,
    "zero_export_per_phase": false,
    "zero_export_deadband_w": 40.0,
    "zero_export_interval_s": 3.0,
    "zero_export_gain": 0.8
  }
}
```

| Veld | Betekenis |
|---|---|
| `enabled` | Accu meenemen in de planning. |
| `asset_id` | Primaire batterij-asset. |
| `asset_ids` | Alle assets die samen één logische batterij vormen. Leeg = alle batterij-assets. |
| `capacity_kwh`, `max_charge_w`, `max_discharge_w` | Specificaties; de planner en veiligheidslaag klemmen hierop. |
| `efficiency` | Round-triprendement; zonder aparte waarden geldt `sqrt(efficiency)`. |
| `charge_efficiency` / `discharge_efficiency` | Optionele aparte rendementen. |
| `terminal_value_eur_kwh` | Waarde van resterende accu-energie aan de horizon. Leeg = automatisch uit de laatste prijzen. |
| `min_soc_pct` / `max_soc_pct` / `reserve_soc_pct` | SOC-grenzen en reserve. |
| `degradation_cost_eur_kwh` | Kosten per ontladen kWh. |
| `allow_export` | Of de accu mag terugleveren. |
| `local_self_consumption` | Historisch: liet de omvormer lokaal CT regelen in zelfconsumptie. In 1.163.0 is zelfconsumptie altijd lokaal (omvormer leidend). |
| `grid_control` | `hems`, `marstek_ct` of `hybrid`. |
| `on_control_loss` | `idle`, `auto_ct` of `last_setpoint`. |
| `allow_grid_charge` / `grid_charge_tax_ack` | Netladen alleen als **beide** waar zijn. |
| `deye_self_consumption_ack` | Eenmalige bevestiging dat de Deye-omvormer zelf op zelfconsumptie staat (fallback wanneer de HEMS niet aanstuurt). |
| `calibration_enabled` / `calibration_interval_days` / `calibration_hold_h` | Periodieke LFP-kalibratie naar 100 % (top-balancing + SOC-ijking); na de hold wordt het surplus boven `max_soc_pct` ontladen. |
| `calibration_day` | `-1` = automatisch (goedkoopste weekdag uit de prijshistorie), `0`=maandag .. `6`=zondag. |
| `temp_warn_low_c` / `temp_charge_block_low_c` / `temp_warn_high_c` / `temp_charge_block_high_c` | Temperatuurgrenzen (°C) voor waarschuwing en laadblokkade. |
| `dynamic_target` | Kies per run een doel op basis van vermeden kosten; in zelfconsumptie altijd actief. |
| `target_window_h`, `target_margin_pct`, `target_include_ev` | Instellingen voor het dynamische doel. |
| `max_charge_price_eur_kwh` | Maximale netlaadprijs; 0 = geen grens. |
| `zero_export_enabled` | Schakelt de generieke zero-exportregeling in. |
| `zero_export_per_phase` | Regel per fase in plaats van op het totaal. |
| `zero_export_deadband_w`, `zero_export_interval_s`, `zero_export_gain` | Regelkarakteristiek. |

Tijdens een kalibratiedag laadt de planner naar 100 %, houdt de accu
`calibration_hold_h` vast en ontlaadt daarna het surplus boven het normale
`max_soc_pct` (bijvoorbeeld 100 % → 90 %). De ontlading gebeurt binnen de
berekende ontlaadgrace (bij 10 kW ontlaadvermogen meestal 1–2 kwartieren).
Alleen als terugleveren of ontladen niet mogelijk is, blijft het plan
haalbaar met een zachte overschrijding; het surplus wordt dan via eigen
verbruik afgebouwd.

In de modus **zelfconsumptie** (1.163.0) is de omvormer leidend: de accu staat
standaard op `self_consumption` (lokale CT-loop) en de HEMS ontlaadt niet via
setpoints. De enige HEMS-actie is netladen op de goedkoopste toegestane momenten
wanneer de voorspelde zon tekortschiet (het dynamische laaddoel is dan altijd
actief, ongeacht `dynamic_target`). Zonder `zero_export_enabled` regelt de HEMS
geen eigen zero-export; dat is bewust de taak van de omvormer.

## EV en auto's

Auto-specifieke instellingen staan in `ev.vehicles` (beheer via **Instellingen →
Auto's**), met `ev.active_vehicle` als actief profiel.

| Veld | Betekenis |
|---|---|
| `ev.enabled` | EV-laag actief. |
| `ev.asset_id` | Primaire EV-asset. |
| `ev.min_current_a` / `max_current_a` | Fysieke laadgrenzen; minimum is doorgaans 6 A. |
| `ev.phases` | 1 of 3 (handmatige/fallback-fase). |
| `ev.phase` | Aansluitfase bij een 1-fase lader: 0 (onbekend), 1, 2 of 3. |
| `ev.voltage_v` | Fasespanning. |
| `ev.mode` | `off`, `pv`, `min_pv`, `fast` of `smart` (standaard `smart`). |
| `ev.pv_priority` | `ev_first` of `battery_first`. |
| `ev.session_merge_gap_s` | Korte laadpauzes binnen deze tijd worden aan dezelfde sessie gekoppeld. |
| `ev.control_interval_s` | Regellus, 2–60 s; standaard 5. |
| `ev.enable_delay_s` / `disable_delay_s` | PV-hysterese: 60 s aan, 180 s uit. |
| `ev.switch_phases` | Automatisch 1/3-fase wisselen in `pv` en `min_pv`; standaard uit. |
| `ev.soc_source` | `charger` of `home_assistant`. |
| `ev.soc_entity`, `range_entity`, `target_soc_entity` | HA-entiteiten voor de actieve auto. |
| `ev.soc_refresh_s` / `soc_max_age_s` | Verversinterval en maximale leeftijd. |
| `ev.vehicles` / `active_vehicle` | Autoprofielen en actieve auto. |

Een `VehicleProfile` heeft `id`, `name`, `capacity_kwh`, `target_soc_pct`,
`minimum_soc_pct`, `soc_source`, `soc_entity`, `range_entity`,
`target_soc_entity`, `plug_entity`, `schedule` (per dag `HH:MM`) en
`deadline_hard`.

De oude velden `battery_capacity_kwh`, `target_soc_pct`, `departure_time`,
`deadline_hard`, `vehicle` en `soc_*` zijn **legacy**: bij een configuratie zonder
`vehicles` wordt daaruit automatisch één profiel gemaakt.

### Modi

| Modus | Gedrag |
|---|---|
| `off` | HEMS stopt de laadsessie (0 A). |
| `pv` | Alleen laden op PV-overschot, met hysterese. |
| `min_pv` | Altijd minimaal de minimumstroom (net toegestaan), aangevuld met PV. |
| `smart` | De planner bepaalt het laadblok en de stroom per kwartier. |
| `fast` | HEMS maakt altijd de maximale laadstroom beschikbaar; auto/Tibber bepaalt start/stop. |

In `auth_required` blijft de modus leidend: `fast` biedt maximum, `smart` de
geplande stroom zodra er een laadblok is, `pv` bij voldoende overschot en
`min_pv` altijd minimum. Zo start een sessie na een 0 A-stop opnieuw.

Fasewisselen staat standaard uit en is via een selectievakje op de laadpagina aan
te zetten. De volgorde is die van EVCC: eerst naar minimumstroom, dan direct
wisselen terwijl de sessie doorloopt, gevolgd door een meet-guard van 60 s.
Kan de laadpaal niet wisselen, dan volgt 10 minuten backoff.

Deze versie ondersteunt **één actief EV-laadpunt en één actieve auto**. Meerdere
gelijk­tijdig ingeschakelde EV-assets worden bij het laden geweigerd.

## Warmtepomp

`heat_pump.enabled`, `asset_id`, `max_power_w`, `min_power_w`, `min_run_slots`,
`min_off_slots`, `buffer_volume_l`, `building_thermal_capacity_kwh_per_k`,
`building_heat_loss_w_per_k`, `cop`, `sg_ready_enabled`, `comfort_band_c`.

`enabled` betekent "de optimizer mag deze pomp plannen". Dat kan alleen als het
asset `SET_ON_OFF` of `SG_READY` als capability heeft. Een alleen-lezen
koppeling (zoals Weheat) levert wel een `ThermalState` en dashboardwaarden,
maar krijgt geen plan en geen dead-man-commando. Zolang de pomp niet
bestuurbaar is, telt haar gemeten verbruik mee in de baseload.

De modellering dekt ruimteverwarming; tapwater wordt niet onderbroken.

## Optimizer

| Veld | Betekenis |
|---|---|
| `interval_s` | MPC-cyclus, 60–3600 s; standaard 900. |
| `strategy` | `cost_minimization`, `self_consumption` of `off`. |
| `time_limit_s` | Solver-tijdslimiet. |
| `mip_gap` | Toegestane relatieve MIP-gap. |
| `use_milp` | `false` forceert de heuristiek. |
| `use_learned_pv_profile` | Gebruik het geleerde PV-profiel; standaard uit. |
| `self_consumption_weight_eur_kwh` | Extra waarde voor eigen verbruik. |
| `prefer_full_power` | Laad de EV bij voorkeur in volledige blokken; standaard aan. De accu laadt altijd op het optimale vermogen. |
| `full_power_penalty_eur_kwh` | Boete op EV-deelbelasting. |
| `soft_constraint_penalty_eur_kwh` | Boete voor zachte comfort-/EV-tekorten. |
| `allow_curtailment` | PV-curtailment toestaan. |
| `dry_run` | Alleen plannen, niet schakelen. **Alleen via config.json/API.** |

`dry_run` is uit de webinterface gehaald. Het blijft beschikbaar voor ontwikkeling en
diagnose; gebruik het niet als normale bedrijfsinstelling.

## Voorspelling

De forecastlaag is optioneel en standaard uit.

| Veld | Betekenis |
|---|---|
| `enabled` | Forecastlaag aan/uit. |
| `provider` | Alleen `open_meteo`. |
| `use_home_assistant_location` | Gebruik de HA-locatie als handmatige coördinaten ontbreken. |
| `pv_kwp` | Totaal PV-vermogen; 0 = geen PV-forecast. |
| `pv_tilt_deg` | Hellingshoek. |
| `pv_azimuth_deg` | Azimut volgens Open-Meteo: noord=0, oost=90, zuid=180, west=270. |
| `system_loss_pct` | Systeemverlies. |
| `temperature_coefficient_pct_per_c` | Temperatuurcoëfficiënt van de panelen. |
| `refresh_interval_s` | Minimale leeftijd voordat opnieuw wordt opgehaald. |
| `stale_after_s` | Maximale leeftijd waarna de cache niet meer wordt gebruikt. |
| `timeout_s` | HTTP-time-out. |
| `use_pv`, `use_temperature` | Afzonderlijk de PV- of temperatuurforecast gebruiken. |

Zonder forecast gebruikt de planner de actuele meting, het geleerde PV-profiel,
de gemeten PV-vorm van gisteren (persistence) of 0 W. De forecast staat nooit
in de veiligheidslus en kan de runtime niet blokkeren.

## Taken

De takenfunctie staat achter `features.tasks` en is standaard uit. Zie
[TASKS.md](TASKS.md) en [ADR-004](adr/ADR-004-tasks.md).

| Veld | Betekenis |
|---|---|
| `features.tasks` | Zet de takenfunctie aan. |
| `tasks.interval_s` | Evaluatieronde, 1–300 s; standaard 5. |
| `tasks.max_tasks` | Maximaal aantal taken, 1–200; standaard 25. |
| `tasks.items` | Lijst met taken. |

Een taak heeft `id`, `name`, `description`, `kind` (`policy` of `event`),
`enabled`, `priority` (0–100), `run_without_planner`, `cooldown_s` (0–3600),
`nodes` en `edges`. Een knoop heeft `id`, `type`, `args`, `x`/`y` en — alleen
bij voorwaarden — `for_s` en `negate`. Een verbinding heeft `source`, `port`
(`next`, `true`, `false` of `error`) en `target`.

Oude configuraties met `triggers`, `conditions` en `actions` worden bij het laden
automatisch als lineaire graaf ingelezen. Een ongeldige taak blokkeert de runtime
niet; hij wordt overgeslagen en gemeld.

## Grootboek

| Veld | Betekenis |
|---|---|
| `ledger.retention_days` | Bewaartermijn, standaard 3650. |
| `ledger.allocation_rule` | `proportional` of `priority`. |
| `ledger.pv_marginal_cost_eur_kwh` | Toegerekende marginale kosten voor zon. |
| `ledger.fixed_cost_per_kwh` | Optionele vaste kosten per kWh. |
| `ledger.sample_interval_s` | Interval voor ruwe samples. |

Waardering van de toerekening: netstroom tegen de actuele inkoopprijs, zon
tegen `pv_marginal_cost_eur_kwh` en **accu-energie tegen de vermeden kosten**
(de inkoopprijs die het net zou hebben gekost op het gebruiksmoment). Het
systeemsaldo (`system_eur` in de samenvatting) sluit de toerekening op de
meterrekening: accu-inkoop, round-tripverliezen en het accu-voordeel; negatief
is een voordeel. De EV-declaratie gebruikt voor de integrale kostprijs de
werkelijke inkoopprijs van de accu-inhoud (fiscaal vereist), niet de vermeden
kosten.

## Laadvergoeding

| Veld | Betekenis |
|---|---|
| `compensation.enabled` | Laadvergoeding actief. |
| `compensation.mode` | `fixed` of `dynamic`. |
| `compensation.rate_eur_kwh` | Vast tarief. |
| `compensation.dynamic_surcharge_eur_kwh` / `_pct` | Dynamische toeslag. |
| `compensation.dynamic_interval` | `quarter` of `hour`. |
| `compensation.backup_rate_eur_kwh` | Terugvaltarief. |
| `compensation.require_mid_meter` | Alleen vergoeden met MID-meter. |

## ERE / Joulo

`ere.active`, `ere.provider`, `ere.api_token`, `ere.base_url`, `ere.price_url`
en `ere.refresh_interval_s`. De persoonlijke token wordt in de configuratie
opgeslagen maar door `GET /api/config` geredigeerd als `ere.api_token = ""`
met `ere.api_token_set`. Een lege token bij opslaan behoudt de bestaande token.

## Home Assistant

| Veld | Betekenis |
|---|---|
| `home_assistant.url` | Basis-URL van Home Assistant. |
| `home_assistant.token` | Langlevend toegangstoken. |
| `home_assistant.verify_tls` | TLS-certificaat valideren. |

Deze gedeelde verbinding wordt gebruikt voor de auto-SoC, de entiteitpicker, de
Weheat-koppeling en nieuwe universele HA-apparaten.

## MQTT

| Veld | Betekenis |
|---|---|
| `mqtt.enabled` | MQTT-export aan/uit. |
| `mqtt.host` / `port` | Broker, standaard `core-mosquitto:1883`. |
| `mqtt.username` / `password` | Optionele authenticatie. |
| `mqtt.tls` / `tls_insecure` | TLS en certificaatcontrole. |
| `mqtt.topic_prefix` | Standaard `kden`. |
| `mqtt.discovery_prefix` | Standaard `homeassistant`. |
| `mqtt.interval_s` | Publicatie-interval, 2–300 s. |
| `mqtt.device_name` | Naam in Home Assistant Discovery. |

## UI

| Veld | Betekenis |
|---|---|
| `ui.language` | Momenteel alleen `nl`. |
| `ui.theme` | **Gereserveerd.** De webinterface heeft geen themakeuze meer. |
| `ui.show_demo_banner` | Toon de demo-banner. |

## Adapters en assets

Elke adapter heeft `id`, `type`, `enabled` en `options`. Assets verwijzen met
`adapter` naar die id en hebben `id`, `name`, `kind`, `capabilities`, `limits`,
optioneel `phase` en `priority`.

De pluginlijst, configuratievoorbeelden en per-merk beperkingen staan in
[PLUGINS.md](PLUGINS.md). Oude adaptertypen `ha_bridge`, `weheat` en `ha_entity`
worden bij het laden gemigreerd naar de gedeelde HA-verbinding; OCPP-adapters
worden verwijderd.

## Configuratie valideren

De API retourneert bij een fout een `422` met Pydantic-details. Veelvoorkomende fouten:

- een asset verwijst naar een niet-bestaande adapter-id;
- dubbele asset- of adapter-id;
- een hoofdzekering buiten 5–200 A;
- een vertrektijd die niet `HH:MM` is;
- een onbekende netbeheerder;
- een `plan_limit_a` buiten 1–`fuse_a`;
- een onbekend veld.

Na opslaan van adapterwijzigingen herlaadt de runtime de adapters live. Alleen een
volledige back-up/restore vraagt een herstart.

## Migraties

Bij het laden worden de volgende oude structuren aangepast:

- `ere`-laadvergoedingsvelden naar `compensation`;
- verwijderde plannerstrategieën naar `cost_minimization` of `self_consumption`;
- oude HA/Weheat/entity-adapters naar de gedeelde HA-verbinding;
- OCPP-adapters en bijbehorende assets verwijderd;
- simulator-adapters en placeholders uit productieconfiguraties verwijderd;
- oude EnergyZero/ENTSO-E-prijsbronnen naar epexprijzen;
- oude EV-kolomconfiguratie naar een lineaire taakgraaf.

Een migratie blokkeert de start niet. Een echt onbekend veld of een ongeldige
waarde geeft wel een validatiefout; maak in dat geval een back-up en corrigeer
de configuratie.
