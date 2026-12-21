# Device-plugins

KD Energy Control heeft één plugincontract voor alle hardware. De optimizer kent
geen fabrikanten of protocollen; hij ziet alleen `AdapterSnapshot`, `MeterReading`,
`AssetState` en `CommandResult`. Een plugin is de enige laag die een apparaat
detecteert, leest en — waar van toepassing — bestuurt.

Dit document beschrijft het contract, de pluginlijst en de status per koppeling.
De configuratievelden staan in [CONFIGURATION.md](CONFIGURATION.md); de merkspecifieke
details in [DEYE.md](DEYE.md), [MARSTEK.md](MARSTEK.md), [SOLIS.md](SOLIS.md),
[ZIGBEE2MQTT.md](ZIGBEE2MQTT.md), [HA_MQTT.md](HA_MQTT.md) en
[HA_ENTITY.md](HA_ENTITY.md).

## Waarom plugins

- **Toevoegen** = een map onder `hems/plugins/<id>/` met een `plugin.py` en
  `PLUGIN`. De registry vindt de map automatisch.
- **Verwijderen** = de map verwijderen. Er is geen centrale `type -> class`-map
  meer die aangepast moet worden.
- **Isolatie** = een plugin mag niet importeren uit `hems.runtime` of `hems.api`.
  Zo kan één kapotte plugin de MPC- of veiligheidslus niet binnendringen.
- **UI** = de plugin levert een manifest met naam, leverancier, versie,
  apparaattypen, capabilities, discovery en een optieschema.

## Pluginlijst

| Plugin | Type | Status | Besturing |
|---|---|---|---|
| `homeassistant` | Universele HA-adapter | **Werkend** | Afhankelijk van de asset; meerdere assets per adapter. |
| `weheat` | Warmtepomp via HA | **Werkend, alleen lezen** | Geen. |
| `ha_entity` | HA-entiteitpicker | **Niet op hardware gevalideerd** | Schakelen via HA-services. |
| `ha_bridge` | Generieke HA-bridge | **Compatibiliteit** | Alleen lezen; migratie naar `homeassistant`. |
| `homewizard_p1` | Slimme meter | **Werkend** | Read-only. |
| `dsmr_p1` | Slimme meter | **Werkend** | Read-only. |
| `raedian` | EV-laadpaal | **Werkend, live getest** | Stroom, start/stop en 1/3-fase. |
| `alfen` | EV-laadpaal | **Beperkt gevalideerd** | Stroom en 1/3-fase. |
| `deye` | Hybride omvormer | **Werkend, live getest** | Remote Mode met readback en watchdog. |
| `solis` | Hybride omvormer | **Niet op hardware gevalideerd** | Remote Dispatch; legacy RC experimenteel. |
| `marstek` | Accu | **Niet op hardware gevalideerd** | Open API en Modbus. |
| `zigbee2mqtt` | Stekker/schakelaar/meter | **Niet op hardware gevalideerd** | Aan/uit. |
| `modbus` | Generieke Modbus | **Werkend** | Configureerbare registers. |
| `sg_ready` | Warmtepomp | **Werkend, zwakke koppeling** | Alleen `SG_READY`; geen temperatuurmeting. |
| `simulator` | Test | **Alleen voor tests** | Alle acties. |

## Contract

```text
hems/plugins/
├── contract.py          PluginManifest, DiscoveredDevice, PairingResult
├── registry.py          automatische discovery van pluginmappen
├── discovery.py         DiscoveryManager voor alle plugins
├── legacy.py            dunne wrapper voor bestaande adapters
├── homeassistant/       universele HA-adapter met meerdere assets
├── weheat/              merk Weheat via de HA-integratie
├── ha_entity/           entiteitpicker voor stekkers
├── ha_bridge/           generieke HA-bridge (compatibiliteit)
├── homewizard_p1/       volledige plugin (discovery, pairing, adapter)
├── dsmr_p1/             DSMR P1
├── raedian/             RAEDIAN NEO/NEX
├── alfen/               Alfen Eve
├── deye/                Deye 3-fase LV/HV
├── solis/               Solis S5/S6
├── marstek/             Marstek Venus
├── zigbee2mqtt/         Zigbee2MQTT
├── modbus/              generieke Modbus
├── sg_ready/            SG-Ready
└── simulator/           test only
```

Een plugin implementeert:

| Onderdeel | Functie |
|---|---|
| `manifest` | Naam, versie, apparaattypen, capabilities, docs en optieschema. |
| `discover(context)` | mDNS/SSDP/subnet-scan; retourneert `DiscoveredDevice`-objecten. |
| `pair(...)` | Optioneel: token of credentials verkrijgen (HomeWizard v2). |
| `build_adapter(...)` | Maakt de canonieke `Adapter` voor de configuratie. |
| `default_assets(...)` | Optioneel: voorstel voor een `AssetConfig`. |
| `options_for(...)` | Discovery-resultaat omzetten naar adapteropties. |
| `preview(...)` | Eenmalig uitlezen in de setupwizard. |

