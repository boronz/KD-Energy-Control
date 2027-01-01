# KD Energy Control

**Modulair Nederlands Home Energy Management System** — Docker-first en Home
Assistant App-ready.

KD Energy Control plant en stuurt huishoudelijke energie elke 5–15 minuten
opnieuw met Model Predictive Control (MPC). De optimizer minimaliseert netto
euro's onder Nederlandse tarieven: EPEX-kwartierprijzen, energiebelasting, btw,
terugleververgoeding, terugleverkosten en de terugleverregels vanaf 2027. Een
aparte veiligheidslus van 1 seconde bewaakt de hoofdzekering,
onafhankelijk van de solver.

> **Status:** de kern — prijzen, planning, veiligheidslus, grootboek en
> EV-administratie — is getest. Niet elke hardwarekoppeling is op echte
> hardware gevalideerd. Lees [Status, beperkingen en open werk](docs/STATUS.md)
> voordat je dit als productiebesturing inzet.

![Overzicht van het dashboard](docs/images/overview.png)

## Kernfuncties

| Laag | Wat het doet |
|---|---|
| **Prijzen** | epexprijzen.nl open API, 15-minuten- en uurcontracten, of handmatig vast; 2026/2027-belastingtabellen, terugleververgoeding, terugleverkosten en leverancierscorrectie. |
| **MPC / MILP** | CVXPY + HiGHS met kwartieren, batterij-SoC, EV-minimumstroom, warmtepomp, zekeringgrens en curtailment. Drie planner-modi: kostenminimalisatie, zelfconsumptie en uit. De planner leert een per-woning baseloadprofiel. Bij een time-out gebruikt hij een haalbare incumbent; alleen bij falen of infeasibility volgt de heuristische fallback. |
| **Veiligheid** | 1s Dynamic Load Balancing op P1-fasestromen (P1 primair, Deye-CT fallback), curve-DLB, write-throttling, dead-man's switch, veilige terugval en een aparte safe mode. DLB en noodafschakeling sturen alleen EV en batterij; stekkers en warmtepomp schakel je via Taken. |
| **Grootboek** | SQLite (optioneel PostgreSQL), kwartierallocatie naar net/zon/batterij, kosten per apparaat, dag- en maandrapportages. |
| **Energiehuis** | Volledig overzichtsbeeld van de woning: PV, net, accu, EV, warmtepomp en individuele slimme stekkers met actuele stromen, dagtotalen en tekstwolken; apparatenpaneel met restpost "Overige apparaten". Alleen geconfigureerde onderdelen verschijnen. |
| **EV, laadvergoeding & ERE** | Vijf laadmodi (uit, PV, PV+min, Slim, Snel) met één EV-controller: PV-hysterese en optionele fasewissel zoals EVCC (zonder sessiepauze). Slim laat de planner het laadvenster bepalen en Snel maakt maximaal vermogen beschikbaar. RAEDIAN/Alfen-laadsessies met MID-meterstanden, integrale kostprijs, E-Flux-laadvergoeding en een Joulo-ERE-jaaroverzicht. |
| **PV en voorspelling** | Optionele Open-Meteo-forecast voor PV (global tilted irradiance) en temperatuur, met cache en fallback. Zonder forecast: actuele meting en het geleerde profiel. |
| **Home Assistant** | MQTT-export met discovery voor EV-sensoren; MQTT-bridge voor Zigbee2MQTT-stekkers, schakelaars en meters; REST-bridge voor bestaande HA-integraties. |
| **Hardware** | HomeWizard P1, DSMR P1, RAEDIAN, Alfen, Deye, Solis, Marstek, Weheat, Zigbee2MQTT, generieke Modbus en SG-Ready. |
| **Plugins** | Apparaatkoppelingen zitten in een eigen pluginmap met manifest en setupwizard. |
| **Inbedding** | Eén container met webinterface, `docker compose` en dezelfde image als Home Assistant App met Ingress. |

## Snel starten met Docker

```bash
git clone https://github.com/boronz/KD-Energy-Control.git
cd KD-Energy-Control
cp .env.example .env          # optioneel: stel HEMS_AUTH_TOKEN in
docker compose up -d --build
```

Open <http://localhost:8099>. De app start zonder apparaten: eerst doorloop je de
prijsbron-wizard, daarna voeg je bijvoorbeeld een HomeWizard P1-meter toe via
**Instellingen → Net & beveiliging → Netmeter toevoegen**.

