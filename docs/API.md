# REST- en WebSocket-API

Basispad: `/api` (relatief gebruiken onder Home Assistant Ingress). Antwoorden zijn
JSON, behalve de CSV-, PDF-, YAML- en ZIP-exports en de statische bestanden.
Tijdstempels zijn UTC in ISO-8601 (`+00:00` of `Z`, afhankelijk van het endpoint).

## Authenticatie

Zonder `HEMS_AUTH_TOKEN` is de API volledig open: iedereen is beheerder. Met een token:

- lezen (`GET`/`HEAD`) is voor iedereen toegankelijk, **behalve** de
  beheerder-endpoints voor back-up, restore en de dev-API;
- schrijven vereist een beheerderslogin via `Authorization: Bearer <token>`,
  `X-HEMS-Token: <token>` of de cookie na `POST /api/auth/login`;
- schrijfacties zonder beheerdersrol geven `403`.

Binnen Home Assistant Ingress vertrouwt de app de Supervisor-headers
(`X-Ingress-Path`/`X-Hass-Source`) wanneer `HEMS_TRUST_INGRESS=true` (standaard).
Publiceer de webinterface niet rechtstreeks op internet zonder token en firewall.

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/auth/status` | Of auth nodig is en of de request geautoriseerd is. |
| POST | `/api/auth/login` | Body `{"token": "..."}`; zet HttpOnly-cookie. |
| POST | `/api/auth/logout` | Verwijdert de cookie. |

## Status, configuratie en sturing

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/health` | Health, versie, uptime, database, adapters, auth-required. Publiek. |
| GET | `/api/status` | Volledige `RuntimeStatus`: huis, optimizer, safety, watchdog, `battery_target`, warnings. |
| GET | `/api/energy-house` | Actuele stromen, dagtotalen t/m het laatste afgeronde kwartier, geconfigureerde onderdelen, individuele apparaten, restpost `overige` en paneelindeling voor het Energiehuis-overzicht. Read-only. |
| GET | `/api/config` | `{config, restart_required, mode}`. Geheimen worden voor niet-beheerders geredigeerd. |
| PUT | `/api/config` | Volledige `HemsConfig`; valideert, slaat op en herlaadt adapters live. |
| GET | `/api/meta` | De drie planner-modi met label, belastingtabellen, netbeheerders, versie. |
| PUT | `/api/strategy` | Body `{"strategy": "cost_minimization"\|"self_consumption"\|"off"}`. |
| PUT | `/api/ev/mode` | Body `{"mode": "off"\|"pv"\|"min_pv"\|"fast"\|"smart"}`. |
| PUT | `/api/ev/assist` | Body `{"enabled": true}`; accu-ondersteuning tijdens een `fast`-sessie. |
| PUT | `/api/ev/switch-phases` | Body `{"enabled": true}`; fasewissel op de laadpagina. |
| POST | `/api/battery/manual` | Body `{"mode": "hold"\|"charge"\|"discharge", "power_w": 0}`; handmatige accu-opdracht. |
| POST | `/api/safety/safe` | Zet alle schrijfbare assets in veilige standen. |

Adapter- en assetwijzigingen worden **live toegepast**: oude adapters worden gestopt,
nieuwe gestart en de huistoestand wordt opnieuw gelezen. `restart_required` is
daarom normaal `false`; alleen een volledige back-up/restore vraagt een herstart.

