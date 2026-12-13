# KD Energy Control

**Modulair Nederlands Home Energy Management System** — Docker-first en Home
Assistant App-ready.

KD Energy Control plant en stuurt huishoudelijke energie elke 5–15 minuten opnieuw met
Model Predictive Control (MPC). De optimizer minimaliseert netto euro's onder
Nederlandse tarieven: EPEX-kwartierprijzen, energiebelasting, btw,
terugleververgoeding, terugleverkosten en het einde van de salderingsregeling op
1 januari 2027. Een aparte veiligheidslus van 1 seconde bewaakt de hoofdzekering,
onafhankelijk van de solver.

> **Realistische status:** de kern — prijzen, planning, veiligheidslus, grootboek en
> EV-administratie — is getest. Verschillende hardwarekoppelingen zijn dat niet of
> niet op elke firmware. De Solis-, Zigbee2MQTT- en MQTT-exportfuncties zijn nieuw en
> nog niet op echte hardware getest. Lees [Status en beperkingen](#status-en-beperkingen)
> voordat je dit als productiebesturing inzet.

![Overzicht van het dashboard](docs/images/overview.png)

## Kernfuncties

| Laag | Wat het doet |
|---|---|
| **Prijzen** | epexprijzen.nl open API, 15-minuten- en uurcontracten, of handmatig vast; 2026/2027-belastingtabellen, saldering t/m 2026, terugleververgoeding en terugleverkosten. |
| **MPC / MILP** | CVXPY + HiGHS met kwartieren, batterij-SoC, EV-minimumstroom, warmtepomp, zekeringgrens, curtailment en acht presets (kosten, eigen zon, zelfvoorzienend, piek, comfort, back-up, accu sparen, max-power arbitrage). De planner leert een per-woning baseloadprofiel. Bij een time-out gebruikt hij een haalbare incumbent; alleen bij falen of infeasibility volgt de heuristische fallback. |
| **Veiligheid** | 1s Dynamic Load Balancing op P1-fasestromen, write-throttling, dead-man's switch, veilige terugval en een aparte safe mode. |
| **Grootboek** | SQLite (optioneel PostgreSQL), kwartierallocatie naar net/zon/batterij, kosten per apparaat, dag- en maandrapportages. |
| **EV, laadvergoeding & ERE** | Vijf laadmodi (uit, PV, PV+min, Slim, Snel) met één EV-controller: PV-hysterese en optionele fasewissel zoals EVCC (zonder sessiepauze), Slim laat de planner het laadvenster bepalen en Snel maakt maximaal vermogen beschikbaar. RAEDIAN/Alfen-laadsessies met MID-meterstanden, integrale kostprijs, E-Flux-laadvergoeding en een Joulo-ERE-jaaroverzicht. |
| **PV en voorspelling** | Optionele Open-Meteo forecast voor PV (global tilted irradiance) en temperatuur, met cache en fallback. Zonder forecast: actuele meting en het geleerde profiel. |
| **Home Assistant** | MQTT-export met discovery voor EV-sensoren; MQTT-bridge voor Zigbee2MQTT-stekkers, schakelaars en meters; REST-bridge voor bestaande HA-integraties. |
| **Hardware** | HomeWizard P1, DSMR P1, RAEDIAN, Alfen, Deye, Solis, Marstek, Weheat, Zigbee2MQTT, generieke Modbus en SG-Ready. |
| **Plugins** | Apparaatkoppelingen zitten in een eigen pluginmap met manifest en setupwizard. |
| **Inbedding** | Eén container met webinterface, `docker compose` en dezelfde image als Home Assistant App met Ingress. |

## Belangrijkste wijzigingen in 1.91–1.96

- **Solis-plugin** voor S5/S6 hybride omvormers, 1- en 3-fase, via Modbus TCP of
  RS485. Remote Dispatch alleen na `34502 = 0xAA55`; legacy RC is experimenteel.
- **Home Assistant-entiteitpicker** voor slimme stekkers: kies een HA-apparaat en
  map vermogen, energie en schakelaar.
- **Gedeelde Home Assistant-verbinding** met één URL en token voor auto-SoC,
  Weheat en de entiteitpicker.
- **Geen PV-provideraanroep** meer wanneer er geen PV-dak is geconfigureerd.
- **Universele Home Assistant-adapter** die één HA-verbinding en meerdere
  assets met eigen entitymapping kan lezen.
- **Meerdere HA-apparaten toevoegen** aan dezelfde universele adapter.
- **Automatische migratie** van oude `ha_bridge`-, `weheat`- en
  `ha_entity`-adapters naar de universele adapter.
- **Weheat blijft als merk zichtbaar** in de warmtepompwizard, maar gebruikt
  achter de schermen de universele HA-adapter.
- **Zigbee2MQTT-plugin** voor slimme stekkers, schakelaars en energiemeters.
- **MQTT-export met Home Assistant Discovery** voor EV-laadpalen.
- **Optionele PV-, weer- en temperatuurvoorspellingen** via Open-Meteo, met fallback.
- **Salderings- en arbitrage-instellingen** in het normale tariefscherm.
- **Sessiedetail** met samenvatting, grafiek, fase-tabel en ingeklapte ruwe metingen.
- De voorspelling-tab configureert Open-Meteo, PV-systeem en locatie; de planner gebruikt de forecast alleen als die beschikbaar en vers is.

Zie [CHANGELOG.md](CHANGELOG.md) voor de volledige historie.

## Snel starten met Docker

```bash
git clone https://github.com/boronz/KD-Energy-Control.git
cd KD-Energy-Control
cp .env.example .env          # optioneel: stel HEMS_AUTH_TOKEN in
docker compose up -d --build
```

Open <http://localhost:8099>. De app start zonder apparaten: eerst doorloop je de
prijsbron-wizard, daarna voeg je bijvoorbeeld een HomeWizard P1-meter toe via
**Instellingen → Algemeen → Netmeter toevoegen** (of **Slimme stekker**).

```bash
docker compose logs -f hems
docker compose down
```

Gegevens staan in `./data` (`config.json`, `hems.db`, `logs/`, `exports/`). Maak hier
een back-up van. De simulator is alleen bedoeld voor ontwikkeling en tests.

## Home Assistant App

De repository is een **self-contained Home Assistant App-repository**. De App-image
wordt door GitHub Actions multi-arch (amd64/aarch64) gebouwd en naar GitHub
Container Registry gepubliceerd; Home Assistant pulled de kant-en-klare image bij
een update in plaats van lokaal te bouwen. Dat maakt updates snel en voorkomt dat
de Docker-buildcache op de HA-machine volloopt. Lokaal bouwen kan nog via
`scripts/stage_ha_app.sh` (dat de `image:`-regel voor de lokale build verwijdert).

### Installeren

1. Open Home Assistant → **Instellingen → Add-ons → Add-on Store**.
2. Klik rechtsboven op **⋮ → Repositories**.
3. Voeg toe: `https://github.com/boronz/KD-Energy-Control`.
4. Zoek **KD Energy Control** en kies **Installeren**.
5. Start de App en open hem via het zijpaneel (Ingress).

Een update duurt normaal 1–2 minuten (image pullen in plaats van lokaal bouwen).

### Update niet zichtbaar?

De App-image wordt door GitHub Actions gebouwd en naar GHCR gepubliceerd. Supervisor
ververst zijn repository-cache niet altijd direct. Als een nieuwe versie niet in de
Add-on Store verschijnt:

1. Add-on Store → **⋮ → Check for updates** (of via SSH: `ha store reload`);
2. Nog steeds niet? `ha supervisor restart` ververst de repository- en App-metadata.
   De draaiende Apps blijven daarbij gewoon draaien.

Een update bouwt de App niet meer lokaal: Supervisor pullt
`ghcr.io/boronz/kd-energy-control-addon:<versie>`. Daardoor groeit de
Docker-buildcache op de HA-machine niet meer.

### App-opties

| Optie | Betekenis |
|---|---|
| `log_level` | Logniveau (`debug`, `info`, `warning`, `error`). |
| `safe_mode` | Blokkeert schrijfacties naar apparaten. |
| `admin_password` | Optionele beheerderscode bovenop Ingress. |

De App-opties worden alleen bij de eerste installatie toegepast. Daarna is
`/data/config.json` leidend. Wijzigingen aan apparaten, tarieven en strategie doe je
via de webinterface.

### Updaten en verwijderen

Na een nieuwe commit op `main`: **Add-on Store → ⋮ → Check for updates → Bijwerken**.
`/data` blijft bewaard. Een adapter of apparaat verwijderen kan via
**Instellingen → Apparaten & adapters**; adapters worden waar mogelijk direct live
herladen.

## Architectuur in één oogopslag

```text
                         ┌────────────────────────────────────────────┐
                         │ Home Assistant (optioneel)                 │
                         │ Ingress · MQTT · REST-bridge               │
                         └───────────────────────▲────────────────────┘
                                                 │ REST / MQTT
┌────────────────────────────────────────────────┴──────────────────────────────┐
│ KD Energy Control container (Docker / HA App)                                │
│                                                                               │
│  plugins/                runtime/              core/                          │
│  P1 / DSMR ──────────►   1s veiligheidslus ──► prijzen (2026/2027, DST)       │
│  RAEDIAN / Alfen ────►   MPC-lus ────────────► actuele meting / 0 W PV       │
│  Deye / Solis ───────►   dead-man/watchdog ──► optimizer (CVXPY/HiGHS)        │
│  Zigbee2MQTT ────────►   command gate ───────► grootboek (SQLite/Postgres)    │
│  HA-bridge ──────────►   MQTT-export ────────► EV/MID/ERE + CSV/PDF           │
│                                                                               │
│  FastAPI · Nederlandstalige webinterface · /api · /ws/status                  │
└───────────────────────────────────────────────────────────────────────────────┘
```

Diepere uitwerking: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md). De
ontwerprichting voor de adaptieve planner staat in
[`docs/ADR-002-adaptive-planner.md`](docs/ADR-002-adaptive-planner.md).

