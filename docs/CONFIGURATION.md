# Configuratie

De configuratie staat in `/data/config.json` (Docker: `./data/config.json`) en is via de
webinterface onder **Instellingen** te wijzigen. De configuratie wordt bij elke wijziging
gevalideerd met Pydantic. Adapter- of assetwijzigingen vragen een herstart; tarief-,
strategie- en optimizerwijzigingen werken direct.

Vervallen velden worden bij het laden genegeerd, zodat een oudere configuratie
of een back-up van een andere branch de start niet blokkeert. De
full-power-velden `optimizer.prefer_full_power` en
`optimizer.full_power_penalty_eur_kwh` horen bij deze release en worden
gewoon ondersteund.

Omgevingsvariabelen (prefix `HEMS_`):

| Variabele | Standaard | Betekenis |
|---|---|---|
| `HEMS_DATA_DIR` | `./data` (image: `/data`) | Config, database, logs, exports. |
| `HEMS_DATABASE_URL` | `sqlite:///<data>/hems.db` | SQLite of `postgresql://...`. |
| `HEMS_HOST` / `HEMS_PORT` | `0.0.0.0` / `8099` | Webinterface. |
| `HEMS_AUTH_TOKEN` | leeg | Beheerderscode; zonder login is de app alleen-lezen. |
| `HEMS_SAFE_MODE` | `false` | Alleen lezen: blokkeert alle schrijfcommando's. |
| `HEMS_DEV_API` | `false` | Tijdelijke read-only dev-API met OpenAPI; vereist `HEMS_AUTH_TOKEN`. Zie [DEV_API.md](DEV_API.md). |

| `HEMS_TRUST_INGRESS` | `true` | Vertrouw HA Ingress-headers. |
| `HEMS_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`. |
| `HEMS_DEMO` | leeg | Alleen voor tests: forceer simulator aan/uit. Productie start zonder simulator. |
| `HEMS_OPTIONS_FILE` | leeg (HA App: `/data/options.json`) | HA App-opties; alleen bij de eerste installatie toegepast. |

In de Home Assistant App wordt de beheerderscode via de optie `admin_password`
gezet. Zonder code is iedereen beheerder (legacy); met code kunnen gebruikers
lezen en alleen de beheerder wijzigen.

## Woning en net

```json
{
  "site": {"name": "Mijn woning", "timezone": "Europe/Amsterdam"},
  "grid": {
    "operator": "liander",
    "connection": "3x25",
    "phases": 3,
    "fuse_a": 25,
    "voltage_v": 230,
    "safety_margin_a": 1.0,
    "max_import_w": null,
    "max_export_w": null
  }
}
```

De planner plant standaard tot `grid.plan_limit_a` (`fuse_a − 1 A`, dus 24 A per
fase bij 3×25 A). De veiligheidslus gebruikt twee drempels op de **gemeten**
fasecurrent:

- `safety.dlb_start_a` (standaard `fuse_a + 0,5 A` = 25,5 A): hier begint de
  DLB bij te sturen — eerst de EV, daarna slimme stekkers/warmtepomp, daarna de
  batterij.
- `safety.emergency_cutoff_a` (standaard `fuse_a + 2 A` = 27 A):
  **noodafschakeling**. Alle aanstuurbare verbruikers gaan naar 0: EV 0 A,
  slimme stekkers en warmtepomp uit, accu-laden 0 W. Een accu die ontlaadt of
  teruglevert blijft ongemoeid (die verlaagt de netstroom juist).

Na een noodafschakeling start het herstel pas onder
`emergency_cutoff_a − emergency_release_margin_a` (standaard 26 A) gedurende
`emergency_release_s` (30 s; verdubbelt na elke nieuwe noodafschakeling tot
`recovery_backoff_max_s`). Daarna komen **eerst de warmtepomp en slimme
stekkers** terug; na `recovery_loads_stable_s` (60 s) gaat de **EV op
minimumstroom**, en na `recovery_ev_min_s` (60 s) rampt de EV met
`recovery_ev_step_a` per `recovery_ev_step_s` (standaard 1 A per 5 s) naar het
doel. De **batterij** volgt pas daarna de normale regeling. Een verouderde
CT-meting schakelt alle nieuwe ingrepen uit.

De oude velden `dlb_overload_delay_s`, `dlb_emergency_extra_a`,
`dlb_overload_max_s` en `dlb_recovery_s` zijn vervallen en worden niet meer
gebruikt.

## Eerste installatie: prijsbron-wizard

Bij een nieuwe installatie en na een update van een oude EnergyZero/ENTSO-E-configuratie
opent **Instellingen → Contract & tarief** met een wizard:

1. **Prijsbron** — `epexprijzen.nl` (dynamisch) of `manual` (vast).
2. **Leverancier** — bij epexprijzen.nl een van de 34 catalogusvermeldingen.
3. **Interval** — 15 minuten of 1 uur; de standaardkeuze volgt de leverancier.
4. **Controleren** — alle tariefvelden zijn vooraf ingevuld en blijven aanpasbaar.