Bestaande adapters zijn als dunne `LegacyAdapterPlugin`-wrappers opgenomen. Hun
protocolcode staat nog in `hems/adapters/`; de registratie loopt via de
pluginlaag. Nieuwe plugins horen zelfstandig in hun eigen map te staan.

## Discovery

De runtime start bij het opstarten een achtergrondscan en herhaalt die elke vijf
minuten. De webinterface kan handmatig scannen via **Koppelingen → Gevorderd:
alle adapters, discovery en diagnostiek → Scan netwerk**.

```http
GET  /api/plugins
GET  /api/discovery
POST /api/discovery/scan      {"subnet": "192.168.1.0/24"}
POST /api/discovery/pair      {"plugin_id":"homewizard_p1","host":"192.168.1.50"}
POST /api/discovery/add       {"plugin_id":"homewizard_p1", ..., "token":"..."}
```

Discovery voegt **nooit** automatisch een meter toe. De gebruiker bevestigt de
kaart in de UI. Zo kan een bestaande DSMR-meter niet stilzwijgend worden
vervangen. De simulator is alleen voor tests en verschijnt niet in de
productie-discovery.

Een adapter bewerken kan met **Bewerken** op de adapterkaart; de wizard wordt
vooraf ingevuld. Wijzigingen worden live herladen. Verwijderen kan met
**Verwijderen**; de bijbehorende assets worden opgeruimd.

### Netwerk in Docker en Home Assistant

mDNS is multicast en werkt niet altijd door een Docker-bridge of HA App-netwerk.
Daarom biedt de UI drie routes:

1. **mDNS** — automatisch, service `_hwenergy._tcp` (v1) en
   `_homewizard._tcp` (v2).
2. **Handmatig IP** — altijd beschikbaar; gebruik het IP uit de router.
3. **Subnet-scan** — expliciet, maximaal een `/24`, alleen voor apparaten met een
   HomeWizard P1-certificaat op poort 443.

## Home Assistant-koppelingen

Er zijn vier HA-varianten. Ze delen dezelfde discovery- en adaptercode, maar hebben
een verschillend doel:

| Plugin | Gebruik |
|---|---|
| `homeassistant` | Universele adapter voor één of meer HA-assets. Nieuwe installaties gebruiken deze voor algemene apparaten. |
| `weheat` | Merkspecifieke wizard voor Weheat; alleen-lezen warmtepomp. |
| `ha_entity` | Entiteitpicker voor een bestaande HA-stekker of -meter. |
| `ha_bridge` | Compatibiliteit voor oude installaties; wordt bij het laden waar mogelijk gemigreerd. |

De gedeelde HA-URL en token staan onder **Instellingen → Koppelingen**. Oude
adapters met een eigen URL/token worden bij het laden naar de gedeelde
verbinding gemigreerd. Nieuwe adapters horen geen tweede URL/tokenveld toe te
voegen.

Als de gedeelde verbinding al is ingevuld, toont de wizard geen URL- en
tokenvelden meer; hij gebruikt de bestaande verbinding en haalt de apparaten
direct op.

Bij slimme stekkers en energiemeters toont de wizard na het ophalen van een
apparaat keuzelijsten voor de vermogensmeting, energiemeting en schakelaar
(bij een meter: import- en exportenergie). De automatische suggestie gebruikt
eenheid/device_class en Nederlandse én Engelse naamhints; de gebruiker kan de
keuze altijd handmatig aanpassen. Bij een bestaande HA-adapter met één asset
doet **Wijzig setup** hetzelfde en zet de gekozen mapping door naar het asset.
Zo herstel je een stekker waarvan eerder alleen de schakelaar was gemapt,
zonder hem opnieuw toe te voegen. Voor EV- en warmtepompassets blijft de
mapping automatisch (warmtepompen matchen op `translation_key`).

Weheat heeft geen eigen selfservice-API en werkt alleen via de HA-integratie.
De plugin filtert op het integratiedomein `weheat`, mapt de entiteiten op
`translation_key` en doet niets als de integratie ontbreekt. Zie
[hems/plugins/weheat/README.md](../hems/plugins/weheat/README.md).

## RAEDIAN NEO/NEX

De RAEDIAN-plugin volgt het lokale Modbus-protocol dat evcc gebruikt. Drie
transporten zijn beschikbaar: Modbus TCP, Modbus RTU over TCP (voor een
RS485-naar-Ethernet-adapter zonder protocolconversie) en RS485 via een
USB/seriële adapter. De plugin leest status, vermogen, energie, stromen en
spanningen en kan max. stroom, start/stop en 1P/3P-fasekeuze schrijven.

