# Bedrijf en onderhoud

## Back-up en herstel

Alle persistente data staat in `/data` (Docker: `./data`):

```text
/data/config.json          configuratie
/data/hems.db              SQLite-grootboek (WAL-bestanden horen erbij)
/data/logs/hems.log        roterende logbestanden
/data/exports/             gegenereerde declaraties
```

Maak een consistente back-up:

```bash
docker compose stop hems
tar -czf kd-energy-$(date +%F).tar.gz data/
docker compose start hems
```

Of met SQLite online:

```bash
sqlite3 data/hems.db ".backup 'data/hems-backup.db'"
```

Herstel: stop de container, vervang `hems.db` (en verwijder `-wal`/`-shm`),
start weer. De configuratie is een gewoon JSON-bestand en kan apart worden
bewaard.

### Volledige back-up via de UI

De Systeem-pagina biedt:

- **Volledige back-up**: zip met `config.json`, `hems.db` en `manifest.json`;
- **Back-up terugzetten**: uploadt een zip, valideert de inhoud en zet deze klaar
  voor de volgende start.

Een restore wordt nooit live toegepast. Na de upload moet de App opnieuw worden
gestart. Bij de start worden de configuratie en SQLite-database vervangen
voordat de runtime ze opent. De oude database blijft als
`hems.db.pre-restore` bewaard. Alleen SQLite wordt ondersteund; voor PostgreSQL
gebruik je de database-eigen back-upvoorziening.

## Logging

- Standaard naar stdout en `/data/logs/hems.log` (5 MB, 3 rotaties).
- `HEMS_LOG_LEVEL=DEBUG` voor adapters en solverdiagnose.
- De webinterface toont de laatste warnings en recente commando's.
- `GET /api/commands` laat zien welk commando wanneer naar welk apparaat ging en
  of het slaagde.

## Gezondheid

```bash
curl -s http://localhost:8099/api/health | jq
docker inspect --format '{{.State.Health.Status}}' kd-energy-control
```

`degraded` betekent meestal een adapter die offline is of een prijsbron die tijdelijk
niet bereikbaar was. De veiligheidslus blijft onafhankelijk doorwerken.

## Veilige standen

- **Handmatig:** `POST /api/safety/safe`. Er is geen aparte noodstopknop in de
  webinterface; gebruik de API of de veiligheidskaart op het Overzicht.
- **Dead-man:** automatisch na `safety.deadman_timeout_s` zonder
  besturingscyclus.
- **Bij afsluiten:** de container zet EV op 0 A, batterij passief en SG-Ready op
  normaal, en stopt de adapters.
- **Laadpaal:** zet de laadpaal lokaal op een veilige stroom/UIT als terugval.

## Write-throttling

Omvormers en batterijen kunnen last krijgen van EEPROM/flash-slijtage bij frequente
moduswijzigingen. De `CommandGate` schrijft alleen bij een gewijzigde waarde, buiten de
hysterese, met een minimuminterval en een maximum per uur. De Modbus-adapter heeft
daarnaast een eigen `WriteGuard`. Pas `safety.write_throttle_s` en de Modbus-opties alleen
aan als de fabrikant hogere schrijffrequenties expliciet toestaat.

## Databaseonderhoud

SQLite draait in WAL-modus. Normaal is geen onderhoud nodig. Voor grote installaties:

- kies PostgreSQL via `HEMS_DATABASE_URL=postgresql://...`;
- installeer de extra `postgres` (`uv sync --extra postgres` of de image met
  extra);
- de schema-initialisatie is idempotent en draait bij het starten.

Bewaartermijn: `ledger.retention_days` (standaard 3650). Oude ruwe samples kunnen
handmatig worden opgeruimd; afgesloten kwartierintervallen zijn de financiële
bron en moeten langer worden bewaard.

## Updates

```bash
git pull
docker compose build --pull
docker compose up -d
```

Voor de Home Assistant App: **Add-on Store → Check for updates → Bijwerken**.
Supervisor haalt de GHCR-image op; `/data` blijft bewaard.

Controleer na een update:

1. `/api/health` en de systeemstatus;
2. de eerstvolgende MPC-run (solver en `feasible`);
3. de veiligheidslus (fasecurrenten, geen DLB-ingrepen);
4. een testdeclaratie in **Apparaten → Laadpaal**.

## Terugval en noodprocedure

1. Zet de App/container in **dry-run** via `config.json`
   (`optimizer.dry_run: true`) als plannen verdacht zijn. Dry-run staat niet
   meer in de webinterface.
2. Gebruik `POST /api/safety/safe` om EV, batterij en warmtepomp passief te
   zetten.
3. Controleer de laadpaal en omvormer lokaal; de HEMS is nooit de enige
   beveiliging.
4. Bij twijfel: container stoppen. De laadpaal-terugval en SG-Ready-stand 2
   blijven in de hardware actief.

### Terugrollen

1. Noteer de actieve versie en commit.
2. Zet de add-on of container terug naar de vorige versie.
3. Herstel zo nodig de datamap uit de back-up.
4. Start opnieuw en controleer health, laatste metingen, batterij Hold/setpoint,
   EV-sessie, DLB-status, dead-man en waarschuwingen.
5. Gebruik nooit `git reset --hard` op een gedeelde branch.

## Privacy en beveiliging

- De app verstuurt prijsverzoeken naar epexprijzen.nl. Forecastproviders zijn
  optioneel en worden alleen actief na expliciete configuratie; zonder forecast
  worden geen externe forecastverzoeken gedaan.
- Home Assistant-tokens en API-sleutels staan in `/data/config.json`; bescherm
  dat bestand en de back-up.
- Zet `HEMS_AUTH_TOKEN` als de webinterface buiten Ingress bereikbaar is. Zonder
  token is iedereen beheerder.
- De tijdelijke dev-API staat standaard uit, is alleen-lezen en vereist een
  beheerderstoken; zie [DEV_API.md](DEV_API.md). Publiceer hem niet op internet.
- De directe poort 8098 staat standaard geblokkeerd. Publiceer hem alleen
  bewust en achter een firewall.
- De container draait als niet-root (UID 1000) na de entrypoint.
- `WS /ws/status` heeft nog geen aparte tokencontrole; behandel de poort als een
  vertrouwd netwerk.