## Hardware en integraties

| Apparaat | Protocol | Status en bijzonderheden |
|---|---|---|
| Slimme meter | HomeWizard P1 API v1/v2, DSMR 5.0 P1 serieel of TCP | Read-only; levert fasecurrenten voor de 1s-veiligheidslus. |
| EV-laadpaal | RAEDIAN, Alfen | Via hun eigen koppeling; vijf laadmodi met planner-gestuurd Slim. OCPP is voorlopig uit de codebase verwijderd. |
| Deye hybride | Solarman V5 of Modbus TCP | 3-fase LV/HV; Remote Mode met whitelist en watchdog. |
| Solis hybride | Modbus TCP of RS485 (9600 8N1) | S5/S6, 1- en 3-fase. Remote Dispatch alleen bij `34502 = 0xAA55`; nog niet op echte hardware getest. |
| Marstek | Open API (UDP) of Modbus TCP/RTU | Bestaande koppeling; controleer firmware en registers per model. |
| Warmtepomp | Weheat via HA, SG-Ready of Modbus | Weheat wordt via de HA-bridge gelezen; sturen alleen via SG-Ready/Modbus. |
| Zigbee2MQTT | MQTT | Slimme stekkers, schakelaars en meters. Handmatige friendly name; nog niet op echte apparaten getest. |
| Home Assistant entiteit | REST | Kies een HA-apparaat en map zelf vermogen, energie en schakelaar. Nieuwe plugin; nog niet op echte apparaten getest. |
| Overige Modbus | Modbus TCP/RTU | Generieke adapter; registers moeten per apparaat worden ingevuld. |
| Home Assistant | REST/WebSocket en MQTT | Bridge leest HA-integraties; MQTT-export publiceert EV-sensoren. |