De EV-lader wordt als EV-asset toegevoegd; de ingebouwde meter is geen netmeter.
Bij een 1-fase aansluiting bepaalt de plugin tijdens het laden automatisch op
welke fase (L1/L2/L3) de stroom loopt. Die fase wordt aan de planner doorgegeven
voor de per-fase zekeringbewaking; handmatig instellen via `ev.phase` blijft
mogelijk en heeft voorrang. Zie
[hems/plugins/raedian/README.md](../hems/plugins/raedian/README.md).

## Alfen Eve

De Alfen-plugin gebruikt Modbus TCP. Voor externe aansturing moet **Active Load
Balancing** op de lader zijn geactiveerd en als databron **Energy Management
System** zijn gekozen. Een Eve Double heeft twee Modbus-unit-ID's: 1 en 2.

De plugin leest status, vermogen, energie, stromen en spanningen en kan
laadstroom en 1P/3P-fasekeuze schrijven. Er is een heartbeat van 25 seconden,
zoals Alfen vereist. Alfen is in deze repository niet op hardware gevalideerd;
controleer de firmware en het ALB-profiel vóór productiegebruik.

## Deye

Eén plugin voor de 3-fase LV- en HV-families. De plugin leest bij het starten de
identiteit uit de registers 000–059 en kiest daarna het juiste familieprofiel.
Remote Mode is opt-in en gebruikt registers 1100–1110 met een watchdog en
readback. Zie [DEYE.md](DEYE.md) voor de actuele grenzen, de whitelist en de
diagnostiek.

## Solis

De Solis-plugin leest S5- en S6-hybride omvormers via Modbus TCP of RS485.
Remote Dispatch wordt alleen geactiveerd als de omvormer `34502 = 0xAA55`
beantwoordt. Zonder die bevestiging blijft de plugin read-only. Legacy RC is
experimenteel en niet aanbevolen voor continue sturing. Zie [SOLIS.md](SOLIS.md).

## Marstek

De Marstek-plugin ondersteunt de Venus-familie via Open API (UDP) en Modbus
TCP/RTU. Eén adapter beheert één fysieke unit; de kern bundelt meerdere units tot
één batterijgroep. Zie [MARSTEK.md](MARSTEK.md) voor de actuele status,
`grid_control` en de hardwarevalidatie.

## Zigbee2MQTT

De plugin leest en schakelt Zigbee2MQTT-apparaten via MQTT. Eén adapter beheert
één apparaat met een handmatige friendly name. De standaardvelden zijn `state`,
`power`, `energy`, `voltage` en `current`; afwijkende veldnamen zijn instelbaar.
Zie [ZIGBEE2MQTT.md](ZIGBEE2MQTT.md).

## HomeWizard P1

De plugin ondersteunt de lokale HomeWizard-API v1 (HTTP, geen token) en v2
(HTTPS + token). v1 is bedoeld voor testen; v2 is de aanbevolen route met
certificaatvalidatie. De adapter is read-only en levert fasecurrenten voor de
veiligheidslus. Een HomeWizard P1 heeft voorrang boven een omvormer-CT (Deye)
en wordt gebruikt als primaire netmeter; de omvormer-CT blijft fallback en
kruiscontrole. Zie
[hems/plugins/homewizard_p1/README.md](../hems/plugins/homewizard_p1/README.md).

## DSMR P1

De DSMR-adapter leest een P1-poort via TCP of serieel (DSMR 5.0). Hij is
read-only en levert meterstanden, fasecurrenten en spanning. P1-over-IP is
aanbevolen in een container; USB-serieel vereist een device-mapping.

## Generieke Modbus

De generieke Modbus-adapter leest en schrijft registers volgens een eigen
`read_points`/`write_points`-configuratie. Zonder registers start de adapter wel,
maar levert geen waarden. Registers raden is bewust niet toegestaan. Gebruik
deze plugin alleen als het protocol en de registerkaart bekend zijn.

## SG-Ready

SG-Ready vertaalt stand 1–4 naar twee potentiaalvrije relais. De plugin
adverteert `SET_ON_OFF` en `READ_TEMPERATURE`, maar de adapter ondersteunt alleen
`SG_READY` en levert geen temperatuurmeting. `read()` is een lokale echo van de
laatst gezette stand, geen hardwarefeedback. Dit is een zwakke koppeling;
verifieer de waarheidstabel met de warmtepomphandleiding.

## Simulator

De simulator is alleen voor automated tests en lokale ontwikkeling. Hij is niet
actief in een productieconfiguratie en niet zichtbaar in de discovery-UI. De
configuratie wordt bij het laden opgeruimd.

## Device-setupwizard

