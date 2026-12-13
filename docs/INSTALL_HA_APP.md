# Installatie als Home Assistant App

De repository is een complete Home Assistant App-repository. De App-image wordt
door GitHub Actions multi-arch gebouwd en naar GHCR gepubliceerd als
`ghcr.io/boronz/kd-energy-control-addon:<versie>`. Home Assistant haalt die
image bij installatie en update op. Lokaal bouwen kan nog met
`scripts/stage_ha_app.sh`; dat script verwijdert de `image:`-regel.

## Vereisten

- Home Assistant OS of Home Assistant Supervised.
- De GitHub-repository moet **publiek** zijn:
  <https://github.com/boronz/KD-Energy-Control>.
- Architectuur `amd64` of `aarch64`.
- Internet voor de image-pull en voor prijs- en forecastverzoeken.
- Voor P1: bij voorkeur P1-over-IP. USB-serieel vereist een device-mapping en is
  niet standaard ingeschakeld.

## Route A — repository toevoegen (aanbevolen)

1. Open Home Assistant.
2. Ga naar **Instellingen → Add-ons → Add-on Store**.
3. Klik rechtsboven op **⋮ → Repositories**.
4. Plak de URL en klik **Toevoegen**:

   ```text
   https://github.com/boronz/KD-Energy-Control
   ```

5. Sluit het venster. Ververs de Add-on Store indien nodig
   (**⋮ → Check for updates**).
6. Zoek **KD Energy Control** en open de App.
7. Klik **Installeren**. Supervisor haalt de GHCR-image op.
8. Na de installatie: **Start**. Open de App via het zijpaneel (Ingress) of via
   **Open webinterface**.

De App-map `ha-app/` bevat:

```text
config.yaml            App-manifest, opties, Ingress, GHCR-image
Dockerfile             lokale build uit src/
src/hems/              volledige HEMS-bron
src/web/               webinterface
src/pyproject.toml     dependencies
src/uv.lock            lockfile
docker/entrypoint.sh   privilege-drop en /data-voorbereiding
```

### Updaten

1. Push een nieuwe commit of tag naar de repository.
2. **Instellingen → Add-ons → Add-on Store → ⋮ → Check for updates**.
3. Open **KD Energy Control** en kies **Bijwerken**.
4. Supervisor haalt de nieuwe image op. `/data` (config, database, logs, exports)
   blijft bewaard.

### Eerste configuratie

De App opent na de eerste start automatisch de **prijsbron-wizard** onder
**Instellingen → Energie & tarieven**:

1. kies **epexprijzen.nl** of **handmatig vast**;
2. kies de leverancier (34 epexprijzen.nl-vermeldingen) of vul je vaste tarief
   in;
3. kies 15 minuten of 1 uur;
4. controleer de vooraf ingevulde tariefvelden en sla op.

Daarna ga je naar **Instellingen → Apparaten & adapters** om een slimme meter te
koppelen. HomeWizard P1 wordt via mDNS gevonden; in een bridged App werkt
multicast soms niet, gebruik dan het handmatige IP-adres of een `/24`-subnet-scan.
De meter vraagt eenmalig om op de fysieke knop te drukken voor de API v2-token.
Voor API v1 zet je **Lokale API** aan in de HomeWizard-app en voeg je de kaart
met **API 1** toe; dat werkt zonder token. Activeer daarna DSMR P1,
RAEDIAN/Alfen, Modbus of de Home Assistant-bridge waar nodig. Adapters worden
live herladen; een herstart is niet nodig.

De webinterface is de primaire plek voor contract, batterij, EV, optimizer en
adapters. De Supervisor-opties zijn een startpunt voor logging, beveiliging en
de directe poort.

## App-opties

| Optie | Betekenis |
|---|---|
| `log_level` | `debug`, `info`, `warning` of `error`. |
| `safe_mode` | Start in alleen-lezen modus; blokkeert alle schrijfcommando's. |
| `admin_password` | Beheerderscode bovenop Ingress. Leeg = open. |
| `dev_api` | Tijdelijke read-only dev-API met OpenAPI; vereist `admin_password`. |
| `direct_api` | Publiceert hostpoort 8098; standaard geblokkeerd. |

