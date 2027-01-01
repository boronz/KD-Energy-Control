# AGENTS.md — KD Energy Control

Dit bestand is de **operationele gids voor AI-agents** die aan deze repository
werken. Het bevat de regels, valkuilen en de actuele planstatus. Lees dit bestand
volledig voordat je code wijzigt.

## 1. Wat is dit project?

KD Energy Control is een modulair Nederlands Home Energy Management System:

- Python 3.12, FastAPI, pydantic v2, asyncio;
- MPC/MILP-planner (CVXPY + HiGHS) voor batterij, EV en warmtepomp;
- 1s-veiligheidslus en DLB bovenop de planner;
- grootboek (SQLite/PostgreSQL), kosten en EV-declaratie;
- pluginarchitectuur voor hardware;
- Nederlandstalige webinterface;
- Docker-container en Home Assistant App met Ingress.

De **bron van waarheid** is:

1. deze `AGENTS.md` voor regels en agentgedrag;
2. [`README.md`](README.md) voor gebruikersdocumentatie;
3. [`CHANGELOG.md`](CHANGELOG.md) voor releases;
4. [`docs/`](docs/) voor detaildocumentatie;
5. de code en tests voor exact gedrag.

Bij tegenstrijdigheid: veiligheid en `AGENTS.md` gaan vóór. Werk daarna README,
docs en changelog bij.

## 2. Onverhandelbare regels

### Veiligheid

- Schrijf nooit naar hardware zonder expliciete opt-in en veiligheidsgrenzen.
- Nieuwe hardwareplugins starten **read-only**; Remote Mode/control staat
  standaard uit.
- Geen registers raden. Een plugin moet support detecteren, readback doen en
  veilig terugvallen.
- Geen flash/EEPROM-registers in een periodieke regel/us; alleen RAM-veilige
  paden.
- Houd `safe_mode`, SOC-grenzen, zekeringgrenzen, watchdog en dead-man's switch
  intact.
- Een mislukte meting of API-call mag nooit de hele runtime laten crashen.
- Geheimen (tokens, wachtwoorden, API-keys) nooit loggen, in foutmeldingen
  zetten of naar de UI lekken buiten de beheerdercontext.

### Voorspelling

- PV-, weer- en temperatuurvoorspellingen zijn een **optionele** laag, geen
  voorwaarde voor de planner.
- De planner moet altijd blijven werken zonder forecast: val terug op actuele
  metingen, persistence of het vaste profiel via
  `hems/core/load_profile.py`.
- Forecasts zijn nooit onderdeel van de veiligheidslaag en mogen de runtime
  nooit blokkeren. Een providerfout, time-out of stale data mag nooit tot een
  crash of een onveilig commando leiden.
- Providers zijn vervangbaar en worden alleen actief na expliciete
  configuratie. Voeg geen tweede bron van waarheid toe voor dezelfde
  voorspelling.
- Forecastkwaliteit wordt gemeten. Bij slechte kwaliteit, ontbrekende data of
  een verouderde cache valt de planner terug en verschijnt een waarschuwing.
- Nieuwe forecastcode heeft tests voor providerfouten, stale data, DST,
  ontbrekende data en de fallback zonder forecast.
- Documentatie staat in `docs/`; de feature is achter een feature flag
  beschikbaar en heeft geen harde afhankelijkheid van een specifieke provider.

### Architectuur

- Adapters praten alleen via `AdapterSnapshot`, `AdapterEvent` en
  `CommandResult`; ze importeren nooit `hems.runtime` of `hems.api`.
- Nieuwe apparaten horen in `hems/plugins/<naam>/` met een eigen manifest,
  setup/preview, adapter en tests.
- De kern kent geen merkspecifieke registers of protocollen.
- Home Assistant-koppelingen gebruiken één gedeelde HA-URL en token. De
  generieke route is de universele `homeassistant`-adapter; `weheat` is een
  merkspecifieke plugin en `ha_entity` is de entiteitpicker, beide op dezelfde
  gedeelde HA-code.
  `ha_bridge` blijft als compatibiliteit bestaan. Oude adaptertypen worden bij
  het laden gemigreerd; voeg geen tweede URL/tokenpaar toe.
- De planner en veiligheidslaag blijven onafhankelijk van elkaar.
- Geen tweede bron van waarheid voor dezelfde configuratie; geen dubbele
  URL/tokenvelden toevoegen als de gedeelde HA-verbinding bestaat.

### Wijzigingen aan AGENTS.md

- **Sectie 3 (Actuele planstatus), inclusief datum en versie, mag automatisch
  worden bijgewerkt** wanneer de code, een fase of een bekende beperking
  verandert.
- **Alle andere secties zijn spelregels en mogen niet autonoom worden
  aangepast.** Voor een wijziging aan veiligheidsregels, architectuurregels,
  pluginregels, het wijzigingsproces of de Definition of Done moet de agent:
  1. uitleggen welke regel verouderd is;
  2. een concreet voorstel/diff tonen;
  3. expliciete goedkeuring van de gebruiker afwachten.
- Zonder die goedkeuring blijven de spelregels ongewijzigd. De agent meldt dat
  als blokkade.
- Een goedgekeurde regelwijziging wordt in dezelfde commit als de bijbehorende
  planwijziging opgenomen.

### Code en UI

- UI-teksten zijn Nederlands; identifiers, klassen en code zijn Engels.
- Houd wijzigingen minimaal en lokaal. Geen ongebruikte abstracties toevoegen.
- Verwijder dode code als je een feature verwijdert; laat geen verborgen
  implementatie achter.
- Geen secrets of absolute paden in de repository.
- Behoud backward compatibility voor bestaande `config.json`-bestanden; voeg
  een migratie toe in plaats van een harde breuk.
- Een nieuwe plugin of feature is pas af als README/docs en tests zijn
  bijgewerkt.

## 3. Actuele planstatus

Laatst bijgewerkt: **2027-01-01**, versie **1.173.0-beta.1**.

### Afgerond