```bash
docker compose logs -f hems
docker compose down
```

Gegevens staan in `./data` (`config.json`, `hems.db`, `logs/`, `exports/`). Maak
hier een back-up van. De simulator is alleen bedoeld voor ontwikkeling en tests.

## Home Assistant App

De repository is een **self-contained Home Assistant App-repository**. De
App-image wordt door GitHub Actions multi-arch (amd64/aarch64) gebouwd en naar
GitHub Container Registry gepubliceerd als
`ghcr.io/boronz/kd-energy-control-addon:<versie>`. Home Assistant haalt de
kant-en-klare image bij een update op in plaats van lokaal te bouwen. Dat maakt
updates snel en voorkomt dat de Docker-buildcache op de HA-machine volloopt.
Lokaal bouwen kan nog via `scripts/stage_ha_app.sh`; dat script verwijdert de
`image:`-regel zodat Supervisor de Dockerfile gebruikt.

### Installeren

1. Open Home Assistant → **Instellingen → Add-ons → Add-on Store**.
2. Klik rechtsboven op **⋮ → Repositories**.
3. Voeg toe: `https://github.com/boronz/KD-Energy-Control`.
4. Zoek **KD Energy Control** en kies **Installeren**.
5. Start de App en open hem via het zijpaneel (Ingress).

Een update duurt normaal 1–2 minuten (image pullen in plaats van lokaal bouwen).

### Update niet zichtbaar?

De App-image wordt door GitHub Actions gebouwd en naar GHCR gepubliceerd.
Supervisor ververst zijn repository-cache niet altijd direct. Als een nieuwe
versie niet in de Add-on Store verschijnt:

1. Add-on Store → **⋮ → Check for updates** (of via SSH: `ha store reload`);
2. Nog steeds niet? `ha supervisor restart` ververst de repository- en
   App-metadata. De draaiende Apps blijven daarbij gewoon draaien.

### App-opties

De Supervisor-opties worden bij elke start toegepast. Zodra
`/data/config.json` bestaat, is de webinterface leidend voor de inhoudelijke
configuratie; de opties hieronder blijven wel werken voor logging, beveiliging
en de directe poort.

| Optie | Betekenis |
|---|---|
| `log_level` | Logniveau (`debug`, `info`, `warning`, `error`). |
| `safe_mode` | Blokkeert schrijfacties naar apparaten. |
| `admin_password` | Optionele beheerderscode bovenop Ingress. |
| `dev_api` | Schakelt de tijdelijke read-only dev-API in; vereist `admin_password`. |
| `direct_api` | Publiceert de directe API-poort 8098; standaard geblokkeerd. |