Deze vijf opties worden bij elke start toegepast. De inhoudelijke configuratie
staat in `/data/config.json` en is daarna leidend. De App ondersteunt géén
`grid_operator`, `fuse_a`, `battery_*`, `ev_*`, `pv_*`, `latitude`/`longitude`
of `dry_run` als Supervisor-optie; die stel je in via de webinterface of
`config.json`.

## Poorten en netwerk

| Poort | Gebruik |
|---|---|
| `8099/tcp` intern | Webinterface en API; via Ingress niet rechtstreeks nodig. |
| `8098/tcp` host | Optionele directe API-poort; alleen met `direct_api: true` en bij voorkeur achter een firewall. |

De App gebruikt geen host-netwerk en is niet privileged. Publiceer poort 8098
niet rechtstreeks op internet. De WebSocket `/ws/status` heeft nog geen aparte
tokencontrole; behandel de poort als een vertrouwd netwerk.

### USB-P1 in Home Assistant OS

De standaardconfiguratie bevat geen device-mapping, omdat een ontbrekend device
de App kan laten weigeren te starten. Gebruik P1-over-IP (aanbevolen), of voeg in
een eigen App-variant toe:

```yaml
devices:
  - /dev/ttyUSB0:/dev/ttyUSB0
```

en kies in de webinterface `dsmr_p1` met `mode: serial`.

## Ingress

De webinterface gebruikt relatieve paden (`static/...`, `api/...`) en werkt
daardoor onder `/api/hassio_ingress/<token>/`. De API vertrouwt Ingress-headers
wanneer `trust_ingress` aan staat (standaard). Voor Docker kan de API optioneel
met `HEMS_AUTH_TOKEN` beveiligd worden.

## Veilige modus en dev-API

Onder **Configuratie → safe_mode** kan de App in alleen-lezen modus starten. De
App leest en plant dan wel, maar blokkeert alle schrijfcommando's, inclusief
Remote Mode, EV-sturing en diagnosetests. Dit is bedoeld om een probleem te
onderzoeken zonder dat de installatie iets aanstuurt.

Onder **Configuratie → dev_api** kan tijdelijk de read-only dev-API met
OpenAPI-specificatie worden aangezet. Stel daarvoor ook **admin_password** in.
De API is alleen bedoeld voor ontwikkeling en data-inspectie; zet de optie na
gebruik weer uit. Zie [DEV_API.md](DEV_API.md).

## Route B — lokaal stagen

Als je wilt ontwikkelen zonder te pushen:

```bash
git clone https://github.com/boronz/KD-Energy-Control.git /tmp/kd-energy-control
cd /tmp/kd-energy-control
scripts/stage_ha_app.sh /addons/kd_energy_control
```

Daarna: **Add-on Store → ⋮ → Check for updates → Local add-ons → KD Energy
Control → Installeren**. Het script synchroniseert `ha-app/src` met de rootbron,
kopieert de App-context en verwijdert de `image:`-regel voor een lokale build.

## Probleemoplossing

| Symptoom | Oorzaak/oplossing |
|---|---|
| App verschijnt niet in de store | Repo-URL fout, repo privé, of `repository.yaml`/`ha-app/config.yaml` niet op de juiste branch. |
| Installatie stopt bij pullen | GHCR-image nog niet gepubliceerd of verkeerde tag; controleer de GitHub Actions-run. |
| Build faalt op `COPY src/...` | `ha-app/src` ontbreekt; voer `scripts/sync_ha_app_src.sh` uit en push opnieuw. |
| Geen gegevens | Er is nog geen echt apparaat gekoppeld; voeg de P1-meter toe via discovery. |
| Wijziging niet actief | Adapterwijzigingen worden live herladen; controleer de adapterstatus op de Systeem-pagina. |
| Geen verbinding met de meter | Controleer IP, VLAN/mDNS en de lokale API-instelling van de meter. |

## Verwijderen

Verwijder de App via Supervisor. `/data` wordt dan verwijderd; maak eerst een
back-up van `/data` (config, database, exports). Zie
[OPERATIONS.md](OPERATIONS.md).