De wizard zet `setup_completed` op `true` zodra je opslaat. Zolang dat niet is gebeurd,
maakt de optimizer geen plan en toont het dashboard een setup-melding. Een oude
configuratie met EnergyZero of ENTSO-E wordt gemigreerd naar de nieuwe structuur, maar
blijft `setup_completed: false` houden: je moet de bron dus expliciet bevestigen.

De catalogus is een momentopname van epexprijzen.nl (gecontroleerd 2026-11-28) met
leveranciersnaam, standaardinterval, vastrecht en de teruglevercomponent. De actuele
importprijs komt altijd live uit de API. Controleer de teruglever- en vastrechtvelden
tegen je eigen tariefkaart.

## Contract en tarief

| Veld | Betekenis |
|---|---|
| `contract_type` | `dynamic_quarter`, `dynamic_hour` (epexprijzen) of `fixed` (handmatig). |
| `price_source` | `epexprijzen` of `manual`. |
| `epexprijzen_provider` | Leveranciersslug voor epexprijzen.nl, bijvoorbeeld `energyzero`, `zonneplan`, `frank-energie`, `tibber`. |
| `epexprijzen_api_url` | Basis-URL van de open API (standaard `https://epexprijzen.nl/api/v1`). |
| `supplier_markup_eur_kwh` | Inkoopopslag excl. btw; wordt bij `epexprijzen` niet opgeteld omdat de API-opslag al in de all-in prijs zit. |
| `purchase_fee_eur_kwh` | Extra inkoopkosten excl. btw (niet gebruikt bij epexprijzen). |
| `export_fee_eur_kwh` | Vaste terugleververgoeding (excl. btw). |
| `export_fee_pct_of_supply` | Optioneel percentage van het kale leveringstarief. |
| `teruglever_kosten_eur_kwh` | Kosten die van de terugleververgoeding afgaan. |
| `fixed_import_eur_kwh` / `fixed_export_eur_kwh` | All-in tarieven bij handmatig/vast. |
| `tax_year` | `2026`, `2027` of `null` (automatisch per lokale datum). |
| `saldering_enabled` | Saldering toepassen tot 1 januari 2027 00:00 lokaal. |
| `enforce_export_minimum` | Wettelijke minimumondergrens toepassen, ook op dynamische contracten. Bij negatieve marktprijzen blijft het teken ongewijzigd. |
| `saldering_applies_dynamic` | Saldering ook op dynamische contracten toepassen. In 2026 is salderen jaarlijks; de app benadert dit per kwartier. Zet dit aan als je per saldo meer afneemt dan teruglevert; bij netto export kan de app de waarde overschatten. |
| `tax_correction` | `none`, `supplier` of `unknown`. Na de salderingsperiode schakelt de planner batterij-export uit zodra netladen aanstaat, tenzij `supplier` is gekozen. In 2026 blijft salderen leidend. |
| `standing_charge_eur_day` | Optionele vaste dagvergoeding. |

De motor kiest de belastingtabel per lokaal jaar. Een override voor energiebelasting en
btw is beschikbaar via `energy_tax_override_eur_kwh_incl_vat` en `vat_override_pct`.
De top-level instelling `setup_completed` blokkeert de optimizer tot de wizard is
afgerond.

### Deye (`deye`)

Eén adapter voor de 3-fase LV/HV-families. De plugin leest de identiteit en het
familieprofiel zelf; `profile` mag op `auto` blijven. Beide transporten worden
ondersteund.

```json
{
  "id": "deye_192_168_1_50",
  "type": "deye",
  "enabled": true,
  "options": {
    "host": "192.168.1.50",
    "transport": "modbus_tcp",
    "port": 502,
    "unit_id": 1,
    "profile": "auto",
    "ct_as_grid_meter": false,
    "battery_capacity_kwh": 10.0,
    "battery_max_charge_w": 5000,
    "battery_max_discharge_w": 5000,
    "battery_min_soc_pct": 10,
    "battery_max_soc_pct": 100,
    "battery_reserve_soc_pct": 10,
    "control_enabled": false,
    "interval_s": 5,
    "timeout_s": 5,
    "watchdog_s": 120
  }
}
```

| Optie | Betekenis |
|---|---|
| `transport` | `modbus_tcp` (RS485-gateway, 502) of `solarman_v5` (dongle, 8899). |
| `logger_serial` | Verplicht bij Solarman V5; staat op de dongle. |
| `profile` | `auto`, `deye_3ph_lv` of `deye_3ph_hv`. |
| `ct_as_grid_meter` | Alleen aanzetten als de CT op de hoofdvoeding zit. |
| `battery_*` | Verplicht voor besturing; gebruikt voor `AssetLimits` en alle clamps. |
| `control_enabled` | Standaard `false`. Vereist `Allow_Remote` in het omvormermenu. |
| `watchdog_s` | Remote-Mode-watchdog; standaard 120 s. |

De plugin schrijft geen TOU- of configuratieregisters. Netladen is opt-in via
`battery.allow_grid_charge` en `battery.grid_charge_tax_ack`; de omvormer moet
zelf netladen toestaan (register 130) en voldoende netlaadstroom (128) hebben.
Zie [`PLUGINS.md`](PLUGINS.md) voor de transport- en WiFi-loggerkeuze.