## Prijzen, voorspelling en plan

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/prices?hours=48` | Prijsreeks, huidige prijs, aantal negatieve kwartieren. |
| GET | `/api/plan` | Laatste plan en optimizerstatus. Met de planner op `off` is `plan` `null`. |
| GET | `/api/plan/history?limit=20` | Planmetadata. |
| GET | `/api/plan/evaluation` | Plan-versus-werkelijkheid van het laatste plan: energie, kosten, MAE en coverage. |
| GET | `/api/plan/execution?slots=4` | Laatste afgesloten kwartieren vergeleken met het plan dat toen van kracht was. |
| GET | `/api/forecast` | Status, locatie, kwaliteit en uurpunten van de optionele forecastlaag. |
| GET | `/api/plan/presets?days=1` | Vergelijk kostenminimalisatie, zelfconsumptie en de nulmeting "geen slimme sturing". De `savings_eur` per regel is uitgedrukt t.o.v. de nulmeting (`baseline_cost_eur`). |
| GET | `/api/model-health` | Per-woning modelstatus, confidence/MAE, vorige versie en evaluatie. |
| POST | `/api/model/rollback` | Zet de vorige modelversie terug. |
| POST | `/api/plan/run` | Voert direct een MPC-cyclus uit; met de planner op `off` volgt `ok: false` en `message: "Planner staat uit."`. |

## Device-setup

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/setup/categories` | Apparaattypen voor de wizard. |
| GET | `/api/setup/plugins?category=...` | Beschikbare merken/plugins voor een type. |
| GET | `/api/setup/plugins/{id}/models` | Modelprofielen en transporten. |
| POST | `/api/setup/preview` | Lees een apparaat eenmalig uit zonder op te slaan. |
| POST | `/api/setup/complete` | Voeg een apparaat toe; adapters worden live geladen. |
| PUT | `/api/setup/devices/{adapter_id}` | Bewerk een bestaande adapter, inclusief host/CT/token. |
| POST | `/api/setup/assets` | Voeg een asset toe aan een bestaande adapter. |
| POST | `/api/setup/homeassistant/{adapter_id}/assets` | Voeg een HA-asset toe aan de universele adapter. |
| DELETE | `/api/adapters/{adapter_id}` | Verwijder een adapter en zijn assets. |
| DELETE | `/api/assets/{asset_id}` | Verwijder één asset. |

## Plugins en discovery

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/plugins` | Beschikbare device-plugins met manifest, capabilities en actieve status. |
| GET | `/api/discovery` | Laatste achtergronddetectie (`devices`, `scanned_at`, `error`). |
| POST | `/api/discovery/scan` | Body optioneel `{"subnet":"192.168.1.0/24"}`; mDNS + subnet-scan. |
| POST | `/api/discovery/pair` | Body `{"plugin_id","host","port","serial"}`; HomeWizard v2 koppelen. |
| POST | `/api/discovery/add` | Bevestig een gevonden apparaat; maakt adapter + asset. |

Discovery voegt nooit automatisch een veiligheidskritieke meter toe. De UI toont
het resultaat en de gebruiker bevestigt met **Voeg toe als slimme meter**.

## Apparaten

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/control-plane` | Actieve autoriteit, commando-levenscyclus en incidenten. |
| GET | `/api/control-plane/audit` | Persistent control-plane-auditlog. |
| GET | `/api/devices` | Assets, laatste toestand, adapterhealth, schrijfbaarheid. |
| GET | `/api/v1/devices` | Zelfde, met expliciete response-modellen. |
| GET | `/api/heatpump` | Actuele warmtepomp, dag- en seizoenscijfers en een 24-uursreeks. |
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

### Warmtepomp

Het antwoord van `GET /api/heatpump` bevat `asset`, `state`, `extra` (het gedeelde
warmtepomp-vocabulaire), `health`, `read_only`, `today` (kWh, warmte, kosten en
dag-COP uit het grootboek), `season` (levenslange totalen), `series` (tijd,
vermogen en COP, gedownsampled naar maximaal 480 punten) en `warnings`. Zonder
warmtepomp-asset is `asset` `null` en zijn de reeksen leeg.