De Solis- en Zigbee2MQTT-plugins hebben een eigen setupwizard. Zie
[`docs/SOLIS.md`](docs/SOLIS.md), [`docs/ZIGBEE2MQTT.md`](docs/ZIGBEE2MQTT.md) en
[`docs/PLUGINS.md`](docs/PLUGINS.md).

## Home Assistant en MQTT

### Gedeelde Home Assistant-verbinding

Onder **Instellingen → Home Assistant** staat één gedeelde HA-URL, token en
TLS-instelling. Die wordt gebruikt voor:

- de auto-SoC;
- de Home Assistant-entiteitpicker;
- de Weheat-koppeling;
- nieuwe universele HA-apparaten.

Weheat heeft **geen eigen selfservice-API** en werkt alleen via de Home
Assistant-integratie. Zonder HA-URL en token kan een Weheat-warmtepomp niet
worden toegevoegd; gebruik dan een SG-Ready- of Modbus-koppeling als het model
dat ondersteunt.

Bestaande adapters bewaren nog hun eigen kopie van de credentials. De gedeelde
waarden worden bij het laden uit die adapters gemigreerd en bij nieuwe
koppelingen vooringevuld. Volledige omzetting naar één universele HA-adapter
is nog niet uitgevoerd.

### Van HEMS naar Home Assistant