### Marstek-adapter

```json
{
  "id": "marstek_192_168_1_60",
  "type": "marstek",
  "enabled": true,
  "options": {
    "transport": "openapi",
    "host": "192.168.1.60",
    "port": 30000,
    "phase": 1,
    "control_enabled": true,
    "grid_control": "hems",
    "on_control_loss": "idle",
    "battery_capacity_kwh": 5.12,
    "battery_max_charge_w": 2500,
    "battery_max_discharge_w": 2500,
    "battery_min_soc_pct": 10,
    "battery_max_soc_pct": 100,
    "battery_reserve_soc_pct": 10,
    "poll_interval_s": 15,
    "request_gap_s": 2.5
  }
}
```

| Optie | Betekenis |
|---|---|
| `transport` | `openapi` (UDP 30000, aanbevolen), `modbus_tcp` (502) of `modbus_rtu` (RS-485). |
| `phase` | Fase waarop deze enkelfase-unit is aangesloten: 1, 2 of 3. |
| `control_enabled` | Schakelt `SET_POWER` in; standaard aan. |
| `grid_control` | `hems`, `marstek_ct` of `hybrid`. |
| `on_control_loss` | `idle`, `auto_ct` of `last_setpoint`. |
| `battery_*` | Specificaties; leeg laten betekent: modeldefault en gemeten grens. |
| `poll_interval_s` | Pollinterval; standaard 15 s (Open API) of 5 s (Modbus). |
| `request_gap_s` | Stilte tussen Open API-requests; standaard 2,5 s. |

Eén adapter beheert één unit. Voeg elke unit apart toe en geef de juiste fase op.
Zie [`hems/plugins/marstek/README.md`](../hems/plugins/marstek/README.md).

### Apparaatplugins

Adaptertypen worden niet meer centraal in de configuratie geregistreerd. Zie
[`PLUGINS.md`](PLUGINS.md) voor de pluginlijst, discovery en het toevoegen of
verwijderen van een plugin. De HomeWizard P1-adapter gebruikt
`type: homewizard_p1` met `host`, `port`, `serial`, `token` en optioneel
`tls_hostname`.

### epexprijzen.nl als prijsbron

`price_source: epexprijzen` gebruikt de open API
`https://epexprijzen.nl/api/v1/prices/{leverancier}/quarterly` (of `/hourly`). De API
levert een **all-in consumentenprijs** inclusief btw, energiebelasting en
leveranciersopslag, plus de gebruikte `energy_tax` en `provider_charge`. De tariefmotor
neemt de all-in prijs één op één over en splitst haar voor de weergave weer uit. Daardoor
worden belasting en opslag niet dubbel opgeteld. De geconfigureerde
`supplier_markup_eur_kwh` en `purchase_fee_eur_kwh` worden bij deze bron niet toegepast;
de leveranciersopslag zit immers al in de API-prijs.

De provider is configureerbaar; de meeste Nederlandse dynamische leveranciers hebben een
eigen slug. Zonder geldige slug valt de app terug op de statische terugvalprijs, met een
waarschuwing in het dashboard. De keuze `manual` is alleen voor een vast contract en
gebruikt de handmatig ingevoerde all-in tarieven.

### Prijsopbouw

Bij epexprijzen.nl is de importprijs de **all-in API-prijs**; de motor splitst die voor
weergave in markt, leveranciersopslag, energiebelasting en btw. Bij `manual` zijn
`fixed_import_eur_kwh` en `fixed_export_eur_kwh` de volledige consumentenprijzen.