## Grootboek en kosten

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/ledger/summary?period=today` | `CostSummary` met per-apparaatallocatie en capaciteitstarief. |
| GET | `/api/ledger/overview?start=&end=&group=day` | KPI's, reeksen, apparaatverdeling, inzichten en vergelijking voor de Grootboek-tab. |
| GET | `/api/ledger/energy?start=...&end=...` | Gedownsamplede energiereeks (net, batterij, EV, zon, prijs, SoC) en per-apparaatreeksen. |
| GET | `/api/ledger/day?day=2026-12-04` | Dagdetail met duurste kwartieren en toerekening. |
| GET | `/api/ledger/intervals?start=...&end=...` | Energie-intervallen en allocaties. |
| GET | `/api/ledger/daily?days=30` | Dagreeksen voor grafieken. |
| GET | `/api/battery/history?start=...&end=...` | Historische batterij-SoC. |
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

Extra queryparameters: `apply_compensation=true|false`,
`market_doorlevering=true|false`. De PDF/CSV bevatten de integrale kostprijs, de
laadvergoeding als apart veld en een toelichting op de fiscale kaders.

## Laadvergoeding en ERE

| Methode | Pad | Omschrijving |
|---|---|---|
| POST | `/api/compensation/preview` | Bereken de actuele laadvergoeding per kWh. |
| POST | `/api/compensation/enabled` | Body `{"enabled": true}`; schakelt de vergoeding tijdelijk uit of aan. |
| POST | `/api/compensation/remove` | Verwijdert de vergoeding inclusief tarief. |
| GET | `/api/ere` | Joulo ERE-positie en laatst bekende marktprijs. Token wordt nooit teruggegeven. |
| POST | `/api/ere/refresh` | Forceer een nieuwe Joulo-opvraag. |
| POST | `/api/ere/enabled` | Body `{"enabled": true}`; schakelt ERE tijdelijk uit of aan. |
| POST | `/api/ere/disconnect` | Verwijdert de Joulo-token en zet ERE uit. |
| GET | `/api/ere/price` | Publieke wekelijkse ERE-marktprijs. |

De persoonlijke Joulo-token wordt in de configuratie opgeslagen maar door
`GET /api/config` geredigeerd als `ere.api_token = ""` met
`ere.api_token_set`. Een lege token bij opslaan behoudt de bestaande token.

## MQTT en diagnostiek

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/mqtt/status` | Laatste MQTT-verbindingsstatus. |
| POST | `/api/mqtt/test` | Test de broker met de huidige velden. |
| GET | `/api/diagnostics` | Veilige technische momentopname van alle actieve adapters. |
| GET | `/api/diagnostics/{adapter_id}` | Ruwe registers/payload en gedecodeerde waarden. Tokens worden geredigeerd. |
| POST | `/api/diagnostics/{adapter_id}/registers` | Lees een registerblok (max. 125 registers). Alleen lezen. |
| POST | `/api/diagnostics/{adapter_id}/deye-test` | Deye-test met `confirm: true`. |

De Deye-test accepteert `action` = `allow_remote`, `cycle`, `hold`, `charge`,
`charge_high`, `discharge`, `watchdog`, `ramp_charge` of `ramp_discharge`, plus
`power_w` (0–12000), `duration_s` (2–300) en `settle_s` (0–30). Alleen met
`confirm: true`.

## Benchmark en veiligheid

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/backtest?days=7` | Perfect-optimization benchmark op historische data. |
| POST | `/api/safety/safe` | Zet alle schrijfbare assets in veilige standen. |

De webinterface heeft geen aparte noodstopknop; gebruik de API of de
veiligheidskaart op het Overzicht.

## Taken

De takenfunctie staat achter `features.tasks`. Schrijfacties vereisen
beheerdersrechten; lezen mag iedereen.

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/tasks` | Lijst met taken, status, trace en sjablonen. |
| GET | `/api/tasks/catalog` | Kaartcatalogus, beschikbare apparaten en capabilities. |
| GET | `/api/tasks/templates` | Ingebouwde sjablonen. |
| GET | `/api/tasks/{id}` | Taak met laatste trace. |
| GET | `/api/tasks/{id}/trace` | Laatste evaluatie van één taak. |
| POST | `/api/tasks` | Taak aanmaken; `201`, `400` bij validatiefouten, `409` bij een dubbele id. |
| PUT | `/api/tasks/{id}` | Taak volledig vervangen; id in pad en body moeten gelijk zijn. |
| DELETE | `/api/tasks/{id}` | Taak verwijderen. |
| POST | `/api/tasks/validate` | Voorstel valideren zonder op te slaan. |
| POST | `/api/tasks/test` | Voorstel nu uitleggen tegen de actuele context. |
| POST | `/api/tasks/enabled` | `{"enabled": true}` zet de functie aan of uit. |
| GET | `/api/tasks/export.yaml` | Alle taken als YAML-download. |
| POST | `/api/tasks/import` | YAML importeren; body `{yaml, mode: "add"\|"replace", dry_run}`. |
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
de gevolgde route. Er wordt niets toegepast.

