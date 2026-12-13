# REST- en WebSocket-API

Basispad: `/api` (relatief gebruiken onder Home Assistant Ingress). Alle antwoorden zijn
JSON, behalve de CSV/PDF-exports. Tijdstempels zijn UTC in ISO-8601 met `Z`.

## Authenticatie

Zonder `HEMS_AUTH_TOKEN` is de API open. Met een token:

* lezen (`GET`/`HEAD`) is voor iedereen toegankelijk;
* schrijven vereist een beheerderslogin via `Authorization: Bearer <token>`,
  `X-HEMS-Token: <token>` of de cookie na `POST /api/auth/login`;
* schrijfacties zonder beheerdersrol geven `403`.

Binnen Home Assistant Ingress vertrouwt de app de Supervisor-headers
(`X-Ingress-Path`/`X-Hass-Source`) wanneer `HEMS_TRUST_INGRESS=true` (standaard).
Publiceer de webinterface niet rechtstreeks op internet zonder token en firewall.

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/auth/status` | Of auth nodig is en of de request geautoriseerd is. |
| POST | `/api/auth/login` | Body `{"token": "..."}`; zet HttpOnly-cookie. |
| POST | `/api/auth/logout` | Verwijdert de cookie. |

## Dev-API (alleen ontwikkeling)

Met `HEMS_DEV_API=1` én een ingesteld `HEMS_AUTH_TOKEN` is er een tijdelijke,
read-only API met OpenAPI-specificatie op `/api/dev/openapi.json`. Alle
dev-endpoints vereisen beheerdersrechten, ook voor `GET`. Standaard staat deze
API uit. Zie [DEV_API.md](DEV_API.md) voor endpoints, beveiliging en het
verwijderen bij een release.

## Status en configuratie

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/health` | Health, versie, uptime, database, adapters, auth-required. Publiek. |
| GET | `/api/status` | Volledige `RuntimeStatus`: huis, optimizer, safety, watchdog, `battery_target`, warnings. |
| GET | `/api/config` | `{config, restart_required, mode}`. |
| PUT | `/api/config` | Volledige `HemsConfig`; valideert en slaat op. |
| GET | `/api/meta` | De drie planner-modi met label, belastingtabellen, netbeheerders, versie. |
| PUT | `/api/strategy` | Body `{"strategy": "cost_minimization"\|"self_consumption"\|"off"}`; past alleen de modus aan. |
| PUT | `/api/ev/mode` | Body `{"mode": "off"\|"pv"\|"min_pv"\|"fast"\|"smart"}`; past de laadmodus live toe. |

Adapter- en assetwijzigingen worden **live toegepast**: oude adapters worden gestopt,
nieuwe gestart en de huistoestand wordt opnieuw gelezen. `restart_required` is
daarom normaal `false`; alleen bij een mislukte herlaadactie verschijnt een
waarschuwing in de status.

## Prijzen, voorspelling en plan

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/prices?hours=48` | Prijsreeks, huidige prijs, aantal negatieve kwartieren. |
| GET | `/api/plan` | Laatste plan en optimizerstatus. |
| GET | `/api/plan/history?limit=20` | Planmetadata. |
| GET | `/api/plan/evaluation` | Plan-versus-werkelijkheid van het laatste plan: energie, kosten, MAE en coverage. |
| GET | `/api/plan/execution?slots=4` | Laatste afgesloten kwartieren vergeleken met het plan dat toen van kracht was: plan- en werkelijk vermogen, afwijking, kosten en de geplande reden. |
| GET | `/api/forecast` | Status, locatie, kwaliteit en uurpunten van de optionele forecastlaag. |
| GET | `/api/plan/presets?days=1` | Vergelijk beide planner-modi en de nulmeting "geen slimme sturing" op dezelfde historie. |
| GET | `/api/model-health` | Per-woning modelstatus, confidence/MAE, vorige versie en evaluatie. |
| POST | `/api/model/rollback` | Zet de vorige modelversie terug. |
| POST | `/api/plan/run` | Voert direct een MPC-cyclus uit; met de planner op `off` geeft de respons `ok: false` en `message: "Planner staat uit."`. |

## Device-setup

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/setup/categories` | Apparaattypen voor de wizard. |
| GET | `/api/setup/plugins?category=...` | Beschikbare merken/plugins voor een type. |
| GET | `/api/setup/plugins/{id}/models` | Modelprofielen en transporten. |
| POST | `/api/setup/preview` | Lees een apparaat eenmalig uit zonder op te slaan. |
| POST | `/api/setup/complete` | Voeg een apparaat toe; adapters worden live geladen. |
| PUT | `/api/setup/devices/{adapter_id}` | Bewerk een bestaande adapter, inclusief host/CT/token. |