De uitsplitsing staat per kwartier in `components` (markt, opslag, inkoopkosten,
energiebelasting, btw, terugleververgoeding, terugleverkosten, saldering).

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
    "zero_export_per_phase": false,
    "allow_grid_charge": false,
    "grid_charge_tax_ack": false,
    "dynamic_target": false,
    "target_window_h": 4.0,
    "target_margin_pct": 15.0,
    "target_include_ev": false,
    "max_charge_price_eur_kwh": 0.0
  }
}
```

`charge_efficiency` en `discharge_efficiency` zijn optioneel. Leeg betekent
`sqrt(efficiency)`, zoals voorheen. `terminal_value_eur_kwh` bepaalt de waarde
van energie die aan het einde van de horizon in de accu zit; leeg laat de
optimizer die waarde uit de laatste vier kwartierprijzen afleiden. Zo voorkomt
de planner dat de accu aan het horizon-einde onnodig leegloopt. `0` schakelt de
term expliciet uit.

Netladen gebeurt alleen als **beide** vlaggen waar zijn. Zonder vrijstelling zijn
energiebelasting en btw op net-naar-net handel niet terugvorderbaar; de optimizer rekent
die kosten dus gewoon mee.

`allow_export` bepaalt of de accu mag terugleveren. Staat hij op `false`, dan dekt de
accu alleen eigen verbruik en mag uitsluitend PV-overschot naar het net. De optimizer
kiest nog steeds het gunstigste kwartier om te ontladen, maar kan geen energie uit de
accu verkopen.

`asset_ids` bepaalt welke batterij-assets samen één logische batterij vormen.
Leeg betekent: alle batterij-assets. Bij meerdere units worden capaciteit en
vermogen gesommeerd en wordt de SOC met capaciteit gewogen. De setpointverdeler
respecteert per unit de SOC-ruimte, het maximale vermogen en het faseplafond.
De optimizer gebruikt `asset.phase` voor enkelfase-units; `null` betekent
3-fase of onbekend en wordt gelijkmatig over de fasen verdeeld. Zonder bekende
EV-fase wordt de per-fase optimalisatie overgeslagen met een waarschuwing.

`grid_control` bepaalt wie de netaansluiting regelt: `hems` (de P1-lus,
aanbevolen), `marstek_ct` (de CT van de accu; HEMS stuurt geen setpoints) of
`hybrid` (HEMS voor arbitrage, Auto/CT voor zelfconsumptie). `on_control_loss`
bepaalt de veilige stand als de HEMS wegvalt: `idle`, `auto_ct` of
`last_setpoint` (alleen Modbus).

`zero_export_per_phase` staat standaard op `false`. Zero-export regelt dan op het
totale netvermogen; tussen fasen salderen is toegestaan. De harde grens blijft
per fase: de veiligheidslus en de setpointverdeler rekenen met
`fuse_a − grid.safety_margin_a` per fase. Zet de optie alleen aan als je bewust
elke fase apart op nul wilt regelen.

`local_self_consumption` laat de omvormer het restvermogen regelen. In de
modus `self_consumption` is de lokale CT-loop de **standaard** voor ieder
kwartier. De planner schrijft de gekozen uitvoermodus per kwartier in
`battery_mode` (`self_consumption`, `hold` of `setpoint`); de runtime voert
die mode uit en verzint hem niet meer zelf. In het plan zie je daardoor
"Lokaal CT" of "Hold" in plaats van een setpoint dat toch niet wordt gestuurd. De Deye/Solis-adapter laat dan Remote Mode los, zodat de lokale
zero-export/self-consumptionregeling het werkelijke huisverbruik volgt in
plaats van een voorspeld wattage. Voorwaarde is dat de omvormer lokaal op zero
export/self-consumption staat en dat `local_self_consumption` aan staat.

Zonder `local_self_consumption` valt de modus terug op kosten minimaliseren met
een exportboete; dat staat ook als waarschuwing in de UI.

In `self_consumption` zijn er drie uitzonderingen:

1. **Laadplan.** Plant de planner een acculaadvermogen van meer dan 1 W (of
   `reason=grid_charge`), dan stuurt de HEMS een expliciet laadsetpoint in
   plaats van de CT-loop.
2. **Prijs te dicht bij de laadprijs.** De referentie is de goedkoopste
   laadprijs in het plan; is er geen laadplan, dan
   `max_charge_price_eur_kwh`. De drempel is die prijs gedeeld door het
   round-triprendement, plus `degradation_cost_eur_kwh`. Ligt de actuele
   importprijs op of onder die drempel, dan houdt de accu 0 W vast en levert
   het net. Zo wordt ontladen niet onrendabel ten opzichte van later laden.
   Staat `max_charge_price_eur_kwh` op 0 en is er geen laadplan, dan is er geen
   expliciete laadprijs en telt alleen de degradatie als drempel.
3. **Taak of reserve blokkeert ontladen.** Een taak met
   `battery_block_discharge` of `ev_battery_support=no` (tijdens een
   EV-sessie) houdt de accu op 0 W. Ook wanneer de SoC de ingestelde
   `reserve_soc_pct` (of de reserve van de omvormer) bereikt, gaat de accu naar
   0 W in plaats van lokaal verder te ontladen.

Tijdens een EV-sessie geldt dezelfde local-CT-regel: de accu volgt het
huisverbruik, tenzij de planner een laadplan heeft, de prijsdrempel niet
gehaald wordt of een taak accu-ondersteuning voor de auto blokkeert.

Voor `cost_minimization` blijft het oude gedrag gelden: de CT-loop alleen in
kwartieren waarin de planner expliciet self-consumption kiest. Een gewone
planner-Hold (`reason=idle`) blijft een expliciete 0 W-Hold. De planner blijft
de laad- en exportvensters bepalen.

Met de planner op `off` plant de HEMS niets. De accu wordt één keer aan de
omvormer overgedragen (`battery_mode=self_consumption`; kent de adapter die
modus niet, dan een expliciete hold van 0 W), een lopende slimme EV-sessie
stopt, SG-Ready gaat naar normaal en curtailment wordt opgeheven. De
veiligheidslus blijft onverkort actief.

`dynamic_target` kiest elke MPC-run een toekomstig venster van
`target_window_h` uur (standaard 4) op basis van **vermeden kosten**:
prijs × verwachte netto afname. Het doel dekt de verwachte baseload, de
warmtepomp (als die door de optimizer bestuurbaar is) en optioneel de EV
(`target_include_ev`, standaard uit), minus de verwachte PV. De veiligheidsmarge
is `target_margin_pct` (standaard 15%).

Vóór de solve controleert de engine of dat doel haalbaar is met de huidige SOC,
het laadvermogen, het rendement, de resterende tijd en de toegestane
netlaadprijs. Als dat niet kan, wordt het doel verlaagd en wordt de reden
gemeld. Een haalbaar doel wordt als **harde SOC-conditie** aan de MILP
opgelegd. `max_charge_price_eur_kwh` begrenst netladen (0 = geen grens); als
daardoor onvoldoende laadruimte overblijft, wordt het doel dus vooraf verlaagd
in plaats van achteraf gemist.

## EV en auto's

Auto-specifieke instellingen staan in `ev.vehicles` (beheer via **Instellingen → Auto's**),
met `ev.active_vehicle` als actief profiel. Elk profiel heeft:

| Veld | Betekenis |
|---|---|
| `id`, `name` | Unieke id en weergavenaam. |
| `capacity_kwh`, `target_soc_pct` | Accucapaciteit en gewenste SoC. |
| `minimum_soc_pct` | Noodlading: als de auto bij aansluiten hieronder zit, plant de planner direct laden tot deze grens, ongeacht de prijs. |
| `soc_entity`, `range_entity`, `target_soc_entity` | HA-entiteiten voor SoC, range en target-SoC. |
| `plug_entity` | Optionele HA-stekker/charging-entiteit voor automatische activering. |
| `schedule` | Per dag (`mon`…`sun`) een `HH:MM`-vertrektijd; leeg = geen deadline. |
| `deadline_hard` | Harde of zachte vertrektijd. |

De oude velden `battery_capacity_kwh`, `target_soc_pct`, `departure_time`,
`deadline_hard`, `vehicle` en `soc_*` zijn **legacy**: bij een configuratie zonder
`vehicles` wordt daaruit automatisch één profiel gemaakt.

| Veld | Betekenis |
|---|---|
| `min_current_a` / `max_current_a` | Fysieke laadgrenzen; minimum is doorgaans 6 A. |
| `phases` | 1 of 3 (handmatige/fallback-fase). |
| `phase` | Aansluitfase bij een 1-fase lader: 0 (onbekend), 1, 2 of 3. |
| `charge_efficiency` | Laadverlies. |
| `mode` | `off`, `pv`, `min_pv`, `fast` of `smart` (standaard `smart`). |
| `pv_priority` | `ev_first` of `battery_first`: energieprioriteit voor PV-overschot en zekeringbewaking. |
| `session_merge_gap_s` | Korte laadpauzes binnen deze tijd worden aan dezelfde EV-sessie gekoppeld. |
| `control_interval_s` | Regellus voor de EV-controller (2–60 s, standaard 5). |
| `enable_delay_s` | PV: hoe lang het overschot boven de minimumstroom moet blijven voordat de sessie start (standaard 60 s). |
| `disable_delay_s` | PV: hoe lang het overschot onder de minimumstroom mag zakken voordat de sessie stopt (standaard 180 s). |
| `plan_limit_a` | Planningslimiet per fase (standaard `null` = `fuse_a - 1 A`; bij 3×25 A dus 24 A). De planner plant hier niet boven; de 1 A buffer is voor onvoorspelbare loads zoals quooker en wasmachine. |
| `protection_curve` | Karakteristiek van de hoofdbeveiliging: `B` (standaard), `C`, `D` of `gG`. B/C/D zijn installatieautomaten (IEC 60898-1), gG is een hoofdzekering (IEC 60269). De curve wordt gebruikt voor de thermische beveiliging en de DLB. |
| `ambient_c` | Omgevingstemperatuur van de meterkast voor de thermische derating (standaard 25 °C; referentie van de curve is 30 °C). |
| `switch_phases` | Automatisch 1/3-fase wisselen in `pv` en `min_pv` (standaard `false`, aan te zetten met het selectievakje op de laadpagina). In `smart` en `fast` staat de fase vast op de configuratie. |
| `soc_refresh_s` | Verversinterval voor de HA-SoC (standaard 300 s). |
| `soc_max_age_s` | Maximale leeftijd voordat de SoC als verouderd geldt (standaard 1800 s). |

### Modi

| Modus | Gedrag |
|---|---|
| `off` | HEMS stopt de laadsessie (0 A). |
| `pv` | Alleen laden op PV-overschot. De sessie start pas als het overschot `enable_delay_s` boven de minimumstroom blijft en stopt pas als het `disable_delay_s` onder de minimumstroom zakt. |
| `min_pv` | Altijd minimaal de minimumstroom (net toegestaan), aangevuld met PV-overschot tot de maximumstroom. |
| `smart` | De planner bepaalt alles: HEMS laadt alleen in de laadblokken van het MPC-plan, met de geplande stroom per kwartier. Doel-SoC, vertrektijd en zekeringbewaking zitten in de planner. |
| `fast` | HEMS maakt altijd de maximale laadstroom beschikbaar. De auto of een externe partij (bijv. Tibber) bepaalt start en stop; HEMS start of stopt de sessie niet. |

De controller kent vijf genormaliseerde ladersignalen: `disconnected`,
`auth_required`, `ready`, `charging` en `fault`. In `auth_required` blijft de
modus leidend: `fast` biedt altijd de maximale stroom aan, `smart` biedt de
geplande stroom aan zodra er een laadblok is, `pv` biedt stroom aan bij
voldoende overschot en `min_pv` biedt altijd de minimumstroom aan. Dat is
belangrijk omdat een laadpaal na een 0 A-stop (bijvoorbeeld `smart` buiten een
laadblok) terug kan vallen naar "wacht op autorisatie"; zonder stroomaanbod
zou de sessie dan nooit meer starten. De statusregel toont in dat geval
`…; wacht op auto`.

De EV-stroom heeft **één schrijver**: de controller in
`hems/runtime/ev/`. De policy is puur (geen I/O) en de actuator regelt de ramp
(eerst minimumstroom, dan omhoog), een dode zone van 0,4 A en de fasewissel.
In `pv`/`min_pv` kan de fase automatisch gekozen worden op basis van het
PV-overschot; in `smart` en `fast` staat de geconfigureerde 1/3-fase vast.
Fasewisselen staat **standaard uit** en is aan te zetten met het selectievakje
op de laadpagina. De volgorde is die van EVCC: eerst terug naar de
minimumstroom (nooit 0 A), dan direct de fase schrijven terwijl de sessie
doorloopt, gevolgd door een meet-guard van 60 s. In die guard worden de
gemeten fasen niet gebruikt en start geen tweede wissel, maar er wordt wel
gewoon geladen. Kan de laadpaal niet wisselen, dan volgt 10 minuten backoff en
blijft HEMS op de huidige fase laden. Taak-overrides (`ev_pause`,
`ev_max_current_a`) en de veiligheidslus (DLB) gaan vóór de mode-keuze.

### Batterij tijdens EV-laden

Zolang de EV daadwerkelijk laadt, wordt de Deye tijdelijk uit de local
CT-self-consumption-loop gehaald. De batterij volgt dan exact het
batterijtarget uit het plan voor dat kwartier:

```text
plan = hold      -> 0 W hold
plan = ontladen  -> ontladen zoals gepland
plan = laden     -> laden zoals gepland
```

De EV wordt nooit bij dat target opgeteld. Ook niet bij normale, dure of zeer
dure prijzen. De accu ondersteunt de EV dus niet automatisch.

In `pv`-modus gaat PV-overschot eerst naar de EV; de accu laadt dan niet van
dat PV-overschot zolang de EV het kan gebruiken.

Na de EV-sessie schakelt HEMS direct terug naar de local CT-loop/het plan.

De knop **Accu gebruiken voor deze sessie** is alleen beschikbaar in `fast`.
Hij laat de accu de actieve EV-sessie tijdelijk ondersteunen, binnen de
batterij- en zekeringgrenzen.

### Herstart

Bij een nette herstart of update wordt een lopende `fast`-sessie op de
minimumstroom gehouden in plaats van met 0 A gestopt. Een verouderde eerste
CT-meting na de start wordt genegeerd tot er een verse meting is.

## Warmtepomp

`heat_pump.enabled`, `max_power_w`, `min_power_w`, `min_run_slots`, `min_off_slots`,
`buffer_volume_l`, `building_thermal_capacity_kwh_per_k`, `building_heat_loss_w_per_k`,
`cop`, `comfort_band_c`. De huidige modellering dekt ruimteverwarming; tapwater wordt niet
onderbroken.

`enabled` betekent "de optimizer mag deze pomp plannen". Dat kan alleen als het
asset `SET_ON_OFF` of `SG_READY` als capability heeft. Een alleen-lezen
koppeling (zoals Weheat) levert wel een `ThermalState` en dashboardwaarden,
maar krijgt geen plan en geen dead-man-commando. Zolang de pomp niet
bestuurbaar is, telt haar gemeten verbruik mee in de baseload-forecast; anders
plant de MPC alsof de pomp niets gebruikt.

Weheat loopt via de Home Assistant-integratie (plugin-id `weheat`). De wizard
vraagt alleen de HA-URL en een langlevend token; daarna zie je uitsluitend de
Weheat-apparaten en vult de plugin de entiteiten automatisch in. Adapteropties:
`url`, `token`, `entities` (automatisch), `min_interval_s` en `poll_interval_s`. Zonder poort
probeert de bridge 8123 en 80; `http://host` betekent poort 80, `https://…`
blijft ongewijzigd. Het HA-token
staat in `config.json` (zoals bij de bestaande HA-bridge) en wordt in
diagnostiek geredigeerd.

