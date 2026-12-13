# Dev-API (alleen ontwikkeling)

De dev-API is een **tijdelijke, read-only API** waarmee een ontwikkelaar of AI
tijdens de bouw de actuele runtime, het plan en het grootboek kan inspecteren.
Hij is geen productiefunctie en staat standaard uit.

## Waarom

Tijdens het bouwen van de adaptieve planner is het nodig om te zien:

- welke invoer de planner werkelijk krijgt (PV, baseload, prijzen, toestand);
- of het plan uit de MILP of uit de heuristiek komt;
- hoe het plan zich verhoudt tot het grootboek;
- welke waarschuwingen en solverstatistieken er zijn.

De dev-API bundelt die data in JSON en levert een OpenAPI-specificatie. Zo kan
een AI-agent of ontwikkeltool dezelfde bron gebruiken als de app, zonder
bestanden uit een container te kopiëren.

## Inschakelen

De API is alleen actief als **beide** gelden:

1. `HEMS_DEV_API=1`;
2. `HEMS_AUTH_TOKEN` is ingesteld.

Zonder token start de dev-API niet; de app logt een waarschuwing. Dit voorkomt
dat de API per ongeluk open op een netwerk staat.

In de Home Assistant App zet je hiervoor de optie **dev_api** aan en stel je
**admin_password** in. De App leest die waarden bij de start uit
`/data/options.json` en past ze direct op de runtime-instellingen toe; het zijn
geen aparte environmentvariabelen die je zelf hoeft te zetten.

```bash
HEMS_DEV_API=1 \
HEMS_AUTH_TOKEN=kies-een-lang-token \
HEMS_DATA_DIR=./data/dev \
uv run hems
```

De OpenAPI-specificatie staat dan op:

```text
GET /api/dev/openapi.json
```

Alle requests hebben een beheerderstoken nodig:

```bash
curl -H "Authorization: Bearer $HEMS_AUTH_TOKEN" \
  http://localhost:8099/api/dev/snapshot
```

## Endpoints

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/dev/openapi.json` | OpenAPI 3-specificatie van de draaiende app. |
| GET | `/api/dev/snapshot` | Compacte momentopname: runtime, optimizer, per-woning model, plan, config en grootboek. |
| GET | `/api/dev/plan` | Laatste plan met alle kwartierslots. |
| GET | `/api/dev/plan/history?limit=20` | Metadata van recente plannen. |
| GET | `/api/dev/evaluation` | Plan-versus-werkelijkheid van het laatste plan. |
| GET | `/api/dev/forecast` | Status en punten van de optionele forecastlaag. |
| GET | `/api/dev/ledger?days=1` | Kwartierintervallen en toerekeningen. |
| GET | `/api/dev/ledger?start=...&end=...` | Zelfde, voor een expliciete UTC-periode. |
| GET | `/api/dev/prices?days=1` | Bewaarde prijsreeks. |
| GET | `/api/dev/samples?asset_id=...&days=7` | Ruwe apparaatmetingen voor batterij-/thermiekcalibratie. |
| GET | `/api/dev/ev-sessions?days=30` | EV-sessies voor patroonleren. |
| GET | `/api/dev/config` | Configuratie met geheimen geredigeerd. |

`/api/dev/snapshot` accepteert daarnaast:

- `days` (1–30): periode voor de grootboeksamenvatting;
- `include_plan` (default `true`);
- `include_config` (default `true`);
- `include_ledger` (default `true`).

## Directe API-poort

De HA-add-on publiceert de interne webpoort **8099/tcp** op hostpoort **8098**. Standaard staat
`direct_api` op `false`: directe requests van buiten de Supervisor/ingress
worden geweigerd. Alleen de HA-ingress, localhost en de Supervisor-netwerken
mogen doorlopen. `/api/health` blijft publiek voor de Docker-healthcheck.

Zet in de add-onconfiguratie:

```yaml
direct_api: true
admin_password: "<sterk-tijdelijk-wachtwoord>"
dev_api: true
```

Daarna is de directe API bereikbaar op:

```text
http://<ha-host>:8098
```

met:

```text
X-HEMS-Token: <admin_password>
```

Gebruik dit alleen tijdelijk en op een vertrouwd netwerk. Zet `direct_api` en
`dev_api` daarna weer uit.

## Beveiliging

- **Alleen lezen.** Er zijn geen POST/PUT/DELETE-routes.
- **Beheerderstoken verplicht.** Zonder token wordt de router niet geladen.
- **Geen geheimen.** Tokens, wachtwoorden, API-keys en postcode worden
  recursief vervangen door een lege string.
- **Geen productiebelofte.** De endpoints kunnen zonder deprecation verdwijnen.
- **Standaard uit.** `HEMS_DEV_API` is `false`; een release hoeft niets te
  wijzigen.

## Verwijderen bij release

De dev-API is bewust losgekoppeld:

1. zet `HEMS_DEV_API=0` (of verwijder de variabele);
2. verwijder eventueel `hems/api/dev.py`, de import en de conditionele
   `include_router` in `hems/api/app.py`, de `Settings.dev_api`-regel en
   `tests/test_dev_api.py`;
3. verwijder deze pagina en de verwijzingen in README/API-docs.

Zolang de flag uit staat, is de router niet bereikbaar en is de OpenAPI-URL
`None`; de module kan dus ook blijven staan voor toekomstige ontwikkelfases.

## Beperkingen

- De API is bedoeld voor lokaal gebruik of een beveiligde tunnel, niet voor
  publicatie op internet.
- De planning kan groot zijn (tientallen tot honderden kwartieren); gebruik
  `include_plan=false` als alleen de samenvatting nodig is.
- De data is een momentopname; voor historie gebruik je `/api/dev/ledger`.
- De dev-API omzeilt de normale UI-authenticatie niet: het is dezelfde
  beheerderstoken.

## Voorbeeld

```bash
curl -s -H "Authorization: Bearer $HEMS_AUTH_TOKEN" \
  "http://localhost:8099/api/dev/snapshot?include_plan=false&include_ledger=false" \
  | jq '{version, optimizer, plan: .plan.available, warnings: .runtime.warnings}'
```

```bash
curl -s -H "Authorization: Bearer $HEMS_AUTH_TOKEN" \
  "http://localhost:8099/api/dev/plan" \
  | jq '.plan.slots[0:4] | map({start, grid_import_w, battery_charge_w, soc_pct, reason})'
```