## Systeem, back-up en restore

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/system/diagnostics` | Geanonimiseerde runtime-, adapter- en meetgezondheid. |
| GET | `/api/v1/system/diagnostics` | Zelfde diagnostics via de versioned API. |
| GET | `/api/system/backup` | Configback-up als download; beheerder, redigeert secrets. |
| GET | `/api/system/backup/full` | Zip met volledige configuratie en consistente SQLite-kopie. Beheerder. |
| POST | `/api/system/restore` | Upload een volledige back-up; wordt gestaged en pas na herstart toegepast. Beheerder. |

Alleen SQLite wordt ondersteund voor volledige back-up/restore. Voor PostgreSQL
gebruik je de database-eigen back-upvoorziening. Een restore wordt nooit live
toegepast: de app schrijft de bestanden klaar en vervangt ze bij de volgende start.

## API v1

De versioned API is altijd beschikbaar. De oude feature flag is vervallen.

| Methode | Pad | Omschrijving |
|---|---|---|
| GET | `/api/v1/status` | Volledige runtime-status. |
| GET | `/api/v1/devices` | Apparaten, registry en contracten. |
| GET | `/api/v1/control-plane` | Autoriteit, commando-historie en incidenten. |
| GET | `/api/v1/control-plane/audit` | Persistent control-plane-auditlog. |
| GET | `/api/v1/system/diagnostics` | Diagnostiek met expliciet model. |
| GET | `/api/system/backup` | Back-up met `V1BackupResponse`. |

De v1-endpoints gebruiken expliciete response-modellen:
`V1StatusResponse`, `V1DevicesResponse`, `V1ControlPlaneResponse`,
`V1AuditResponse`, `V1DiagnosticsResponse` en `V1BackupResponse`.

## WebSocket

`WS /ws/status` stuurt elke 2 seconden de volledige `RuntimeStatus`.

**Authenticatie:** de WebSocket heeft nog **geen** aparte tokencontrole en
omzeilt de direct-API-guard. Behandel poort 8098 als een vertrouwd netwerk en
publiceer hem niet rechtstreeks op internet. Een auth-fix is als aparte
codewijziging voorbereid.

De webinterface gebruikt vooralsnog polling; de WebSocket is beschikbaar voor
eigen integraties.

## Foutcodes

| Code | Betekenis |
|---|---|
| 400 | Ongeldige periode, parameter of verzoek. |
| 401 | Login vereist of onjuist token bij `POST /api/auth/login`. |
| 403 | Geen beheerdersrol, of directe poort geblokkeerd. |
| 404 | Onbekend apparaat, adapter of sessie. |
| 409 | Dubbele taak-id of conflict bij import. |
| 422 | Pydantic-validatiefout op een request-body. |
| 500 | Interne fout (bijvoorbeeld database niet schrijfbaar). |
| 501 | Volledige back-up op PostgreSQL. |
| 502 | Externe bron niet bereikbaar (ERE, Deye, registeruitlezing). |

## Voorbeelden

```bash
curl -s http://localhost:8099/api/status | jq '.house.meter.net_power_w'
curl -s -X POST http://localhost:8099/api/plan/run | jq '.plan.objective_eur'
curl -s -X PUT http://localhost:8099/api/strategy \
  -H 'Content-Type: application/json' \
  -d '{"strategy":"self_consumption"}'
curl -s "http://localhost:8099/api/ev/declaration?period=2026-11" | jq '.integral_cost_eur'
```

## Dev-API

Met `HEMS_DEV_API=1` én een ingesteld `HEMS_AUTH_TOKEN` is er een tijdelijke,
read-only API met OpenAPI-specificatie op `/api/dev/openapi.json`. Alle
dev-endpoints vereisen beheerdersrechten, ook voor `GET`. Standaard staat deze
API uit. Zie [DEV_API.md](DEV_API.md) voor endpoints, beveiliging en het
verwijderen bij een release.