## Taken

De takenfunctie staat achter `features.tasks` en is standaard uit. Zie
[`TASKS.md`](TASKS.md) voor de gebruikerskant en
[`adr/ADR-004-tasks.md`](adr/ADR-004-tasks.md) voor het ontwerp.

| Veld | Betekenis |
|---|---|
| `features.tasks` | Zet de takenfunctie aan. |
| `tasks.interval_s` | Evaluatieronde in seconden, 1–300; standaard 5. |
| `tasks.max_tasks` | Maximaal aantal taken, 1–200; standaard 25. |
| `tasks.items` | Lijst met taken; zie het voorbeeld hieronder. |

Een taak heeft `id`, `name`, `kind` (`policy` of `event`), `enabled`,
`priority` (0–100), `nodes`, `edges` en optioneel `cooldown_s`. Een knoop heeft
een `id`, `type`, `args`, `x`/`y` en — alleen bij voorwaarden — `for_s` en
`negate`. Een verbinding heeft `source`, `port` (`next`, `true`, `false` of
`error`) en `target`. Oude configuraties met `triggers`, `conditions` en
`actions` worden bij het laden automatisch als lineaire graaf ingelezen.

```json
{
  "tasks": {
    "interval_s": 5.0,
    "max_tasks": 25,
    "items": [
      {
        "id": "geen_accu_voor_ev",
        "name": "Geen accu naar de auto bij dure stroom",
        "kind": "policy",
        "enabled": true,
        "priority": 60,
        "nodes": [
          {"id": "c1", "type": "ev_connected", "args": {}, "x": 40, "y": 120},
          {"id": "c2", "type": "ev_mode_is", "args": {"mode": "fast"}, "x": 320, "y": 120},
          {"id": "c3", "type": "price_is_above", "args": {"ct": 22}, "for_s": 300, "x": 600, "y": 120},
          {"id": "a1", "type": "ev_battery_support", "args": {"allowed": "no"}, "x": 880, "y": 120}
        ],
        "edges": [
          {"source": "c1", "port": "true", "target": "c2"},
          {"source": "c2", "port": "true", "target": "c3"},
          {"source": "c3", "port": "true", "target": "a1"}
        ]
      }
    ]
  }
}
```