De app kan EV-sensoren publiceren via **MQTT Discovery**. Home Assistant maakt de
entiteiten automatisch aan. Beschikbaar zijn onder meer:

- EV-laadvermogen;
- totale en dagelijkse EV-energie;
- sessie-energie en sessiekosten;
- SOC;
- laadstatus;
- beschikbaarheid.

De totale energieteller is bruikbaar in het Home Assistant Energy Dashboard.
Configuratie: **Instellingen → Home Assistant**. Zie
[`docs/HA_MQTT.md`](docs/HA_MQTT.md).

### Home Assistant-entiteitpicker

Voor apparaten die al in Home Assistant zichtbaar zijn — bijvoorbeeld via
Zigbee2MQTT — kies je **Home Assistant entiteit** in plaats van de directe
MQTT-plugin. De wizard haalt de apparaten op en laat je de vermogens-,
energie- en schakelaarentiteit kiezen. Zie
[`docs/HA_ENTITY.md`](docs/HA_ENTITY.md).

### Van Zigbee2MQTT naar de HEMS

Zigbee2MQTT-apparaten voeg je toe via **Instellingen → Algemeen → Slimme
stekker → Zigbee2MQTT**. De plugin leest standaard:

```text
zigbee2mqtt/<friendly_name>
```

met velden als `state`, `power`, `energy`, `voltage` en `current`. Afwijkende
veldnamen zijn instelbaar. Schakelbare apparaten verschijnen op het Overzicht en
kunnen daar aan/uit. Let op: elke adapter heeft eigen brokervelden; bij veel
Zigbee-apparaten herhaal je de brokergegevens per apparaat.

### Bestaande Home Assistant-integraties

De HA-bridge leest integraties via de REST- en WebSocket-API en mapt automatisch
Weheat-entiteiten. Dit is geen generieke motor om willekeurige HA-entiteiten te
besturen; daarvoor moet de mapping worden uitgebreid.

## Tarieven en saldering

De standaardprijsbron is de open API van **epexprijzen.nl**. De tariefmotor splitst
de all-in prijs uit in marktprijs, energiebelasting, btw, leveranciersopslag en
teruglevercomponenten.

```text
inkoop  = (marktprijs excl. btw + leveranciersopslag + inkoopkosten
           + energiebelasting excl. btw) × (1 + btw)
verkoop = marktprijs + terugleververgoeding − terugleverkosten
```