## Diagnostiek

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/diagnostics` | Veilige technische momentopname van alle actieve adapters. |
| GET | `/api/diagnostics/{adapter_id}` | Ruwe registers/payload en gedecodeerde waarden per adapter. Tokens worden geredigeerd. |
| POST | `/api/diagnostics/{adapter_id}/registers` | Lees een registerblok (max. 125 registers) bij adapters die dit ondersteunen. Alleen lezen. |
| POST | `/api/diagnostics/{adapter_id}/deye-test` | Deye: `allow_remote`, `hold`, `charge`, `discharge` of `cycle`. Alleen met `confirm: true`. |

## Plugins en discovery

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/plugins` | Beschikbare device-plugins met manifest, capabilities en actieve status. |
| GET | `/api/discovery` | Laatste achtergronddetectie (`devices`, `scanned_at`, `error`). |
| POST | `/api/discovery/scan` | Body optioneel `{"subnet":"192.168.1.0/24"}`; mDNS + subnet-scan. |
| POST | `/api/discovery/pair` | Body `{"plugin_id","host","port","serial"}`; HomeWizard v2 koppelen. |
| POST | `/api/discovery/add` | Bevestig een gevonden apparaat; maakt adapter + asset en vraagt om herstart. |

Discovery voegt nooit automatisch een veiligheidskritieke meter toe. De UI toont
het resultaat en de gebruiker bevestigt met **Voeg toe als slimme meter**.

## Apparaten

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/control-plane` | Actieve autoriteit, commando-levenscyclus en incidenten. |
| GET | `/api/devices` | Assets, laatste toestand, adapterhealth, schrijfbaarheid. |
| POST | `/api/devices/{asset_id}/command` | Handmatig commando. |

Commandobody:

```json
{
  "action": "set_current",
  "value": 10.0,
  "reason": "Handmatige test",
  "force": true
}
```

Toegestane acties: `set_power`, `set_current`, `set_on_off`, `set_charging_profile`,
`set_soc_target`, `set_phase_mode`, `curtail`, `sg_ready`, `noop`. De adapter bepaalt of
de actie fysiek wordt toegepast.

## Warmtepomp

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/heatpump` | Actuele warmtepomp, dag- en seizoenscijfers en een 24-uursreeks. |

Het antwoord bevat `asset`, `state`, `extra` (het gedeelde
warmtepomp-vocabulaire), `health`, `read_only`, `today` (kWh, warmte, kosten en
dag-COP uit het grootboek), `season` (levenslange totalen), `series` (tijd,
vermogen en COP, gedownsampled naar maximaal 480 punten) en `warnings`. Zonder
warmtepomp-asset is `asset` `null` en zijn de reeksen leeg.