Een ongeldige taak blokkeert de runtime niet: hij wordt overgeslagen en in de
Taken-pagina gemeld. De veiligheidslaag en DLB gaan altijd vóór de taken.

## Optimizer

| Veld | Betekenis |
|---|---|
| `interval_s` | MPC-cyclus, 60–3600 s; standaard 900. |
| `time_limit_s` | Solver-tijdslimiet. Bij een time-out met een haalbare oplossing gebruikt de planner die incumbent met een waarschuwing. |
| `mip_gap` | Toegestane relatieve MIP-gap. |
| `use_milp` | `false` forceert de heuristiek. |
| `use_learned_pv_profile` | Gebruik het geleerde PV-profiel voor toekomstige kwartieren. Standaard uit; dit is een climatologie, geen weersvoorspelling. |
| `self_consumption_weight_eur_kwh` | Extra waarde voor eigen verbruik. |
| `prefer_full_power` | Laad EV en netgeladen batterij bij voorkeur in volledige vermogensblokken in de goedkoopste kwartieren in plaats van gedeeltelijk over meer kwartieren. Standaard aan. |
| `full_power_penalty_eur_kwh` | Boete op deelbelasting waarmee de volledige-blokvoorkeur wordt afgedwongen. |
| `peak_penalty_eur_kw` | Piekboete. |
| `allow_curtailment` | PV-curtailment toestaan. |
| `dry_run` | Alleen plannen, niet schakelen. |