Elke apparaatcategorie heeft een eigen ingang in Instellingen:

- **Net & beveiliging → Netmeter toevoegen**;
- **Batterij → Accu/omvormer toevoegen**;
- **Batterij → PV-omvormer toevoegen**;
- **Laadpaal → Laadpaal toevoegen**;
- **Auto's → Auto toevoegen**;
- **Warmtepomp → Warmtepomp toevoegen**;
- **Slimme apparaten → Slimme stekker toevoegen**;
- **Koppelingen → Gevorderd → Adapter toevoegen** voor alle adapters.

De wizard opent als **pop-up** boven de Instellingenpagina en is progressief:

1. apparaattype;
2. merk/plugin;
3. model/profiel;
4. verbinding: Modbus TCP/RTU, seriële poort, HomeWizard v1/v2 of
   Home Assistant (URL + token, daarna integratie kiezen);
5. controleren en toevoegen, inclusief de **naam per apparaat**.

De wizard gebruikt dezelfde pluginmetadata als de discovery. In de stap
**Controleren** staat per asset dat wordt aangemaakt een naamveld; dezelfde
velden staan in het bewerken-menu (**Bewerken → Controleren**). Na opslaan wordt
de adapter live geladen; een herstart is niet nodig.

## Diagnostiek

Op elke adapterkaart staat **Ruwe data**. Dit opent een live inspecteur met
adapterhealth, laatste meting, ruwe registers/payload, gedecodeerde waarden en de
volledige JSON. De plugin levert deze data via `Adapter.diagnostics()`; de kern
redigeert tokens en wachtwoorden.

## Nieuwe plugin toevoegen

1. Maak `hems/plugins/<naam>/`.
2. Voeg `plugin.py` toe met `PLUGIN = MijnPlugin()`.
3. Implementeer minimaal `manifest` en `build_adapter`.
4. Voeg optioneel `discover`, `pair`, `default_assets` en `preview` toe.
5. Voeg tests toe voor parser, mapping, fouten en levenscyclus.
6. Documenteer status, capabilities, grenzen en bekende beperkingen in deze map.

### Plugin met eigen setupvelden

Een plugin zonder host/poort (bijvoorbeeld een clouddienst of de HA-bridge)
beschrijft zijn velden in `manifest.setup`. De wizard rendert die velden en
roept `preview(options)` aan; de plugin mag daarin zelf discovery doen:

```json
"setup": {
  "mode": "discover",
  "fields": [{"key": "url", "type": "text", "label": "URL", "required": true},
             {"key": "token", "type": "password", "label": "Token", "required": true}],
  "action": {"id": "discover", "label": "Integraties ophalen"},
  "selection": {"source": "devices", "key": "device_id", "label": "Kies de integratie"}
}
```

De API staat dan een lege host toe; `setup/complete` bewaart de gekozen
`device_id` en de door `preview` teruggegeven `options`. Geheimen horen niet in
`config.json` als ze daar niet nodig zijn; de HA-bridge bewaart het token wel,
omdat de adapter het bij elke poll nodig heeft (diagnostiek redigeert het).

## Actiecontracten publiceren

Een plugin die kan schrijven, publiceert zijn commando's expliciet in het
manifest:

```python
from ...core.domain import CommandAction
from ..contract import PluginCommandContract

manifest = PluginManifest(
    ...,
    capabilities=(Capability.SET_POWER,),
    commands=(
        PluginCommandContract(
            action=CommandAction.SET_POWER,
            modes=("setpoint", "hold", "self_consumption"),
            readback=True,
        ),
    ),
)
```

De control-plane valideert een intent vóór dispatch tegen het devicecontract:

- de actie moet in `commands` staan;
- de mode moet in `modes` voorkomen;
- een apparaat zonder contract is read-only voor de control-plane.

De conformance-test `tests/test_plugin_conformance.py` controleert dat iedere
gedeclareerde actie een capability heeft, dat `SET_POWER` expliciete modes heeft
en dat plugin-id's uniek zijn.

**Belangrijk:** `readback=True` is op dit moment metadata, geen afgedwongen
gedrag. Alleen Deye en Solis lezen na een commando echt terug. Alfen, RAEDIAN,
de generieke Modbus-adapter en Marstek werken vooral met hun eigen cache. Zie
[STATUS.md](STATUS.md#readback).

## Status en beperkingen

De volledige matrix staat in [STATUS.md](STATUS.md). De belangrijkste punten:

- Solis, Marstek, Zigbee2MQTT en de MQTT-export zijn niet op echte hardware
  gevalideerd.
- SG-Ready heeft geen hardwarefeedback.
- De warmtepomp is alleen bestuurbaar met `SET_ON_OFF` of `SG_READY`.
- Er is één actief EV-laadpunt en één actieve auto.
- OCPP is niet aanwezig.