## Grootboek en kosten

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/ledger/summary?period=today` | `CostSummary` met per-apparaatallocatie en capaciteitstarief. |
| GET | `/api/ledger/intervals?start=...&end=...` | Energie-intervallen en allocaties. |
| GET | `/api/ledger/daily?days=30` | Dagreeksen voor grafieken. |
| GET | `/api/ledger/overview?start=&end=&group=day` | KPI's, reeksen, apparaatverdeling, inzichten en vergelijking voor de Grootboek-tab. |
| GET | `/api/ledger/day?day=2026-12-04` | Dagdetail met duurste kwartieren en toerekening. |
| GET | `/api/ledger/energy?start=...&end=...` | Gedownsamplede energiereeks (net, batterij, EV, zon, prijs, SoC) en per-apparaatreeksen voor de historische energiegrafiek op de Grootboek-tab. |
| GET | `/api/commands?limit=30` | Recente besturingscommando's met resultaat. |

Periodeformaten: `today`, `yesterday`, `week`, `month`, `30d`, `YYYY-MM`,
`YYYY-MM-DD` of `YYYY-MM-DD..YYYY-MM-DD`.

## EV en declaratie

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/vehicles` | Auto-profielen en actieve auto. |
| GET | `/api/vehicles/ha-entities` | Beschikbare HA-entiteiten voor SoC/range/target/plug. |
| PUT | `/api/vehicles` | Body `{vehicles: [...], active_vehicle: "..."}`; vervangt de profielen. |
| PUT | `/api/ev/vehicle` | Body `{"vehicle_id": "..."}`; kiest de actieve auto. |
| GET | `/api/ev/sessions?limit=50` | Recente laadsessies. |
| GET | `/api/ev/sessions/{id}` | Sessie plus alle MeterValues. |
| POST | `/api/ev/sessions/{id}/finalize` | Herberekent kostprijs en laadvergoeding. |
| GET | `/api/ev/declaration?period=YYYY-MM&employee=...&vehicle=...` | Declaratiemodel. |
| GET | `/api/ev/declaration.csv?...` | CSV met UTF-8 BOM, puntkomma en Nederlandse decimalen. |
| GET | `/api/ev/declaration.pdf?...` | PDF-overzicht. |

Extra queryparameters: `apply_compensation=true|false`, `market_doorlevering=true|false`.

De PDF/CSV bevatten de integrale kostprijs, de laadvergoeding als apart veld en een toelichting op de
fiscale kaders. Zij zijn administratieve ondersteuning, geen fiscaal advies.

## Laadvergoeding

| Methode | Pad | Omschrijving |
|---|---|---|
| POST | `/api/compensation/preview` | Bereken de actuele laadvergoeding per kWh voor het opgegeven model en marktprijsinterval. |

Deze berekening staat los van de ERE-koppeling met Joulo.

## Benchmark en veiligheid

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/backtest?days=7` | Perfect-optimization benchmark op historische data. |
| POST | `/api/safety/safe` | Zet alle schrijfbare assets in veilige standen. |

## ERE / Joulo

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/ere` | Joulo ERE-position en laatst bekende marktprijs. Token wordt nooit teruggegeven. |
| POST | `/api/ere/refresh` | Forceer een nieuwe Joulo-opvraag. |
| GET | `/api/ere/price` | Publieke wekelijkse ERE-marktprijs. |

De persoonlijke Joulo-token wordt in de configuratie opgeslagen maar door
`GET /api/config` geredigeerd als `ere.api_token = ""` met
`ere.api_token_set`. Een lege token bij opslaan behoudt de bestaande token.

## WebSocket

`WS /ws/status` stuurt elke 2 seconden de volledige `RuntimeStatus`. Authenticatie via
cookie, `?token=...` of Ingress-headers. De webinterface gebruikt vooralsnog polling;
de WebSocket is beschikbaar voor eigen integraties.

## Foutcodes

| Code | Betekenis |
|---|---|
| 400 | Ongeldige periode of parameter. |
| 401 | Authenticatie vereist of onjuist. |
| 404 | Onbekend apparaat of sessie. |
| 422 | Pydantic-validatiefout op de configuratie. |
| 500 | Interne fout (bijvoorbeeld database niet schrijfbaar). |

## Voorbeelden

```bash
curl -s http://localhost:8099/api/status | jq '.house.meter.net_power_w'
curl -s -X POST http://localhost:8099/api/plan/run | jq '.plan.objective_eur'
curl -s -X PUT http://localhost:8099/api/strategy \
  -H 'Content-Type: application/json' \
  -d '{"strategy":"self_consumption"}'
curl -s "http://localhost:8099/api/ev/declaration?period=2026-11" | jq '.integral_cost_eur'
```

## API v1

De versioned API is altijd beschikbaar. De oude feature flag is vervallen.