## Voorspelling

De forecastlaag is optioneel en standaard uit. Zonder forecast gebruikt de
planner:

* het eerste kwartier: de actuele PV- en baseloadmeting;
* volgende kwartieren: een gemiddeld gemeten baseloadprofiel uit de laatste
  14 dagen, met het vaste profiel als fallback;
* PV voor volgende kwartieren: het geleerde PV-profiel als
  `optimizer.use_learned_pv_profile` aan staat, anders 0 W.

Met forecast gebruikt de planner de Open-Meteo PV- en temperatuurverwachting.
De locatie komt uit `site.latitude`/`site.longitude` of, als die leeg zijn, uit
`GET /api/config` van de gedeelde Home Assistant-verbinding.

| Veld | Betekenis |
|---|---|
| `enabled` | Forecastlaag aan/uit. Standaard uit. |
| `provider` | Alleen `open_meteo`. |
| `use_home_assistant_location` | Gebruik de HA-installatielocatie als handmatige coördinaten ontbreken. |
| `pv_kwp` | Totaal PV-vermogen in kWp; 0 betekent geen PV-forecast. |
| `pv_tilt_deg` | Hellingshoek in graden. |
| `pv_azimuth_deg` | Azimut volgens Open-Meteo: noord=0, oost=90, zuid=180, west=270. |
| `system_loss_pct` | Systeemverlies in procenten. |
| `temperature_coefficient_pct_per_c` | Temperatuurcoëfficiënt van de panelen. |
| `refresh_interval_s` | Minimale leeftijd voordat opnieuw wordt opgehaald. |
| `stale_after_s` | Maximale leeftijd waarna de cache niet meer wordt gebruikt. |
| `timeout_s` | HTTP-time-out; een fout valt terug op de cache of het profiel. |
| `use_pv`, `use_temperature` | Afzonderlijk de PV- of temperatuurforecast gebruiken. |

De planner gebruikt de forecast nooit in de veiligheidslus. Bij een providerfout,
time-out of stale cache blijft de planner werken en verschijnt een waarschuwing
in de forecaststatus.