- **2026:** energiebelasting stroom € 0,1108/kWh incl. btw.
- **2027 (voorstel):** € 0,1065/kWh.
- **Saldering** stopt op 1 januari 2027 00:00 lokale tijd.
- **Dynamische saldering** staat standaard aan voor nieuwe configuraties. De engine
  benadert jaarlijkse netting per kwartier; de jaarcap wordt niet per kwartier
  afgekapt.
- **Terugleverkosten** worden van de verkoopprijs afgetrokken.
- **Netladen** vereist zowel `battery.allow_grid_charge` als
  `battery.grid_charge_tax_ack`.

De tariefmotor werkt intern in UTC, zodat zomer- en wintertijd correct 92
respectievelijk 100 kwartieren opleveren.

## Webinterface

| Tab | Inhoud |
|---|---|
| Overzicht | "Nu"-kaart met actie, vijf metingen en fasestromen; uurplan-matrix voor 24 uur; grootboek en commando's naast elkaar; rail met veiligheidslus, waarom-dit-kwartier, presetvergelijking, taken en waarschuwingen. |
| Plan | Kwartierplan komende 24 uur als gestapelde balkgrafiek per apparaat (met schakelbare reeksen, zoom voor detail, vaste zekering-schaal, prijsniveau-gradient, prijs- en SoC-lijnen en een hover-tooltip), solver en verwachte kosten in de kop, per-asset-tabel met aandeel, kosten en reden, uitvoering van de laatste vier kwartieren (plan versus werkelijk), kwartierdetails en een analyseblok. De rail toont de volgende solve, actieve planregels, presetvergelijking en waarschuwingen. |
| Grootboek | Boekingen per kwartier met tijd, omschrijving, tegenpartij, richting, energie en kosten; samenvatting per periode inclusief EV-laadvergoeding en ERE; verdeling per categorie; plan-stijl energieverloop (bestemming boven, bron onder) met prijs- en SoC-lijn; kostenverloop, periodeoverzicht, benchmark en tariefopbouw. |
| Taken | Drieluik met de regels en sjablonen links, het canvas met Ja/Nee/Onbekend-vertakkingen in het midden en de inspector rechts; simuleren, activeren, importeren en exporteren. |
| Apparaten | Laadpaal: hero met live status en vijf laadmodi, sessie- en vergoedingscijfers, sessies en detail, E-Flux/ERE in de rail. Warmtepomp: live bedrijf, vermogen/COP, plan-stijl grafiek met warmte boven en elektriciteit onder, temperaturen en techniek. |
| Systeem | Adaptergezondheid, meetkwaliteit, control-plane, audit, diagnostiek en back-up/restore. |
| Instellingen | Gegroepeerde tabs: Algemeen, Net & beveiliging, Energie & tarieven, Batterij, Laadpaal, Auto's, Warmtepomp, Planning, Apparaten & adapters, Koppelingen en Laadvergoeding & ERE. Apparaatconfiguratie staat onder de betreffende tab of Apparaten & adapters; een HA/Weheat-warmtepomp verschijnt onder Warmtepomp. Gevorderde opties zitten ingeklapt; wijzigingen hebben een sticky opslaanbalk, dirty-indicator en undo. |

De hoofdnavigatie groepeert Plan/Grootboek onder **Energie** en Taken/Systeem/Instellingen onder **Beheer**, met een tandwiel-snelkoppeling naar Instellingen. De interface is een licht designsysteem (warm neutraal, groen accent, 4px-raster)
met een vaste topbar en per scherm een hoofdkolom met een rail van 360px. Er is
geen themakeuze meer: de donkere variant is vervallen.

De interface gebruikt relatieve paden en werkt onder HA Ingress. Er zijn geen
externe CDN's of buildstappen nodig.

## Taken (beta)

Op de tab **Taken** stel je zelf regels samen zonder code, op een visueel
canvas met kaarten en vertakkingen. Je sleept kaarten, verbindt ze en kiest per
voorwaarde **Ja**, **Nee** of **Onbekend**. Een **beleid** geldt zolang de route klopt; een
**gebeurtenis** start bij één `Als`-kaart en vuurt één keer. De kaartcatalogus
komt uit de capabilities van de plugins, dus een nieuwe plugin krijgt
automatisch de bijbehorende kaarten. Taken zijn als YAML te importeren en te
exporteren, zodat je ze kunt delen of versiebeheren.