Beschikbare endpoints:

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/v1/status` | Volledige runtime-status. |
| GET | `/api/v1/devices` | Apparaten, registry en contracten. |
| GET | `/api/v1/control-plane` | Autoriteit, commando-historie en incidenten. |
| GET | `/api/v1/control-plane/audit` | Persistent control-plane-auditlog. |

De v1-endpoints gebruiken expliciete response-modellen:

```text
V1DevicesResponse
V1ControlPlaneResponse
V1AuditResponse
RuntimeStatus
```

Daarmee blijven veldnamen en types stabiel voor externe integraties.

## Taken

De takenfunctie staat achter `features.tasks`. Schrijfacties vereisen
beheerdersrechten; lezen mag iedereen.

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/tasks` | Lijst met taken, status, trace en sjablonen. |
| GET | `/api/tasks/catalog` | Kaartcatalogus, beschikbare apparaten en capabilities. |
| GET | `/api/tasks/templates` | Ingebouwde sjablonen. |
| POST | `/api/tasks` | Taak aanmaken; `400` bij validatiefouten, `409` bij een dubbele id. |
| PUT | `/api/tasks/{id}` | Taak volledig vervangen; id in pad en body moeten gelijk zijn. |
| DELETE | `/api/tasks/{id}` | Taak verwijderen. |
| POST | `/api/tasks/validate` | Voorstel valideren zonder op te slaan. |
| POST | `/api/tasks/test` | Voorstel nu uitleggen tegen de actuele context. |
| GET | `/api/tasks/export.yaml` | Alle taken als YAML-download. |
| POST | `/api/tasks/import` | YAML importeren; body `{yaml, mode: "add"|"replace", dry_run}`. |
| GET | `/api/tasks/{id}` | Taak met laatste trace. |
| GET | `/api/tasks/{id}/trace` | Laatste evaluatie van één taak. |
| POST | `/api/tasks/enabled` | `{"enabled": true}` zet de functie aan of uit. |
| GET | `/api/tasks/notifications` | Meldingen van gebeurtenistaken. |
| DELETE | `/api/tasks/notifications` | Meldingslijst wissen. |

Voorbeeld van een validatie- of testverzoek:

```json
{
  "task": {
    "id": "geen_accu_voor_ev",
    "name": "Geen accu naar de auto",
    "kind": "policy",
    "enabled": true,
    "priority": 60,
    "nodes": [
      {"id": "c1", "type": "price_is_above", "args": {"ct": 22}, "x": 40, "y": 120},
      {"id": "a1", "type": "ev_battery_support", "args": {"allowed": "no"}, "x": 320, "y": 120}
    ],
    "edges": [
      {"source": "c1", "port": "true", "target": "a1"}
    ]
  }
}
```

`POST /api/tasks/test` retourneert `valid`, `errors` en een `explanation` met
de gevolgde route: per knoop de rol, het resultaat (`true`, `false` of `null`)
en de gekozen poort, plus de acties die nu zouden gelden. Er wordt niets
toegepast.

## Systeem en operations

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/system/diagnostics` | Geanonimiseerde runtime-, adapter- en meetgezondheid. |
| GET | `/api/system/backup` | Configback-up als download; vereist beheerdersrechten en redigeert secrets. |
| GET | `/api/v1/system/diagnostics` | Zelfde diagnostics via de versioned API. |

De webinterface heeft een aparte **Systeem**-tab met adapterstatus,
meetgezondheid, control-plane-autoriteit, audit en downloadknoppen.

## Volledige back-up en restore

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/system/backup/full` | Zip met volledige configuratie en consistente SQLite-kopie. Alleen beheerder. |
| POST | `/api/system/restore` | Upload een volledige back-up; wordt gestaged en pas na herstart toegepast. Alleen beheerder. |

De restore wordt bewust niet live doorgevoerd: de app schrijft de nieuwe
configuratie en database klaar, waarna een herstart nodig is. Bij de volgende
start worden de bestanden vervangen voordat configuratie en database worden
geopend.

Alleen SQLite wordt ondersteund voor volledige back-up/restore. Voor PostgreSQL
gebruikt u de database-eigen back-upvoorziening.

## Remote diagnostics

De Systeem-pagina en `/api/system/diagnostics` zijn via de HA-Ingress bereikbaar,
dus ook op afstand via de beveiligde Home Assistant-toegang. De volledige
configback-up en restore vereisen beheerdersrechten.