## Adapters

Elke adapter heeft `id`, `type`, `enabled` en `options`. Assets verwijzen met `adapter`
naar die id. Een nieuwe productie-installatie start zonder assets; je voegt de
HomeWizard P1 toe via discovery. De simulator bestaat alleen voor tests.

### DSMR P1 (`dsmr_p1`)

```json
{
  "id": "dsmr",
  "type": "dsmr_p1",
  "enabled": true,
  "options": {
    "mode": "tcp",
    "host": "192.168.1.50",
    "port": 8089,
    "serial_port": "/dev/ttyUSB0",
    "baudrate": 115200,
    "strict_crc": true,
    "phases": 3
  }
}
```

`mode` is `tcp` of `serial`. P1-over-IP is aanbevolen in een container; USB-serieel
vereist een device-mapping.

### Modbus (`modbus`)

```json
{
  "id": "modbus",
  "type": "modbus",
  "enabled": true,
  "options": {
    "host": "192.168.1.60",
    "port": 502,
    "unit_id": 1,
    "register_map": "generic",
    "interval_s": 5,
    "write_throttle_s": 30,
    "write_hysteresis": 25,
    "max_writes_per_hour": 120,
    "read_points": [
      {"name": "battery_power", "asset_id": "battery", "address": 40000, "count": 2, "data_type": "int32", "scale": 1.0, "unit": "W"}
    ],
    "write_points": [
      {"name": "battery_setpoint", "asset_id": "battery", "address": 40002, "count": 2, "data_type": "int32", "scale": 1.0, "unit": "W"}
    ]
  }
}
```

`register_map` kan `sunspec` zijn met `sunspec_power_address`, `sunspec_soc_address` en
schaalopties, of `generic` met eigen punten. Zonder registers start de adapter wel, maar
levert geen waarden. Vul altijd de fabrikantregisters in; de app raadt ze niet.

### Home Assistant-bridge (`ha_bridge`)

```json
{
  "id": "ha",
  "type": "ha_bridge",
  "enabled": true,
  "options": {
    "url": "http://homeassistant.local:8123",
    "token": "<langlevend token>",
    "min_interval_s": 2,
    "entities": {
      "grid_power": "sensor.p1_meter_power",
      "grid_import_energy": "sensor.p1_import",
      "grid_export_energy": "sensor.p1_export",
      "pv_power": "sensor.solar_power",
      "battery_power": "sensor.battery_power",
      "battery_soc": "sensor.battery_soc",
      "ev_power": "sensor.ev_power",
      "ev_connected": "binary_sensor.ev_connected",
      "hp_power": "sensor.heat_pump_power",
      "hp_on": "switch.heat_pump"
    }
  }
}
```

`services` kan per actie een HA-service en entiteit vastleggen. Zonder mapping leidt de
adapter `number.set_value`, `input_number.set_value` of `switch.turn_on/off` af uit de
entiteit-id.

### SG-Ready (`sg_ready`)

Optioneel, voor warmtepompen met twee potentiaalvrije relais. De adapter vertaalt
`sg_ready` 1–4 naar de relaiswaarheidstabel. Dit is een zwakke koppeling zonder
terugkoppeling; verifieer de tabel met de warmtepomphandleiding.

### Simulator (`simulator`)

`seed`, `speed`, `pv_kwp`, `battery_kwh`, `household_base_w`, `cloud_cover`, `latitude`,
`longitude`. Alleen voor automated tests en lokale ontwikkeling; niet actief in de
productieconfiguratie en niet zichtbaar in de discovery-UI.

## Configuratie valideren

De API retourneert bij een fout een 422 met Pydantic-details. Veelvoorkomende fouten:

* een asset verwijst naar een niet-bestaande adapter-id;
* dubbele asset- of adapter-id;
* een hoofdzekering buiten 5–200 A;
* een vertrektijd die niet `HH:MM` is;
* een onbekende netbeheerder.

Na opslaan van adapterwijzigingen toont de interface een herstartbanner. Een
tariefwijziging of strategiewissel werkt zonder herstart.

### DLB-meetfeedback

De Deye-CT en de EV-adapter leveren niet elke seconde nieuwe waarden. Na een
EV-ingreep wacht de veiligheidslus daarom `safety.ev_feedback_settle_s`
(standaard 5 seconden) voordat opnieuw een target wordt berekend. In
`fast` is het plan-EV-vermogen niet leidend: alleen de gekozen laadmodus, DLB en
de harde zekeringgrens bepalen de laadstroom. HEMS start of stopt de EV in
`fast` niet zelf; dat doen Tibber en de auto.

### Eén EV-laadpunt en één auto

Deze versie ondersteunt voorlopig **één actief EV-laadpunt en één actieve
auto**. Meerdere gelijktijdig ingeschakelde EV-assets worden bij het laden van
de configuratie geweigerd. Meerdere autoprofielen mogen wel bestaan; er is één
actief profiel.

Multi-EV is bewust uitgesteld tot de keuzes rond prioriteit, DLB-verdeling en
externe laadsturing zijn vastgelegd.