Voorbeeld: *zolang de auto op snel laden staat en de stroom duur is, mag de
accu de auto niet ondersteunen*. Dat is een planner-randvoorwaarde, geen
setpoint: de MILP houdt er bij de volgende solve rekening mee.

De functie staat achter `features.tasks` en is standaard uit. Zie
[`docs/TASKS.md`](docs/TASKS.md) voor de kaarten, voorbeelden, veiligheid en
het toevoegen van een nieuwe kaart. Het ontwerp staat in
[`docs/adr/ADR-004-tasks.md`](docs/adr/ADR-004-tasks.md).

## API

Belangrijkste endpoints (volledig overzicht in [`docs/API.md`](docs/API.md)):

```text
GET  /api/health                  GET  /api/status
GET  /api/config                  PUT  /api/config
GET  /api/prices                  GET  /api/plan
POST /api/plan/run                GET  /api/devices
GET  /api/ledger/summary          GET  /api/ledger/overview
GET  /api/ev/sessions             GET  /api/ev/declaration
GET  /api/ev/declaration.csv      GET  /api/ev/declaration.pdf
POST /api/devices/{id}/command
POST /api/mqtt/test               GET  /api/mqtt/status
GET  /api/tasks                   POST /api/tasks
GET  /api/tasks/catalog           POST /api/tasks/test
WS   /ws/status
```

## EV, laadvergoeding en ERE

De EV-laag gebruikt één state machine. `fast` maakt altijd de maximale
laadstroom beschikbaar; Tibber en de auto bepalen start en stop. `pv` en
`min_pv` starten zelf op PV-overschot en `smart` volgt de laadblokken van de
planner. Tijdens een EV-sessie volgt de thuisaccu het planner-target buiten de
local CT-loop, zodat de accu niet automatisch voor de EV ontlaadt. Na de sessie
keert HEMS direct terug naar CT/plan.

Het grootboek koppelt een sessie aan tag/voertuig, bewaart MID-meterstanden en
MeterValues en berekent de integrale kostprijs: variabele stroomkosten naar herkomst
(net/zon/batterij), energiebelasting en btw, plus een naar rato aandeel vaste kosten.
De laadvergoeding verlaagt de kostprijs alleen bij integrale kostenvergoeding.

De ERE-koppeling met Joulo leest de ERE-positie, openstaande verkopen en marktprijs.
Er worden geen ERE-boekingen automatisch uitgevoerd.

Dit is administratieve ondersteuning, geen fiscaal advies. Controleer de actuele
Belastingdienst-kaders en de ERE-voorwaarden.

## Ontwikkelen en testen

```bash
uv sync --extra dev
uv run ruff check hems tests
uv run mypy hems
uv run pytest
```

Lokale ontwikkelserver:

```bash
HEMS_DATA_DIR=./data/dev uv run hems
```

Voor data-inspectie tijdens de bouw is er een tijdelijke, read-only dev-API met
OpenAPI-specificatie. Hij staat standaard uit en vereist een beheerderstoken:

```bash
HEMS_DEV_API=1 HEMS_AUTH_TOKEN=kies-een-lang-token \
HEMS_DATA_DIR=./data/dev uv run hems
```

De specificatie staat op `/api/dev/openapi.json`; zie
[`docs/DEV_API.md`](docs/DEV_API.md) voor endpoints, beveiliging en het
verwijderen bij een release. Het ontwerp voor de adaptieve planner staat in
[`docs/ADR-002-adaptive-planner.md`](docs/ADR-002-adaptive-planner.md).

De testsuite dekt onder meer:

- 92/96/100-kwartierdagen en de salderingsgrens;
- 2026/2027-belastingberekening en terugleveringsondergrens;
- MILP-accu-arbitrage, EV-minimumstroom, piekbewaking en fallback;
- DSMR-parsing/CRC en write-throttling;
- grootboekintegratie, EV-kostprijs, laadvergoeding, ERE en PDF/CSV-export;
- Solis-registerdecodering en Remote-Dispatch-encoding;
- MQTT-discovery en Zigbee2MQTT-payloads;
- API-endpoints en statische bestanden.

De optionele forecastlaag gebruikt Open-Meteo (geen API-key) voor temperatuur
en global tilted irradiance. De planner gebruikt de forecast alleen als die
beschikbaar en vers is; anders valt hij terug op de actuele meting en het
geleerde profiel. Het ontwerp staat in
[`docs/ADR-002-adaptive-planner.md`](docs/ADR-002-adaptive-planner.md).

## Status en beperkingen

Dit is een werkende basis, **geen volledig gevalideerd consumentenproduct**. De
belangrijkste beperkingen:

### Nog niet op echte hardware getest

- **Solis S5/S6**: registerprofiel, Remote Dispatch, failsafe en readback zijn nog
  niet op een echte omvormer bevestigd.
- **Zigbee2MQTT**: nog niet met echte stekkers, schakelaars of meters getest.
- **MQTT-export**: nog niet tegen een live Home Assistant-broker getest.
- **Solis legacy RC**: alleen voor oude S5-firmware, experimenteel en niet aanbevolen
  voor continue sturing.

### Bewust beperkt

- De MQTT-export publiceert **alleen EV-sensoren**, niet alle apparaten of kosten.
- Zigbee2MQTT voegt **één apparaat per adapter** toe en heeft **geen automatische
  apparaatdiscovery**; je vult de friendly name handmatig in.
- Zigbee2MQTT ondersteunt alleen de standaard state/power/energy-velden of handmatig
  ingestelde veldnamen. Scenes, groepen en apparaatspecifieke functies ontbreken.
- De bestaande HA-bridge mapt alleen Weheat automatisch. Voor stekkers gebruik je
  de aparte Home Assistant-entiteitpicker met handmatige veldkeuze.
- **De forecastlaag is optioneel en nog niet op lange historie gevalideerd.**
  Open-Meteo levert uurwaarden; de planner interpoleert die naar kwartieren.
  Zonder locatie, providerfout of stale cache valt de planner terug op de
  actuele meting en het geleerde PV-/baseloadprofiel.
- De PV-forecast gebruikt een eenvoudig GTI-model met systeemverlies en
  temperatuurcorrectie; het is geen gevalideerde zonne-energiemodel op
  paneelniveau.
- De warmtepomp modellering dekt ruimteverwarming; tapwater wordt niet onderbroken.
- De salderingsjaarcap wordt niet per kwartier afgekapt. Bij een bijna volle
  salderingsruimte of netto export kan de planning optimistischer zijn dan de
  werkelijkheid.
- OCPP is voorlopig uit de codebase verwijderd; later komt een correcte
  2.0.1-implementatie terug. Er is wel een admin/viewer-rol via token of beheerderscode.
- De generieke Modbus-adapter kan zonder registers starten maar levert dan geen data;
  registers raden is bewust niet toegestaan.
- Een externe EV die niet als actief autoprofiel bekend is, kan niet betrouwbaar aan
  een voertuig of SoC worden gekoppeld.

### Operationeel

- De app is geen vervanging voor de fabrieksveiligheid van omvormer, laadpaal of
  batterij. Gebruik safe mode en test setpoints eerst kleinschalig.
- Maak back-ups van `data/` en controleer na een update of adapters en
  MQTT-verbindingen weer online zijn.

Zie [`docs/OPERATIONS.md`](docs/OPERATIONS.md) voor back-up, logging, herstart en
probleemoplossing.

## Changelog

Zie [CHANGELOG.md](CHANGELOG.md).

## Licentie

MIT — zie [LICENSE](LICENSE).