- **Salderingsregeling verwijderd** in 1.173.0-beta.1: per 1 januari 2027 is er
  geen jaarlijkse netting meer. De tariefmotor, `PriceSlot`, `TaxTable`,
  configuratie, runtime-exportguard, prijsopslag, databaseschema (nieuwe DB's)
  en webinterface bevatten geen salderingslogica meer. De
  **leverancierscorrectie** (`tariffs.tax_correction` + batterij-exportguard)
  en de terugleververgoeding, terugleverkosten en wettelijke minimumondergrens
  blijven intact. Oude configs worden gemigreerd; bestaande DB's met de oude
  `saldering`-kolom blijven bruikbaar.
- **LFP-kalibratie ontlaadt na de hold** in 1.172.0-beta.2: de MILP kreeg een
  optioneel post-target-plafond (`battery_post_target_max_soc_pct`) met een
  ontlaadgrace, waardoor de accu na `calibration_hold_h` weer naar het normale
  `max_soc_pct` gaat in plaats van op 100 % te blijven staan. Het
  kalibratiedoel eindigt op de hold-deadline en blijft in de status zichtbaar;
  de hold-afronding telt een geplande ontlading niet als afbreking. Live
  gecontroleerd op 23 december: vol 04:45 UTC, hold tot 06:45 UTC, 90 % om
  07:15 UTC.
- **Vergelijker en kerncijfers** in 1.172.0-beta.1: de zelfconsumptie-modus in
  de vergelijking werd via de MILP doorgerekend (die nooit via setpoints
  ontlaadt), waardoor het ontladen van de omvormer ontbrak en “sturing uit” vaak
  voordeliger leek dan zelfconsumptie. Zelfconsumptie wordt nu gemodelleerd als
  omvormer-zelfconsumptie plus netladen op goedkope momenten; de besparing per
  modus is uitgedrukt ten opzichte van de nulmeting (positief = goedkoper dan
  niets doen) en `/api/plan/presets` geeft `baseline_cost_eur` terug. De
  Overzicht-pagina kreeg een compact Kerncijfers-blok (kosten, opbrengst laden,
  winst laadsessies en besparing sturing), en laadsessies tonen nu expliciet de
  winst (`EvCostBreakdown.profit_eur`).

- **Taken-popupfix** in 1.171.1: de ontbrekende sluitende `</div>` van de
  loginmodal is hersteld, zodat `#taskPickerModal` en `#taskResultModal` weer
  direct onder `body` staan en zichtbaar kunnen worden. De
  `suppressClick`-afhandeling is beperkt tot clicks binnen het canvas, zodat
  “+ Kaart toevoegen” en zoomknoppen niet worden ingeslikt. Het
  login-foutmeldingselement is teruggezet en de root-knop is uitgeschakeld
  wanneer een gebeurtenis al een Als-kaart heeft.
- **Risicogestuurde teststrategie** in 1.171.1 (goedgekeurd): de volledige
  pytest-suite draait lokaal alleen bij grote of risicovolle wijzigingen en
  release-PR's; kleine wijzigingen volstaan met gerichte tests en de CI-run
  (die altijd ruff, mypy, volledige pytest, HA-sync en docker-smoke draait).
- **DLB alleen voor EV en batterij** in 1.171.0: normale DLB en
  noodafschakeling schakelen geen stekkers of warmtepompen meer. Gebruikers
  doen dat per apparaat via Taken, met de nieuwe voorwaarden
  `Zekeringbewaking is actief` (`grid_dlb_active`) en `Noodafschakeling is
  actief` (`grid_emergency_active`). De bestaande warmtepomp-node
  (`hp_set_on`) is capability-bewust en herstelt via dezelfde hold- en
  verificatieadministratie als stekkers; alleen-lezen warmtepompen zoals de
  Sparrow blijven onbeschikbaar. De P1-meter is primaire netmeter met de
  Deye-CT als fallback/kruiscontrole; Deye Modbus-leesfouten worden één keer
  herhaald. De batterij-hoofdruimteregeling onderdrukt de EV-verlaging niet
  meer bij een geblokkeerde batterijopdracht. Taken mogen tijdens een
  noodfase stekkers en de warmtepomp schakelen. De netmeter-fasevolgorde van
  P1 en Deye-CT is gecontroleerd (P1 leidend; Deye-CT fallback).
- **Taak- en HA-mappingfixes** in 1.170.0: `Laadmoment actief` heeft een
  release-grace van 2 minuten, zodat korte dips in batterijvermogen of
  EV-status geen uit/aan-fladdering veroorzaken. Een vastgehouden stekker
  wordt na een schakelopdracht geverifieerd, bij een niet-bevestigde stand
  opnieuw geprobeerd en via `plug_holds.json` over een herstart of
  configuratiewijziging heen hersteld; een uit-taak herstelt naar aan, een
  aan-taak naar de vorige stand. De universele Home Assistant-adapter mapt
  metingen nu op eenheid/device_class plus Nederlandse en Engelse naamhints,
  en de wizard laat de entiteiten voor vermogen, energie en schakelaar (en
  import/export bij een meter) handmatig kiezen. **Wijzig setup** haalt bij
  een bestaande adapter met één asset de entiteiten op en zet de gekozen
  mapping door naar het asset; zo herstel je de drie bestaande stekkers
  zonder ze opnieuw toe te voegen.
- **Energiehuis-overzicht** in 1.169.0: de Overzicht-tab heeft tussen het
  uurplan en het grootboek een volledige Energiehuis-kaart. De scene gebruikt
  de aangeleverde huis-, PV-, accu-, laadpaal- en warmtepompafbeeldingen,
  orthogonale gloeiende leidingen langs dak/muur/vloer met de HEMS-box als
  knooppunt, en tekstwolken met lokale Lucide-iconen. Alleen geconfigureerde
  onderdelen verschijnen. Het apparatenpaneel is HTML/CSS: twee kolommen,
  3/4/5 rijen voor 0–6/7–8/9–10 apparaten, en boven tien een `+N meer`-badge.
  `GET /api/energy-house` combineert de live `HouseState` met de dagtotalen
  t/m het laatste afgeronde kwartier; `overige apparaten` is de restpost na
  aftrek van EV, warmtepomp en direct gemeten slimme stekkers. Zonder
  vermogens- of energiemeting toont een stekker **geen meting** en wordt de
  restpost als **geschat** gelabeld. Op smalle schermen valt de kaart terug op
  een compacte lijstweergave. De kaart is read-only en raakt de
  veiligheidslaag of besturing niet.
- **Apparaatconfiguratie in Instellingen** in 1.154.0: de aparte tab
  Apparaten & adapters is vervallen. Netmeter, accu/omvormer, PV, laadpaal,
  warmtepomp en slimme stekkers hebben een eigen ingang en een
  **Huidige setup**-kaart met **Wijzig setup**; algemene adapters en discovery
  staan onder Koppelingen → Gevorderd.
- **Configuratiewizards als pop-up** in 1.155.0: apparaat-, auto-,
  prijsbron-, laadvergoedings- en ERE-wizards openen in één gedeelde modal.
  De oorzaak was dat de CSS `.wizard` op `display:none` zette terwijl de
  JavaScript alleen de klasse `hidden` omschakelde. Sluiten kan met de
  sluitknop, de achtergrond of Escape; de velden blijven binnen het
  configuratieformulier.
- **Slimme apparaten en navigatie** in 1.156.0: slimme stekkers en
  energiemonitoren hebben een eigen tab onder Instellingen → Apparaten;
  Koppelingen bevat alleen de HA-verbinding, MQTT en gevorderde adapters. De
  hoofdnavigatie heeft een Apparaten-dropdown met Laadpaal en Warmtepomp; de
  subnavigatie op de apparatenpagina is vervallen. De Weheat-wizard hergebruikt
  de gedeelde HA-gegevens zonder ze opnieuw te vragen en haalt daarna alleen
  Weheat-apparaten op. ERE/Joulo **Test & ververs** houdt de wizard open.
- **Kostenminimalisatie op deellast** in 1.157.0: de full-powerboete
  (`optimizer.full_power_penalty_eur_kwh`) gold voor álle acculading en
  maakte laden onder het maximale laadvermogen economisch onmogelijk; in de
  winter werd PV-overschot daardoor geëxporteerd en de avondpiek uit het net
  gedekt. De boete geldt nu alleen nog voor de EV; de accu laadt altijd op
  het economisch optimale vermogen. Een deterministische tie-break
  (1e-5 EUR/kWh per kwartier) in de doelfunctie laat de accu binnen vlakke
  prijsplateaus zo vroeg mogelijk laden en zo laat mogelijk ontladen, zodat
  het plan niet meer per solve verspringt.
- **PV-persistence-fallback** in 1.157.0: zonder forecast of geleerd
  PV-profiel gebruikt de planner de gemeten PV-vorm van gisteren voor
  toekomstige kwartieren in plaats van 0 W. Het plan wordt daarmee
  realistischer en stabieler; ontbrekende of foutieve data valt terug op 0 W.
- **Piekboete verwijderd** in 1.158.0: `optimizer.peak_penalty_eur_kw` is uit
  de MILP, de configuratie en de webinterface verwijderd. De zekeringgrens zit
  al hard in de MILP en de DLB bewaakt de aansluiting; een zachte piekboete
  vervormde zonder capaciteitstarief de kostenoptimalisatie (de accu smeerde
  het laden uit om de piek laag te houden en liet geld liggen). Bestaande
  configuraties blijven laden; een aanwezige waarde wordt één keer gelogd en
  daarna genegeerd.
- **Grootboek op vermeden kosten** in 1.159.0: accu-energie wordt in de
  toerekening gewaardeerd tegen de inkoopprijs die het net op het gebruiksmoment
  zou hebben gekost, in plaats van een vaste 2 ct/kWh. Een nieuw systeemsaldo
  (accu-inkoop, round-tripverliezen en het accu-voordeel) sluit de toerekening
  op de meterrekening en is zichtbaar in samenvatting, controlekaart,
  categoriebalken en dagdetail. De EV-declaratie rekent de integrale kostprijs
  tegen de werkelijke inkoopprijs van de accu-inhoud (fiscaal vereist); vóór
  de inkoopprijsregistratie valt die conservatief terug op de actuele
  importprijs. `ledger.battery_marginal_cost_eur_kwh` en het nergens toegepaste
  `ledger.energy_tax_refund_export` zijn verwijderd (migratie + log); historie
  wordt niet herrekend.
- **Veiligheidsverbeteringen** in 1.160.0: alle `ControlSource.SAFETY`-
  commando's omzeilen de schrijfthrottle, zodat noodafschakeling en gefaseerd
  herstel nooit tot 30 s kunnen worden opgehouden door een planner-write. De
  DLB-activering kreeg een dode band van 0,5 A (bij een grens van 26 A pas
  boven 26,5 A), zodat meetruis geen pendelgedrag geeft; het herstel blijft
  onder grens − 2 A. De noodteller wordt na een voltooid herstel gereset, zodat
  een volgende noodsituatie weer met de basiswachttijd begint. De
  apparaatwizard vraagt voortaan de aansluitfase (3-fase of 1-fase L1/L2/L3)
  voor warmtepomp, slimme stekker, EV-lader en batterij; de fase wordt op het
  asset (en bij een EV op `ev.phase`) opgeslagen zodat hoofdruimtebewaking en
  DLB per fase sturen.
- **Twee takenkaarten voor laadmomenten** in 1.161.0 (functie
  `features.tasks`): voorwaarde "Laadmoment actief" (`charging_active`, keuze
  EV / Accu / EV of accu / EV én accu, onbekend blokkeert) en de aangehouden
  actie "Houd apparaat uit of aan" (`plug_hold`). Zo kan iemand een slimme
  stekker uitschakelen terwijl EV en/of accu laden, en laat die automatisch
  weer aangaan zodra de voorwaarde vervalt. Een algemene AND/ANY/ALL-combinator
  blijft bewust op de roadmap.
- **Taken standaard aan** in 1.162.0: nieuwe installaties krijgen
  `features.tasks` op `true`; bestaande installaties met een expliciete waarde
  behouden hun keuze. Planner en veiligheidslaag blijven leidend.
- **Zelfconsumptie overgedragen aan de omvormer** in 1.163.0: in
  `self_consumption` staat de accu standaard op `self_consumption` (lokale
  CT-loop van de omvormer) en ontlaadt de HEMS niet meer via setpoints; de
  enige HEMS-actie is netladen op de goedkoopste toegestane momenten wanneer de
  voorspelde zon tekortschiet. Het dynamische laaddoel is in deze modus altijd
  actief. Nieuw: een eenmalige waarschuwing (`battery.deye_self_consumption_ack`)
  om de Deye-omvormer zelf op zelfconsumptie in te stellen als fallback.
- **Batterijgezondheid** in 1.164.0: periodieke LFP-kalibratie naar 100 %
  (top-balancing, `battery.calibration_*`, dag automatisch = goedkoopste
  weekdag of handmatig), batterijtemperatuur-bewaking met laadblokkade
  (`battery.temp_*`), en extra Deye-modbus-uitlezing van de batterij-
  energietellers (514–517) en BMS-temperatuur (217). De afgeleide
  cyclusteller/capaciteitsmeting volgt na hardwareverificatie van die registers.
- **Kalibratiedag één lijst** in 1.165.0: `battery.calibration_day` vervangt
  de twee keuzemenu's (automatisch/vast + dag); één select met "Automatisch
  (goedkoopste dag)" of maandag–zondag.
- **Config-migratie `calibration_day`** in 1.166.0: de oude
  `calibration_mode`/`calibration_day_of_week` worden bij het laden omgezet
  naar `calibration_day`, zodat bestaande configuraties blijven opstarten.
- **Kalibratie laadt door naar 100 %** in 1.167.0: het effectieve
  `max_soc_pct` (100 % tijdens kalibratie) gaat nu via de command-payload naar
  de Deye-controller, zodat ook het hardware-register (1110) en de interne
  laadstop op 100 % staan.
- **Kalibratie houdt niet meer de hele dag vast** in 1.168.0: het kalibratiedoel
  is tijdgebonden (goedkoopste laadkwartieren + `calibration_hold_h`) in plaats
  van einde-horizon; na de hold ontlaadt de planner het surplus boven
  `battery.max_soc_pct` actief terug, en de planvalidatie meldt tijdens de
  kalibratie geen valse "SoC boven maximum" meer.
- **Drie planner-modi** in 1.152.0: `cost_minimization`,
  `self_consumption` (samenvoeging van "Eigen zon" en "Zelfvoorzienend", met
  exportboete, geen accu-export en per-kwartier local-CT/hold/setpoint;
  local CT alleen als `battery.local_self_consumption` aan staat) en
  `off`. De vijf niet-afgemaakte modi (piekbewaking, comfort, back-up, accu
  sparen en max-power arbitrage) zijn verwijderd; zie
  `docs/adr/ADR-005-drie-plannermodi.md`. Oude configuraties migreren bij het
  laden. `off` wist het plan, stuurt één eindopdracht per asset (accu naar de
  omvormer of 0 W, EV stoppen, SG-Ready normaal, curtailment opheffen), houdt
  de dead-man in leven en laat veiligheidslus, DLB en grootboek ongemoeid. De
  vergelijking toont beide modi plus een solver-vrije nulmeting "geen slimme
  sturing". Taken doen niets zolang de planner uit staat, tenzij
  `run_without_planner` per taak aanstaat.
- **EV-aansturing** in 1.146.0-beta.20: één controller in
  `hems/runtime/ev/` (types, pure policy, actuator, controller) met vijf modi
  (uit, PV, PV+min, Slim, Snel). PV gebruikt EVCC-achtige hysterese (60 s aan,
  180 s uit), en Slim laat de planner het laadblok en de stroom per kwartier
  bepalen. `_apply_slot` schrijft geen EV-stroom meer; taak-overrides en DLB
  worden centraal toegepast. De oude `ev_control.py` en de "extern
  slim"-voorspelling zijn verwijderd.
- **EV-fasewissel** in 1.146.0-beta.22: volgt EVCC — eerst naar de
  minimumstroom (nooit 0 A), dan direct wisselen terwijl de sessie doorloopt,
  gevolgd door een meet-guard van 60 s waarin de gemeten fasen niet worden
  gebruikt en geen tweede wissel start. Fasewisselen staat standaard uit en is
  via een selectievakje op de laadpagina aan te zetten; bij een niet
  ondersteunde wissel volgt een backoff van 10 min.

- **Live-UI** in 1.146.0-beta.23: de status pollt elke seconde terwijl
  prijzen/plan (60 s), kosten (per pagina) en warmtepomp/taken (5 s) op hun
  oude cadans blijven; de poll pauzeert bij een verborgen tab en overlap.
  Formulierwaarden (selects, checkboxen, config-velden) worden niet
  overschreven zolang de gebruiker ze bewerkt; de vehicle-select en
  waarschuwingslijst worden niet onnodig herbouwd. Live data gaat nog
  via polling; de renderer is losgekoppeld van formulierwaarden zodat SSE later
  alleen de transportlaag hoeft te vervangen.
- **EV-autorisatiefix** in 1.146.0-beta.24: na een 0 A-stop kan de RAEDIAN
  terugvallen naar "wacht op autorisatie". De policy blokkeerde in niet-`fast`-
  modi elke stroom in die toestand, waardoor Slim na een nacht niet startte.
  Nu blijven `smart` (bij een laadblok), `pv` (bij overschot) en `min_pv`
  (altijd minimum) stroom aanbieden; de status toont `…; wacht op auto`.
- **UI-overhaul** op `beta/ui-overhaul` (1.151.0-beta.1): de Uitleg-pagina is
  verwijderd; Instellingen is heringedeeld in gegroepeerde tabs met
  kaartlayout, ingeklapte "Gevorderd"-secties, een sticky opslaanbalk,
  dirty-indicator per tab, undo en een waarschuwing bij het verlaten met
  niet-opgeslagen wijzigingen. `grid.connection` en `optimizer.dry_run` zijn
  uit de UI gehaald. De pagina Apparaten blijft voor uitlezen en besturen;
  configureren gebeurt in Instellingen. De hoofdnavigatie is gegroepeerd in
  dropdowns (Energie, Beheer) met een aparte instellingen-snelkoppeling, zodat
  alle pagina's ook op mobiel bereikbaar blijven.
- **Grootboek** in 1.151.0-beta.2: boekingen per kwartier met filters, een
  samenvatting per periode, categorieverdeling, controlekaart, CSV-export en
  een energieverloop in de stijl van de plan-grafiek (gestapelde bronnen en
  verbruik, prijs- en SoC-lijn). In 1.151.0-beta.3 is de richting gecorrigeerd
  (bestemming boven, bron onder) en zijn legenda- en balkkleuren gelijkgetrokken.
- **Laadpaal en warmtepomp** in 1.151.0-beta.3: hero-kaarten met live status,
  laadmodi, sessies en E-Flux/ERE in de rail; warmtepomp met plan-stijl
  grafiek (warmte boven, elektriciteit onder, COP-lijn), temperaturen en
  ingeklapte techniek.
- **Grootboek EV-verrekening** in 1.151.0-beta.4: E-Flux-laadvergoeding en
  ERE-schatting worden van de meterkosten afgetrokken en getoond in KPI,
  samenvatting en categorieverdeling.
- **Apparaatconfiguratie** in 1.151.0-beta.5: adapters worden ingedeeld op
  basis van hun assets; een Weheat/HA-warmtepomp staat onder Instellingen →
  Warmtepomp met assetinfo en "Bekijk live". In 1.154.0 is de aparte
  Apparaten & adapters-tab vervallen: elk apparaat staat in zijn eigen tab en
  geavanceerde adapters staan onder Koppelingen.
- **Stabiele release 1.150.0** bundelt de EV-herbouw, curve-DLB,
  live-UI en prebuilt add-on-images, en behoudt de full-power-laadblokken
  (`optimizer.prefer_full_power`) uit main.
- **Add-on-images via GHCR** in 1.146.0-beta.28: GitHub Actions bouwt de
  multi-arch App-image (amd64/aarch64) en publiceert die als
  `ghcr.io/boronz/kd-energy-control-addon:<versie>`. Supervisor haalt de image
  bij updates; lokaal stagen verwijdert de `image:`-regel om lokaal te bouwen.
  Dit voorkomt de Docker-buildcache-groei op de HA-host.
- **Beveiligings-UI** in 1.146.0-beta.27: Instellingen → Net & beveiliging
  bevat planlimiet, curve, meterkasttemperatuur, DLB-start, noodafschakeling
  en de herstelinstellingen; het Veiligheidslus-paneel toont DLB-start,
  noodrem en herstelfase. De oude marge-/DLB-velden zijn uit de UI verwijderd.
- **DLB-curve en noodafschakeling** in 1.146.0-beta.26: DLB start bij
  25,5 A gemeten, noodafschakeling bij 27 A (alles aanstuurbaar → 0, accu-
  ontlading uitgezonderd). Herstel gaat in de volgorde warmtepomp/stekkers →
  EV op minimum met +1 A/5 s → batterij. Tijdens nood/herstel pauzeren de
  normale EV-, plan- en batterijbesturing; verouderde CT-metingen blokkeren
  nieuwe ingrepen. De oude vaste DLB-velden zijn uit de UI gehaald, maar
  blijven in de configuratie als aanvullende regeling actief.
- **Aansluiting benutten** in 1.146.0-beta.25: de planner plant standaard tot
  `fuse_a - 1 A` per fase (24 A bij 3×25 A) via `grid.plan_limit_a`; de oude
  `safety_margin_a` beïnvloedt de planning niet meer. Nieuwe pure module
  `hems/core/protection.py` met B/C/D/gG-curves en thermische derating op
  meterkasttemperatuur (standaard 25 °C). Volgende stap: DLB op de curve
  (start 25,5 A, noodafschakeling 27 A, gefaseerd herstel met EV-ramp).
- kernplanner, veiligheidslus, grootboek en EV-administratie;
- Deye Remote Mode;
- Solis S5/S6-plugin met moderne Remote Dispatch en experimentele legacy RC
  (niet op hardware gevalideerd);
- Zigbee2MQTT-plugin voor stekkers, schakelaars en meters (niet op hardware
  gevalideerd);
- MQTT-export met Home Assistant Discovery voor EV-sensoren;
- meerdere PV-daken zijn verwijderd; de forecastlaag is later opnieuw opgebouwd;
- gedeelde Home Assistant-credentials;
- universele HA-adapter met meerdere assets;
- automatische migratie van oude HA/Weheat/entity-adapters;
- extra HA-assets toevoegen aan dezelfde universele adapter;
- vaste vermogensas ±17 kW en prijsas 0–50 ct (dynamisch hoger indien nodig);
- forecastlaag opnieuw opgebouwd met Open-Meteo, cache/fallback en
  kwaliteitsmeting; geen PVLib/scikit-learn-dependency;
- dynamisch laaddoel opnieuw opgebouwd met harde SOC-conditie,
  haalbaarheidscheck en vensterkeuze op vermeden kosten;
- `fast` is de modus voor extern beheer: Tibber start/stopt de sessie; HEMS
  begrenst alleen de laadstroom en bewaakt de zekering;
- laadvergoeding en ERE-koppeling kunnen expliciet worden verwijderd;
- laadvergoeding en ERE-koppeling kunnen tijdelijk worden uitgeschakeld zonder
  tarieven of token te wissen;
- tijdelijke read-only dev-API met OpenAPI-specificatie, standaard uit en alleen
  met `HEMS_DEV_API=1` plus beheerderstoken;
- ADR-007 adaptieve planner: universele kern, per-woning kalibratie, optionele
  forecastlaag met fallback en presets voor kosten/eigen zon/piek/comfort/back-up
  (in 1.152.0 teruggebracht tot kosten, zelfconsumptie en uit);
- forecastbeleid in `AGENTS.md` herzien: optioneel, nooit in de veiligheidslus,
  altijd met fallback en kwaliteitsmeting;
- fase 1 van ADR-007: actuele PV/baseload voor het eerste kwartier, gemeten
  14-daags baseloadprofiel met fallback en time-outincumbent in plaats van
  directe heuristiek;
- fase 2 (deel 1) van ADR-007: terminalewaarde en optionele aparte
  laad-/ontlaadrendementen, inclusief backtest en tests;
- fase 2 (deel 2a) van ADR-007: dynamische exportondergrens en
  belastingcorrectie-guard tegen net→batterij→net;
- fase 2 (deel 2b) van ADR-007: per-fase zekeringbewaking voor bekende
  enkelfase-apparaten;
- fase 3 (deel 1) van ADR-007: per-woning baseloadmodel met 192 bins,
  coverage/confidence/MAE, persistente versie en rollback;
- fase 3 (deel 2, databasis): dev-API-endpoints voor ruwe apparaatmetingen en
  EV-sessies, nodig om batterij, thermiek en EV per woning te kalibreren;
- HA App-optie `dev_api` om de tijdelijke dev-API veilig in te schakelen;
- fase 3 (deel 2): per-woning PV-profiel en EV-patronen leren, optioneel
  PV-profielgebruik en UI-veld voor belastingcorrectie;
- fiscale guard: batterij-export is alleen toegestaan bij een
  leverancierscorrectie (`tax_correction = supplier`); de oude
  salderingsuitzondering is in 1.173.0 vervallen;
- 3-fase Deye/Solis-installatiewizard vraagt geen fasekeuze meer en toont
  "3-fase (symmetrisch)";
- configureerbare aansluitfase voor een enkelfase-EV (`ev.phase`) met UI-veld,
  zodat per-fase bewaking de EV op de juiste fase meeneemt;
- RAEDIAN detecteert de enkelfase-aansluiting automatisch uit de fasestromen;
  handmatige `ev.phase` heeft voorrang;
- spoor A gestart: plan-versus-werkelijkheid evaluatie met coverage, MAE en
  kostenverschil, plus `/api/plan/evaluation` en `/api/dev/evaluation`;
- spoor A (modelgezondheid): `/api/model-health`, rollback-API en
  plannergezondheidspaneel met modelstatus, confidence, MAE, plancoverage en
  kostenverschil;
- spoor A (presets): zeven presets, presetkeuze in de UI, presetvergelijking
  via `/api/plan/presets` en een vergelijkingstabel (in 1.152.0 vervangen
  door drie modi en de nulmeting-vergelijking);
- fase 4 (deel 1): optionele Open-Meteo-forecast voor PV en temperatuur,
  locatie via Home Assistant, cache/fallback, forecaststatus en PV-MAE/bias
  (kwaliteit in het geheugen, nog niet persistent of in de UI);
- een onhaalbare harde EV-deadline wordt automatisch zacht met een
  waarschuwing, in plaats van de hele MILP infeasible te maken;
- minimale EV-SoC per auto: bij aansluiten onder de grens plant de planner
  direct vol vermogen tot die grens, zoals Tibber/externe slimladers doen;
- HA-add-on publiceert hostpoort 8098 naar de interne webpoort met optionele `direct_api`; standaard
  geblokkeerd behalve HA-ingress/localhost/Supervisor;
- directe-API-guard blokkeert alleen de directe poort, niet de HA-ingress;
- DLB verlaagt de EV eerst naar 6 A en pas na de grace-tijd naar 0 A; geen
  onnodige 0 A-opdracht als de auto al 0 A trekt;
- EV-laadstroom is altijd 0 of tussen minimum en maximum; bij start eerst
  minimum, daarna pas opschalen;
- fasebewuste batterij-hoofdruimteregeling: huidige kwartier gebruikt echte
  fasecurrenten en EV-stroom; batterij wijkt eerst terug voor EV;
- handmatige accu-ondersteuningsknop voor EV-sessies, alleen in `fast`;
- toekomstige EV-schatting en EV-reservering uit het laadplan en de MPC
  verwijderd;
- energieprioriteit uitgebreid naar netladen, met optionele EV-begrenzing voor
  `battery_first` en overrides voor EV-minimum/deadline en Grid Rewards;
- korte EV-laadpauzes worden aan dezelfde sessie gekoppeld via
  `ev.session_merge_gap_s`; oude actieve sessies worden opgeruimd;
- eenheidfout in het dynamische batterijdoel opgelost: geen onnodige
  top-up vlak voor dure momenten meer;
- Deye Remote Mode herstel na een update/herstart, inclusief readbackcontrole
  en expliciete waarschuwing bij mislukken;
- lokale CT-modus wordt niet meer gekozen wanneer de planner een batterij-
  ontlading plant;
- dagplannings-UI met “Nu”-kaart, 00:00–24:00-tijdlijn, dag-KPI’s,
  waarom-uitleg, compacte moduskeuze en ingeklapte analysedelen;
- kwartiertabel highlight het huidige kwartier en centreert dit bij openen;
- historische batterij-SoC in de daggrafiek en kwartiertabel via
  `/api/battery/history`;
- overzichts-KPI's voor dagkosten, volgende actie, EV en batterij;
- zoom/pan-besturing in de prijs-, plan-, dag-, kosten- en warmtepompgrafiek;
- herstelde sectiesluiting voor Kosten, Laden, Warmtepomp en Instellingen;
- KPI-strip op de laadpagina en live-statusstrook op de warmtepomp-pagina;
- geforceerde planhertoepassing na DLB voorkomt een blijvend safety-setpoint;
- lokale self-consumption bij expliciete plannerkeuze of
  `max_self_consumption`; in zelfvoorzienend is het de standaard; een Hold
  blijft Hold (in 1.152.0 samengevoegd tot de modus zelfconsumptie);
- warmtepomp-nullwaarden crashen de veiligheids- en grootboeklus niet meer;
  dead-man wordt niet meer onbedoeld geactiveerd door een ontbrekende meting;
- DLB wacht na een EV-commando op meetfeedback en voorkomt stapelen op oude
  CT-data;
- max-power arbitrage als experimentele achtste strategie met volledige
  laad-/ontlaadblokken en automatische presetvergelijking (verwijderd in
  1.152.0);
- DLB-bevestigingstijd, noodgrens en maximale wachttijd zijn instelbaar;
  verouderde CT-data schakelt de wachttijd uit;
- kwartierprijzengrafiek met vijf prijsniveaus, niveaubanden, nu-marker en
  uitgebreide tooltip;
- historische energiegrafiek op de kostenpagina voor dag/week/maand/jaar;
- individuele apparaatreeksen met kleurchips in de historische energiegrafiek;
- prijsmodus-paneel op de laadpagina en opruiming van de oude Hold-berekening;
- publieke repository-URL's naar `boronz/KD-Energy-Control`.
- control-plane-roadmap en fase 0-voorbereiding op `beta/control-plane`
  (feature flags, ADR's, pluginmatrix, beta-testomgeving);
- fase 1 (deel 1): meetcontract met bron-/ontvangsttijd, kwaliteit en sequence;
  Deye-CT-brontijd, stale-helper en data-health-gate (flag later verwijderd);
- fase 1 (deel 1) live read-only gevalideerd op de Deye/Waveshare;
- device registry met rollen en expliciete plugin-action-contracten;
- control-plane-fundering met prioriteiten, per-asset lock,
  commandolevenscyclus en `/api/control-plane` (flag later verwijderd);
- beta draait als lokale Home Assistant-app `KD Energy Control Beta`
  (eigen slug, Ingress en Deye-configuratie);
- eerste live Deye SET_POWER-test uitgevoerd en productie veilig hersteld;
- live EV/authoritytest: safety blokkeerde een user-commando, daarna veilig
  afgerond en productie hersteld;
- control-plane observe-feedback, commandoverloop, dead-man-registratie,
  persistent auditlog en een incidentenpaneel in het dashboard;
- DLB-batterijtest met verlaagde drempel: safety verlaagde de laadstroom en
  blokkeerde het handmatige 0 W-commando; productie daarna hersteld;
- fase 2 afgerond: expliciete intentlaag, contractvalidatie en live
  autoriteits-/DLB-tests;
- fase 3: plugincontracten, conformanceharness en pluginbouwdocumentatie;
- API v1 met status, devices, control-plane en audit (flag later verwijderd);
- planvalidatie tegen devicecontracten en een complexe-woningtest;
- persistent control-plane-audit zichtbaar in het dashboard;
- OCPP is voorlopig uit de codebase verwijderd; RAEDIAN/Alfen blijven de
  EV-route. Oude OCPP-configuraties worden bij het laden opgeruimd. Later komt
  OCPP 2.0.1 terug met een testcharger/CSMS.
- API v1 heeft typed response-modellen en Python/JS-clients;
- aparte Systeem-pagina met adapterhealth, meetkwaliteit, control-plane,
  audit, diagnostics, volledige SQLite-back-up en gestagede restore;
- voorlopig één actief EV-laadpunt en één actieve auto; multi-EV is uitgesteld;
- shadow mode voor de control-plane met vergelijking van gewenste en echte
  commandoresultaten, live gevalideerd op de Deye zonder productie-impact
  (later uit de runtime verwijderd; restanten in de control-plane zijn
  opruimwerk);
- EV-laag herschreven naar één state machine:
  - `off` stopt, `pv`/`min_pv` starten op PV of minimum+PV;
  - `smart` start op planner-laadblokken;
  - `fast` maakt altijd maximaal vermogen beschikbaar; Tibber/auto bepalen
    start/stop en HEMS start daar geen sessie;
- buiten zelfvoorzienend volgt de batterij tijdens EV-laden het
  planner-target buiten de local CT-loop; in zelfvoorzienend geldt de
  local-CT-regel, tenzij een taak accu-steun blokkeert;
- in `pv`-modus gaat PV-overschot eerst naar de EV;
- na de sessie direct terug naar CT-loop/plan;
- accu-ondersteuningsknop alleen in `fast`;
- `fast` houdt de maximale laadstroom ook beschikbaar zolang de laadpaal op
  autorisatie wacht; auto/Tibber blijven eigenaar van start/stop;
- de EV-controller kiest actief 1 of 3 fase: fast/smart volgens configuratie,
  pv/min_pv op basis van PV-overschot; een fasewissel onderbreekt de sessie
  kort en hervat daarna automatisch;
- EV-commando’s worden naadloos hervat na een nette herstart; een verouderde
  eerste CT-meting lokt geen valse DLB-ingreep uit.
- **Taken** (feature flag `features.tasks`, standaard
  aan): gebruikers stellen zelf beleid- en gebeurtenistaken samen uit een
  gesloten kaartcatalogus op een canvas met Ja/Nee/Onbekend-vertakkingen
  zonder code per randgeval;
  - planner-randvoorwaarden voor EV-accusteun, netladen en een SOC-vloer tot
    een tijdstip, gerespecteerd door zowel de MILP als de heuristische
    fallback; de maximale laadprijs wordt alleen door de MILP afgedwongen;
  - `ControlSource.TASK` met autoriteit 60 voor eenmalige acties; aangehouden
    acties gaan als override door de bestaande EV-, accu- en warmtepompregelaars;
  - REST-API, Taken-tab met **canvas-editor** (sleepbare kaarten,
    Ja/Nee/Onbekend-poorten, actieketens, slepen van poort naar kaart,
    verbindingen verwijderen, pan/zoom, inspector), sjablonen, uitleg- en
    testknop, trace en meldingen;
  - taken zijn een graaf (`nodes`/`edges`); het oude kolommenmodel wordt bij
    het laden automatisch als lineaire graaf gemigreerd;
  - drie-waarden-logica (onbekend blokkeert), stapelende grenzen,
    prioriteit voor tegenstrijdige standen en een circuit breaker na vijf
    mislukte gebeurtenisacties;
  - aparte beta-add-on `kd_energy_control_tasks_beta` en
    `docker-compose.tasks-beta.yml`;
  - de full-power-laadblokken uit main (`optimizer.prefer_full_power` en
    `optimizer.full_power_penalty_eur_kwh`) zijn behouden en werken samen met
    de nieuwe planner;
  - graafvalidatie weigert cycli, dubbele inkomende verbindingen, meerdere
    verbindingen per poort, onbereikbare kaarten en een tweede startpunt bij
    een gebeurtenis;
  - YAML-export en API-import met validatie, dry-run, toevoegen/vervangen en
    automatische layout als posities ontbreken; de importdialoog in de UI
    ontbreekt nog;
  - mobiele canvas-first indeling; het canvas staat bovenaan en de
    taakgegevens scrollen eronder.
  - **Zelfvoorzienend** (vanaf 1.152.0: de modus zelfconsumptie): de planner schrijft per kwartier
    `battery_mode`/`battery_reason` (`self_consumption`, `hold` of
    `setpoint`). De lokale CT-loop is de standaard (als
    `local_self_consumption` aan staat), behalve bij een laadplan of een
    importprijs onder de laadprijsdrempel (round-trip + degradatie); in die
    gevallen plant de planner een hold. De runtime voert de mode uit en stuurt
    bij `self_consumption` alleen de release, daarna geen hold/setpoint meer.
    Een taak die ontladen of accu-steun voor de auto blokkeert, blijft leidend;
    bij het bereiken van de accu-reserve gaat de accu ook naar 0 W.
- **Plan** in 1.146.0-beta.12: 24-uurs balkgrafiek, per-asset-tabel met
  aandeel/kosten/reden, uitvoering van de laatste vier kwartieren (plan versus
  werkelijk) en een rail met volgende solve, planregels, de vergelijking met
  geen slimme sturing en waarschuwingen. Nieuw: `GET /api/plan/execution` vergelijkt kwartieren met het
  plan dat toen van kracht was. In 1.146.0-beta.13 is de grafiek een
  gestapelde balkgrafiek per apparaat met schakelbare reeksen en een
  meeschalende nullijn; in 1.146.0-beta.14 zoomt de grafiek met prijs- en
  SoC-lijnen en een hover-tooltip; in 1.146.0-beta.15 lijnen de prijs-/SoC-
  lijnen correct uit bij elke zoomstand; in 1.146.0-beta.16 staat de grafiek
  altijd op kwartierbalken en is zoomen alleen nog voor detail; in
  1.146.0-beta.17 heeft de grafiek een vaste vermogensschaal op de
  zekeringcapaciteit (±17 kW bij 3×25 A) en een prijsniveau-gradient op de
  achtergrond; in 1.146.0-beta.18 loopt die gradient verticaal (boven duur,
  onder goedkoop); in 1.146.0-beta.19 rekenen de balken gemiddelde kW per
  kwartier (voorheen kWh op een kW-as).
- **Taken** in 1.146.0-beta.11: drieluik met automatiseringen en sjablonen
  links, canvas met kruimelpad en Simuleren/Activeren in het midden en de
  inspector rechts; geen editor-modal meer, wel Dupliceren, uitvoerlog per
  knoop en canvasstatistieken. Meldingen- en Nu-actief-paneel zijn vervangen
  door een compacte strip.
- **Overzicht** in 1.146.0-beta.10: NU-kaart met actie, vijf metingen en
  fasestromen; uurplan-matrix voor 24 uur; grootboek en commando's naast
  elkaar; rail met veiligheidslus, waarom-dit-kwartier, vergelijking met geen
  slimme sturing,
  taken en waarschuwingen. `/api/ledger/day` levert per asset ook de herkomst
  (net/zon/accu) in kWh.
- **Grootboekfix** in 1.146.0-beta.10: één vermogenssample van een EV,
  warmtepomp of slimme stekker werd als kWh geboekt; de fallback rekent nu met
  de intervalduur en heeft een regressietest.
- **UI-rework** in 1.146.0-beta.9: één licht designsysteem (warm neutraal,
  groen accent, 4px-raster, radii 4/8/12) met vaste topbar en acht tabs
  (Overzicht, Plan, Grootboek, Uitleg, Taken, Apparaten, Systeem, Instellingen);
  per scherm een hoofdkolom met een rail van 360px; nieuwe Uitleg-pagina;
  Apparaten als hub met sub-tabs Laadpalen en Warmtepomp (deep links `#laden`
  en `#warmtepomp` blijven werken); Systeem blijft een eigen tab. Het donkere
  thema en de themaknop zijn vervallen. Alle bestaande DOM-id's, routes en
  API-koppelingen zijn behouden. De Uitleg-pagina is later vervallen; de
  actuele navigatie heeft zeven tabs.
- **Opgeruimd** in 1.146.0-beta.6: enkele dode engine-methodes, de
  genegeerde veiligheidsvelden `dlb_enabled`, `emergency_margin_a` en
  `max_ev_pause_s`, en de vijf verouderde feature flags. Oude configuraties
  worden bij het laden gemigreerd.
- **Documentatie** in 1.153.0: README, architectuur, configuratie, API,
  plugins, taken en installatie herschreven; historische plannen en beta-logs
  verwijderd; `docs/STATUS.md` toegevoegd met onaffe functies en beperkingen.

### Volgende stappen

- thermische parameters en batterij-eigenschappen kalibreren met echte data;
- modelregistry en evaluatie verder uitbouwen;
- echte data via `/api/dev/samples` en `/api/dev/ev-sessions` verzamelen;
- forecastkwaliteit persistent maken, in de UI tonen en op lange historie
  valideren;
- hardwarevalidatie van Solis, Marstek, Zigbee2MQTT en de MQTT-export;
- UI/mapping-editor voor EV- en warmtepomp-entiteiten (stekkers en meters
  hebben die sinds 1.170.0);
- OCPP later correct terugzetten met testcharger/CSMS; nu geen OCPP in de codebase;
- taken op echte hardware en met echte gebruikers valideren;
- kaartcatalogus uitbreiden (stekkers, notificaties, warmtepomp);
- samenvoegen/ANY/ALL, meerdere triggers en pushmeldingen toevoegen;
- WebSocket-authenticatie toevoegen;
- `docs/STATUS.md` en de documentatie bij elke release actueel houden.

## 4. Repositorykaart

```text
hems/
  api/            FastAPI, routes, auth, static serving
  config.py       pydantic-config en migraties
  core/
    domain.py     canonieke modellen
    load_profile.py  vast baseloadprofiel
    optimizer/    MILP, drie modi, heuristic fallback
    pricing/      tarieven, providers
    ledger/       grootboek, allocatie, EV-kosten
    limits.py     zekeringgrenzen
  runtime/        engine, veiligheidslus, adapters, MQTT-export
  adapters/       gedeelde adapterbasis en HA-bridge
  plugins/        hardwareplugins met eigen manifest en setup
web/
  index.html      Nederlandstalige UI
  static/app.js   UI-logica en grafieken
  static/styles.css
tests/            pytest-suite
docs/             detaildocumentatie
ha-app/           Home Assistant App-bron
```

## 5. Checks en teststrategie

De volledige testsuite is een vangnet, geen verplichte lokale stap bij elke
kleine wijziging. CI draait bij elke push en pull request altijd de volledige
controle: `ruff`, `mypy`, `pytest`, HA-App-sync en docker-smoke.

**Altijd lokaal na een wijziging:**

```bash
uv run ruff check hems tests
uv run mypy hems
uv run pytest tests/test_<onderdeel>.py -q   # gerichte test(en) voor het gewijzigde onderdeel
node --check web/static/app.js
```

`mypy` alleen bij Python-wijzigingen, `node --check` alleen bij
JavaScript-wijzigingen.

**Volledige suite lokaal (`uv run pytest -q`) bij:**

- wijzigingen in de veiligheidslaag (`safety.py`, `engine.py`), netmeter/manager,
  planner/optimizer, configuratie of migraties, Taken-evaluatie,
  adapters/plugins, API/authenticatie of opslag;
- wijzigingen over meerdere modules of dependency-/versiewijzigingen;
- een release-PR naar `main`.

**Kleine wijzigingen** — documentatie, CHANGELOG, CSS/HTML/UI-copy of een losse
bugfix in één module zonder veiligheidsimpact — zijn af met de gerichte tests
en de CI-run. Faalt CI, reproduceer de fout dan lokaal. Bij twijfel: behandel de
wijziging als groot of overleg.

**HA App-bron:** bij wijzigingen in `hems/`, `web/`, `pyproject.toml`,
`uv.lock` of `README.md` altijd synchroniseren en controleren:

```bash
./scripts/sync_ha_app_src.sh
./scripts/sync_ha_app_src.sh --check
```

## 6. Pluginregels

Een plugin bevat minimaal:

- `plugin.py` met `PluginManifest` en `PLUGIN`;
- `preview()` voor de setupwizard;
- `default_assets()` en `configure_config()`;
- `build_adapter()`;
- een adapter die `read()` en eventueel `apply()` implementeert;
- tests voor decode/commands/foutpaden.

Verplichte eigenschappen:

- read-only tenzij controle expliciet is aangezet;
- duidelijke capabilities;
- veilige limieten;
- zinvolle waarschuwingen;
- geen aannames over firmware/registers zonder readback;
- documentatie in `docs/`.

## 7. Wijzigingsproces

Bij iedere wijziging:

1. Lees `AGENTS.md`, README en relevante docs.
2. Bepaal of de wijziging veiligheid, architectuur, configuratie of plan raakt.
3. Pas code en tests aan.
4. Werk README/docs bij.
5. Werk **de actuele planstatus in dit bestand** automatisch bij als het plan,
   een fase of een belangrijke beperking verandert. Wijzig spelregels alleen
   na expliciete goedkeuring.
6. Werk `CHANGELOG.md` bij en verhoog de versie volgens het bestaande beleid.
7. Draai de relevante checks volgens §5; draai de volledige suite lokaal alleen
   bij grote of risicovolle wijzigingen.
8. Synchroniseer `ha-app/src` en controleer de diff.

### Automatische planstatus, regels alleen na goedkeuring

De agent werkt **sectie 3 automatisch** bij wanneer:

- een fase of roadmapitem start of klaar is;
- een feature bewust wordt verwijderd of uitgeschakeld;
- de gedeelde configuratie/credentials wijzigen;
- een nieuwe plugin of integratie wordt toegevoegd;
- een bekende beperking verdwijnt of ontstaat;
- de versie in de planstatus niet meer klopt.

De agent past **spelregels buiten sectie 3** pas aan na expliciete goedkeuring
van de gebruiker. Zonder goedkeuring blijven die regels staan en meldt de agent
dat de spelregels mogelijk verouderd zijn.

## 8. Definition of done

Een taak is pas klaar als:

- [ ] de gevraagde functionaliteit werkt;
- [ ] veiligheidsgedrag expliciet is overdacht;
- [ ] relevante tests en checks groen zijn; volledige suite groen in CI
  (lokaal bij grote wijzigingen);
- [ ] README/docs zijn bijgewerkt;
- [ ] de planstatus in `AGENTS.md` is automatisch bijgewerkt;
- [ ] een wijziging aan de spelregels is voorgelegd en goedgekeurd;
- [ ] `CHANGELOG.md` en versie zijn bijgewerkt;
- [ ] de HA App-bron is gesynchroniseerd;
- [ ] de uiteindelijke diff is gecontroleerd.