Zie [INSTALL_HA_APP.md](docs/INSTALL_HA_APP.md) voor installatie, poorten en
probleemoplossing.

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
│  RAEDIAN / Alfen ────►   MPC-lus ────────────► actuele meting / forecast      │
│  Deye / Solis ───────►   dead-man/watchdog ──► optimizer (CVXPY/HiGHS)        │
│  Zigbee2MQTT ────────►   command gate ───────► grootboek (SQLite/Postgres)    │
│  HA-bridge ──────────►   MQTT-export ────────► EV/MID/ERE + CSV/PDF           │
│                                                                               │
│  FastAPI · Nederlandstalige webinterface · /api · /ws/status                  │
└───────────────────────────────────────────────────────────────────────────────┘
```

Diepere uitwerking: [ARCHITECTURE.md](docs/ARCHITECTURE.md) en
[PLANNER.md](docs/PLANNER.md). Het ontwerp voor de adaptieve planner staat in
[ADR-007](docs/adr/ADR-007-adaptive-planner.md).

## Hardware en integraties

| Apparaat | Protocol | Status en bijzonderheden |
|---|---|---|
| Slimme meter | HomeWizard P1 API v1/v2, DSMR 5.0 P1 serieel of TCP | **Werkend.** Read-only; levert fasecurrenten voor de 1s-veiligheidslus. |
| EV-laadpaal | RAEDIAN, Alfen | RAEDIAN is live getest; Alfen is beperkt gevalideerd. Vijf laadmodi met planner-gestuurd Slim. OCPP is niet aanwezig. |
| Deye hybride | Solarman V5 of Modbus TCP | **Werkend, live getest.** 3-fase LV/HV; Remote Mode met whitelist en watchdog. |
| Solis hybride | Modbus TCP of RS485 (9600 8N1) | **Niet op hardware gevalideerd.** S5/S6, 1- en 3-fase. Remote Dispatch alleen bij `34502 = 0xAA55`; legacy RC is experimenteel. |
| Marstek | Open API (UDP) of Modbus TCP/RTU | **Niet op hardware gevalideerd.** Open API en Modbus zijn gesimuleerd getest. |
| Warmtepomp | Weheat via HA, SG-Ready of Modbus | **Werkend/beperkt.** Weheat is alleen-lezen; sturen alleen via SG-Ready of Modbus. SG-Ready heeft geen hardwarefeedback. |
| Zigbee2MQTT | MQTT | **Niet op hardware gevalideerd.** Slimme stekkers, schakelaars en meters; handmatige friendly name. |
| Home Assistant entiteit | REST | **Niet op hardware gevalideerd.** Kies een HA-apparaat en map zelf vermogen, energie en schakelaar. |
| Overige Modbus | Modbus TCP/RTU | **Werkend.** Generieke adapter; registers moeten per apparaat worden ingevuld. |
| Home Assistant | REST/WebSocket en MQTT | **Werkend.** Bridge leest HA-integraties; MQTT-export publiceert EV-sensoren. |

De Solis- en Zigbee2MQTT-plugins hebben een eigen setupwizard. Zie
[SOLIS.md](docs/SOLIS.md), [ZIGBEE2MQTT.md](docs/ZIGBEE2MQTT.md),
[DEYE.md](docs/DEYE.md), [MARSTEK.md](docs/MARSTEK.md) en
[PLUGINS.md](docs/PLUGINS.md).

## Home Assistant en MQTT

### Gedeelde Home Assistant-verbinding

Onder **Instellingen → Koppelingen** staat één gedeelde HA-URL, token en
TLS-instelling. Die wordt gebruikt voor:

- de auto-SoC;
- de Home Assistant-entiteitpicker;
- de Weheat-koppeling;
- nieuwe universele HA-apparaten.

Weheat heeft **geen eigen selfservice-API** en werkt alleen via de Home
Assistant-integratie. Zonder HA-URL en token kan een Weheat-warmtepomp niet
worden toegevoegd; gebruik dan een SG-Ready- of Modbus-koppeling als het model
dat ondersteunt.

Als de gedeelde Home Assistant-URL en het token onder **Koppelingen** al zijn
ingevuld, slaat de apparaatwizard de credentialstap over en gebruikt hij die
verbinding. De Weheat-wizard filtert vervolgens automatisch op
Weheat-apparaten.

Bestaande `ha_bridge`-, `weheat`- en `ha_entity`-adapters worden bij het laden
gemigreerd naar de gedeelde HA-verbinding. Nieuwe installaties gebruiken de
universele `homeassistant`-adapter of de merkspecifieke Weheat-plugin.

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
Configuratie: **Instellingen → Koppelingen**. Zie
[HA_MQTT.md](docs/HA_MQTT.md).

### Home Assistant-entiteitpicker

Voor apparaten die al in Home Assistant zichtbaar zijn — bijvoorbeeld via
Zigbee2MQTT — kies je **Home Assistant entiteit** in plaats van de directe
MQTT-plugin. De wizard haalt de apparaten op en laat je de vermogens-,
energie- en schakelaarentiteit kiezen. Zie [HA_ENTITY.md](docs/HA_ENTITY.md).

### Van Zigbee2MQTT naar de HEMS

Zigbee2MQTT-apparaten voeg je toe via **Instellingen → Slimme apparaten → Slimme
stekker toevoegen → Zigbee2MQTT**. De plugin leest standaard:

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
besturen; daarvoor gebruik je de entiteitpicker of de universele HA-adapter.

## Tarieven en teruglevering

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
- **Geen saldering meer:** sinds 1 januari 2027 wordt teruglevering per kwartier
  verrekend tegen de terugleververgoeding.
- **Wettelijke minimumondergrens:** de terugleververgoeding is configureerbaar
  met `enforce_export_minimum` (50% van het kale leveringstarief).
- **Leverancierscorrectie:** zonder `tariffs.tax_correction = "supplier"`
  schakelt de planner batterij-export uit wanneer netladen aanstaat. De keuze
  kan later in 2027 alsnog worden aangezet.
- **Terugleverkosten** worden van de verkoopprijs afgetrokken.
- **Netladen** vereist zowel `battery.allow_grid_charge` als
  `battery.grid_charge_tax_ack`.

De tariefmotor werkt intern in UTC, zodat zomer- en wintertijd correct 92
respectievelijk 100 kwartieren opleveren.

## Webinterface

| Tab | Inhoud |
|---|---|
| Overzicht | "Nu"-kaart met actie, vijf metingen en fasestromen; uurplan-matrix voor 24 uur; Energiehuis-kaart met actuele stromen, tekstwolken en individuele apparaten (3/4/5 rijen, restpost "Overige apparaten"); grootboek en commando's naast elkaar; rail met veiligheidslus, waarom-dit-kwartier, vergelijking met geen slimme sturing, taken en waarschuwingen. |
| Plan | Kwartierplan komende 24 uur als gestapelde balkgrafiek per apparaat (met schakelbare reeksen, zoom voor detail, vaste zekering-schaal, prijsniveau-gradient, prijs- en SoC-lijnen en een hover-tooltip), solver en verwachte kosten in de kop, per-asset-tabel met aandeel, kosten en reden, uitvoering van de laatste vier kwartieren (plan versus werkelijk), kwartierdetails en een analyseblok. De rail toont de volgende solve, actieve planregels, de vergelijking met geen slimme sturing en waarschuwingen. |
| Grootboek | Boekingen per kwartier met tijd, omschrijving, tegenpartij, richting, energie en kosten; samenvatting per periode inclusief EV-laadvergoeding en ERE; verdeling per categorie; plan-stijl energieverloop (bestemming boven, bron onder) met prijs- en SoC-lijn; kostenverloop, periodeoverzicht, benchmark en tariefopbouw. |
| Taken | Drieluik met de regels en sjablonen links, het canvas met Ja/Nee/Onbekend-vertakkingen in het midden en de inspector rechts; simuleren, activeren, importeren en exporteren. Voorwaarden `Zekeringbewaking is actief` en `Noodafschakeling is actief` laten stekkers en een schakelbare warmtepomp per apparaat reageren op DLB of nood; de warmtepomp-node is alleen beschikbaar als die schakelbaar is. |
| Apparaten | Dropdown in de hoofdnavigatie met **Laadpaal** en **Warmtepomp**. Laadpaal: hero met live status en vijf laadmodi, sessie- en vergoedingscijfers, sessies en detail, E-Flux/ERE in de rail. Warmtepomp: live bedrijf, vermogen/COP, plan-stijl grafiek met warmte boven en elektriciteit onder, temperaturen en techniek. |
| Systeem | Adaptergezondheid, meetkwaliteit, control-plane, audit, diagnostiek en back-up/restore. |
| Instellingen | Elf tabs: Algemeen, Net & beveiliging, Energie & tarieven, Batterij, Laadpaal, Auto's, Warmtepomp, Slimme apparaten, Planning, Koppelingen en Laadvergoeding & ERE. Elk apparaat koppel je in zijn eigen tab: netmeter onder Net & beveiliging, accu/omvormer onder Batterij, laadpaal onder Laadpaal, auto onder Auto's, warmtepomp onder Warmtepomp en slimme stekkers/energiemonitoren onder Slimme apparaten. Een geconfigureerd apparaat verschijnt als **Huidige setup** met **Wijzig setup**. De configuratiewizard opent als **pop-up** boven de pagina; bij Home Assistant-stekkers en -energiemeters kies je daarin (of via **Wijzig setup** bij een bestaande adapter) handmatig de entiteiten voor vermogensmeting, energiemeting en schakelaar. Gevorderde adapters en discovery staan ingeklapt onder Koppelingen. Wijzigingen hebben een sticky opslaanbalk, dirty-indicator en undo. |

De hoofdnavigatie groepeert Plan/Grootboek onder **Energie** en
Taken/Systeem/Instellingen onder **Beheer**; **Apparaten** is een dropdown met
Laadpaal en Warmtepomp. Er is geen aparte subnavigatie op de apparatenpagina. De
interface is een licht designsysteem (warm neutraal, groen
accent, 4px-raster) met een vaste topbar en per scherm een hoofdkolom met een
rail van 360px. Er is geen themakeuze meer: de donkere variant is vervallen.

De interface gebruikt relatieve paden en werkt onder HA Ingress. Er zijn geen
externe CDN's of buildstappen nodig.

## Taken (beta)

Op de tab **Taken** stel je zelf regels samen zonder code, op een visueel
canvas met kaarten en vertakkingen. Je sleept kaarten, verbindt ze en kiest per
voorwaarde **Ja**, **Nee** of **Onbekend**. Een **beleid** geldt zolang de route klopt; een
**gebeurtenis** start bij één `Als`-kaart en vuurt één keer. De kaartcatalogus
is een gesloten set; de capabilities van de plugins bepalen welke kaarten
beschikbaar zijn. Taken zijn als YAML te importeren en te exporteren, zodat je ze
kunt delen of versiebeheren. De importdialoog in de webinterface ontbreekt nog;
importeren kan via de API.

Voorbeeld: *zolang de auto op snel laden staat en de stroom duur is, mag de
accu de auto niet ondersteunen*. Dat is een planner-randvoorwaarde, geen
setpoint: de MILP houdt er bij de volgende solve rekening mee.

De functie staat achter `features.tasks` en is standaard uit. Zie
[TASKS.md](docs/TASKS.md) voor de kaarten, voorbeelden, veiligheid en het
toevoegen van een nieuwe kaart. Het ontwerp staat in
[ADR-004](docs/adr/ADR-004-tasks.md).

## API

Belangrijkste endpoints (volledig overzicht in [API.md](docs/API.md)):

```text
GET  /api/health                  GET  /api/status
GET  /api/energy-house
GET  /api/config                  PUT  /api/config
GET  /api/prices                  GET  /api/plan
POST /api/plan/run                GET  /api/devices
GET  /api/forecast                GET  /api/model-health
GET  /api/ledger/summary          GET  /api/ledger/overview
GET  /api/ev/sessions             GET  /api/ev/declaration
GET  /api/ev/declaration.csv      GET  /api/ev/declaration.pdf
POST /api/devices/{id}/command
POST /api/mqtt/test               GET  /api/mqtt/status
GET  /api/tasks                   POST /api/tasks
GET  /api/tasks/catalog           POST /api/tasks/test
WS   /ws/status
```

De API is zonder token open (lezen en schrijven); met `HEMS_AUTH_TOKEN` is lezen
in principe voor iedereen (beheerder-endpoints uitgezonderd) en schrijven alleen
voor de beheerder. Zie
[API.md](docs/API.md) voor authenticatie, foutcodes en de WebSocket.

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
[DEV_API.md](docs/DEV_API.md) voor endpoints, beveiliging en het
verwijderen bij een release.

De testsuite dekt onder meer:

- 92/96/100-kwartierdagen en de jaarwisseling 2026/2027;
- 2026/2027-belastingberekening en terugleveringsondergrens;
- MILP-accu-arbitrage, EV-minimumstroom, zelfconsumptie en fallback;
- DSMR-parsing/CRC en write-throttling;
- grootboekintegratie, EV-kostprijs, laadvergoeding, ERE en PDF/CSV-export;
- Solis-registerdecodering en Remote-Dispatch-encoding;
- MQTT-discovery, Zigbee2MQTT-payloads en forecast-foutpaden;
- taken, control-plane, veiligheidslus en API-endpoints.

## Status en beperkingen

Dit is een werkende basis, **geen volledig gevalideerd consumentenproduct**. De
belangrijkste beperkingen:

- **Solis, Marstek, Zigbee2MQTT en de MQTT-export** zijn nog niet op echte
  hardware gevalideerd.
- **De forecastlaag is optioneel en nog niet op lange historie gevalideerd.**
  Kwaliteit wordt wel gemeten, maar niet bewaard of in de UI getoond.
- **De heuristische fallback** is veilig, maar mist per-fase bewaking,
  maximale laadprijs, dynamisch doel en terminalewaarde.
- **Eén actief EV-laadpunt en één actieve auto.** Multi-EV is uitgesteld.
- **OCPP is niet aanwezig.** RAEDIAN en Alfen zijn de EV-route.
- **De MQTT-export publiceert alleen EV-sensoren.**
- **De warmtepompmodellering dekt ruimteverwarming;** tapwater wordt niet
  onderbroken.

Zie [STATUS.md](docs/STATUS.md) voor de volledige matrix, inclusief de functies
die nog niet af zijn en de instellingen die alleen via `config.json` of de API
bereikbaar zijn.

## Changelog

Zie [CHANGELOG.md](CHANGELOG.md).

## Licentie

MIT — zie [LICENSE](LICENSE).
