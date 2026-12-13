# Control Plane Roadmap — van één woning naar een generaliseerbaar HEMS

> **Update 2026-12-11:** de feature flags uit dit document zijn in
> 1.146.0-beta.6 verwijderd. Control-plane, data-health en API v1 staan altijd
> aan; oude configuraties worden bij het laden gemigreerd. Dit document blijft
> als historische roadmap staan.

> **Status:** ✅ Fase 0 · ✅ Fase 1-kern · ✅ Fase 2 · 🟡 Fase 3/5
> **Branch:** `beta/control-plane`
> **Baseline:** `main` op 1.144.0
> **Laatst bijgewerkt:** 2026-12-10

Dit document is de werkende roadmap voor de volgende architectuurfase. Het is
bedoeld als gemeenschappelijke backlog, voortgangsoverzicht en beslisdocument.

## 1. Hoe dit document te gebruiken

### Taakstatussen

| Symbool | Betekenis |
|---|---|
| ✅ | afgerond en geaccepteerd |
| 🟡 | in uitvoering |
| ⏳ | gepland |
| ⛔ | geblokkeerd |
| ❓ | beslissing nodig |
| 🔬 | onderzoek / spike nodig |

### Regels

- Taken hebben een vaste ID (`CP-xxx`).
- Een taak is pas ✅ als de acceptatiecriteria zijn gehaald.
- Wijzig dit document bij elke faseovergang.
- Voeg nieuwe taken toe met een nieuw ID; verwijder geen historie.
- **Geen commits of pushes naar `main` zonder expliciete toestemming van de
  gebruiker.**
- Productiebugs gaan naar `main`; de fix wordt daarna naar deze beta-branch
  gehaald.

## 2. Doel

Het huidige systeem stuurt één woning met een beperkte set apparaten goed aan.
De volgende stap is een architectuur waarin:

- elk apparaat via een expliciet contract wordt bestuurd;
- de planner, veiligheidslaag, dead-man en externe planners niet meer
  rechtstreeks om hetzelfde setpoint vechten;
- metingen een betrouwbaarheid en leeftijd hebben;
- meerdere batterijen, auto's, PV-omvormers en warmtepompen ondersteund kunnen
  worden;
- een nieuwe plugin geen wijziging in de kern vereist;
- een storing veilig, voorspelbaar en uitlegbaar is;
- dezelfde software in meerdere woningen kan worden ingezet.

### Scope van deze roadmap

- control-plane en device-architectuur;
- data-quality en commandolevenscyclus;
- plugin- en capability-contracten;
- meervoudige assets;
- observability en veilige uitrol.

### Niet in deze roadmap

- volledige energiemarkt-/handelsintegratie;
- grootschalige multi-tenant SaaS;
- hardwarecertificering;
- vervanging van de bestaande optimizer door een geheel nieuw wiskundig model;
- een compleet nieuwe frontend-frameworkkeuze zonder aparte beslissing.

## 3. Huidige basis: wat al goed is

Deze onderdelen zijn een goede fundering en blijven behouden:

- ✅ canonieke domeinmodellen met pydantic;
- ✅ UTC-tijd, DST-tests en lokale daggrenzen;
- ✅ pluginarchitectuur met `AdapterSnapshot`, `AdapterEvent` en
  `CommandResult`;
- ✅ pluginmanifests en capabilities;
- ✅ scheiding tussen planner en veiligheidslaag;
- ✅ grootboek, kosten, EV-sessies en allocaties;
- ✅ veiligheidslus, DLB, dead-man en watchdog;
- ✅ twee planner-modi (kosten, zelfconsumptie), een uit-stand en de
  vergelijking met geen slimme sturing;
- ✅ HA Ingress, add-on en Docker;
- ✅ uitgebreide testsuite en documentatie.

### Recente basisfixes die als voorwerk gelden

- ✅ Deye Remote Mode-herstel en readback;
- ✅ lokale CT alleen bij expliciete self-consumption;
- ✅ Hold blijft Hold;
- ✅ DLB-meetfeedback en settle;
- ✅ DLB-bevestigingstijd, noodgrens en maximale wachttijd;
- ✅ EV herstart na DLB;
- ✅ 3-fase herstel in Extern slim;
- ✅ null-waarden van warmtepomp blokkeren de lussen niet;
- ✅ prijsgrafiek met vijf niveaus;
- ✅ historische energiegrafiek en apparaatreeksen.

Deze fixes maken de bestaande installatie stabieler, maar **vervangen de
control-plane niet**.

## 4. Doelarchitectuur

```text
┌─────────────────────────────────────────────────────────────┐
│                        UI / API v1                          │
│   overzicht · planning · kosten · apparaten · incidenten    │
└──────────────────────────────┬──────────────────────────────┘
                               │ intents / queries
┌──────────────────────────────▼──────────────────────────────┐
│                     CONTROL PLANE                           │
│  authority resolver · command state machine · device lock    │
│  intentvalidatie · incidenten · audit · gezonde fallback    │
└───────────────┬──────────────────────────────┬──────────────┘
                │ intents                      │ metingen
┌───────────────▼──────────────┐   ┌───────────▼──────────────┐
│       PLANNING SERVICES      │   │      DATA QUALITY        │
│  kosten · zelfconsumptie     │   │ source time · age · seq  │
│  uit · multi                 │   │ stale/unknown · quality  │
└───────────────┬──────────────┘   └───────────┬──────────────┘
                │                              │
┌───────────────▼──────────────────────────────▼──────────────┐
│                    DEVICE REGISTRY                          │
│  rollen · capabilities · limieten · veilige stand · fasen   │
└───────────────┬─────────────────────────────────────────────┘
                │ typed intents
┌───────────────▼─────────────────────────────────────────────┐
│                        PLUGINS                              │
│ Deye · Solis · Marstek · RAEDIAN · Zigbee · HA · ...          │
└─────────────────────────────────────────────────────────────┘
```

### Kernprincipes

1. **Intent, geen directe pluginwrite.** Planner en veiligheid maken een intent;
   de control-plane valideert, prioriteert en voert uit.
2. **Één owner per apparaat.** Geen twee lagen die onafhankelijk hetzelfde
   setpoint schrijven.
3. **Metingen hebben een bron en leeftijd.** Een verse uitlezing is niet
   hetzelfde als een verse waarde.
4. **Capabilities zijn expliciet.** Een plugin zegt welke acties, modes,
   grenzen, readback en vertraging hij ondersteunt.
5. **Veiligheid heeft altijd voorrang.** Maar ook veiligheid schrijft via
   dezelfde commandolevenscyclus.
6. **Geen pluginkennis in de kern.** De kern kent alleen contracten.
7. **Faseer en meet.** Elke fase heeft een acceptatiepoort en een
   terugrolpad.

## 5. Branch- en releasebeleid

### Branches

```text
main                     productie, alleen met expliciete toestemming
beta/control-plane       integratie van deze roadmap
feat/control-plane-*     korte featurebranches → PR naar beta
fix/*                    productiebugfix → main, daarna cherry-pick naar beta
```

### Releases

- `main`: blijft 1.144.x tot de roadmap voldoende ver is;
- beta: `1.145.0-beta.N`;
- aparte HA-add-on: `kd_energy_control_beta`;
- productie-add-on blijft onaangeroerd;
- beta wordt niet automatisch naar main gemerged.

### Feature flags

```text
control_plane.enabled
data_health.enabled
multi_asset.enabled
api_v1.enabled
```

Standaard `false` in productie; in beta per fase aan te zetten.

### Definition of done per fase

Een fase is klaar als:

- de deliverables bestaan;
- de acceptatiecriteria aantoonbaar zijn gehaald;
- documentatie en ADR's zijn bijgewerkt;
- de vorige fase niet is gebroken;
- er een terugrolpad is;
- een demo of gesimuleerd scenario de werking aantoont;
- de gebruikersimpact expliciet is beschreven.

## 6. Roadmap

### Fase 0 — Voorbereiding en veilige beta

**Doel:** een gecontroleerde ontwikkel- en testomgeving.

**Duur:** 1 week

| ID | Taak | Status |
|---|---|---|
| CP-000 | Beta-branch en dit roadmapbestand | ✅ |
| CP-001 | Aparte beta-add-on / testomgeving | ✅ testomgeving in `docker-compose.beta.yml`, gevalideerd op hostpoort 8096 |
| CP-002 | Feature flags toevoegen | ✅ `features.*`, standaard uit |
| CP-003 | ADR: control authority en prioriteiten | ✅ `docs/adr/ADR-001-control-authority.md` |
| CP-004 | ADR: measurement quality | ✅ `docs/adr/ADR-002-measurement-quality.md` |
| CP-005 | ADR: commandolevenscyclus | ✅ `docs/adr/ADR-003-command-lifecycle.md` |
| CP-006 | Plugin- en capability-inventarisatie | ✅ `docs/control-plane/PLUGIN_CAPABILITY_MATRIX.md` |
| CP-007 | CI voor beta-branch en branchprotectie | ✅ main beschermd; beta bewust unprotected tot later |
| CP-008 | Rollback-, backup- en herstelprocedure | ✅ `docs/control-plane/ROLLBACK_AND_BACKUP.md` |

**Acceptatie:** beta-omgeving is gedefinieerd en gescheiden van productie;
main is onaangeroerd; feature flags staan uit. De daadwerkelijke
branchprotectie moet nog in GitHub worden aangezet.

---

### Fase 0 — opgeleverde artefacten

- [`docs/adr/ADR-001-control-authority.md`](../adr/ADR-001-control-authority.md)
- [`docs/adr/ADR-002-measurement-quality.md`](../adr/ADR-002-measurement-quality.md)
- [`docs/adr/ADR-003-command-lifecycle.md`](../adr/ADR-003-command-lifecycle.md)
- [`docs/control-plane/PLUGIN_CAPABILITY_MATRIX.md`](PLUGIN_CAPABILITY_MATRIX.md)
- [`docs/control-plane/BETA_ENVIRONMENT.md`](BETA_ENVIRONMENT.md) — inclusief hostvalidatie op 8096
- [`docs/control-plane/BRANCH_PROTECTION.md`](BRANCH_PROTECTION.md)
- [`docs/control-plane/ROLLBACK_AND_BACKUP.md`](ROLLBACK_AND_BACKUP.md)
- [`docker-compose.beta.yml`](../../docker-compose.beta.yml)

---

### Fase 1 — Data quality en device registry

**Doel:** betrouwbare metingen en een eenduidig apparaatmodel.

**Duur:** 2–3 weken

| ID | Taak | Status |
|---|---|---|
| CP-100 | `Measurement`-model met bron- en ontvangsttijd | ✅ |
| CP-101 | Source-timestamps in alle adapters | 🟡 Deye live gevalideerd; overige adapters volgen |
| CP-102 | Stale/unknown/quality-detectie | ✅ basis in `measurements.py` |
| CP-103 | Actuatie blokkeren bij onbetrouwbare meting | 🟡 safety-gate achter `features.data_health` |
| CP-104 | Device registry met rollen | ✅ `device_registry.py` + API |
| CP-105 | Capability-descriptors per plugin | ✅ expliciete `PluginManifest.commands`; registry valt terug op capabilities |
| CP-106 | Deye CT-timestamp en meetleeftijd corrigeren | ✅ |
| CP-107 | Gezondheid zichtbaar in UI/API | ✅ status + laatste meting; live gevalideerd |

**Acceptatie:** een oude CT-waarde kan niet meer als “vers” doorgaan; de
veiligheidslaag wacht of grijpt veilig in; een apparaat heeft één rol en één
contract.

**Tussenstand:** meetcontract, Deye-CT-brontijd, sequence, stale-helper,
data-health-gate achter de flag, status/UI-uitvoer, device registry en
afgeleide action-contracten zijn gebouwd. De pluginmanifests moeten nog
expliciet eigenaar worden van die contracten.

---

### Fase 2 — Control plane en arbitrage

**Doel:** één voorspelbare regisseur voor alle apparaatsturing.

**Duur:** 4–6 weken

| ID | Taak | Status |
|---|---|---|
| CP-200 | Intent-model | ✅ `Intent`-laag + conversie naar `ControlCommand` |
| CP-201 | Authority/priority resolver | ✅ live: safety blokkeerde user-commando |
| CP-202 | Command state machine | ✅ observed, expired en failed |
| CP-203 | Per-apparaat owner en lock | ✅ per-asset lock en autoriteit |
| CP-204 | Safety/dead-man als hoogste prioriteit | ✅ safety blokkeert/ stuurt live; dead-man centraal geregistreerd |
| CP-205 | Externe EV-planner als intentbron | 🟡 handmatige/externe EV-intenties via dezelfde API |
| CP-206 | Hold/self-consumption-semantiek centraal | 🟡 centrale modevalidatie; adapter-semantiek blijft leidend |
| CP-207 | Incidenten- en auditlog | ✅ in-memory + persistent audit_log + dashboardpaneel |
| CP-208 | Planner en DLB laten intents sturen | ✅ alle paden via `_apply_control`/Intent achter flag |
| CP-209 | Conflictsimulaties en acceptatiedemo | ✅ live Deye SET_POWER, EV-authority en DLB-batterijtest |

**Acceptatie:** DLB versus Extern slim, Hold versus CT, plan versus safety en
een achtergebleven setpoint leveren één voorspelbaar resultaat. Geen directe
adapterwrite meer buiten de control-plane.

---

### Fase 3 — Plugin- en device-abstractie

**Doel:** nieuwe hardware toevoegen zonder kernwijziging.

**Duur:** 3–5 weken

| ID | Taak | Status |
|---|---|---|
| CP-300 | Generieke intent-naar-pluginvertaling | ✅ contractvalidatie vóór dispatch |
| CP-301 | Meerdere assets per rol | 🟡 registry kan het; actieve EV-limiet is één |
| CP-302 | EV-contract: current, phase, profile, start/stop | ✅ expliciete plugincontracten + conformance |
| CP-303 | Batterijcontract: signed power, modes, readback | ✅ modes/readback gevalideerd |
| CP-304 | PV-curtail en warmtepomp/SG-Ready-contract | ✅ manifestcontracten |
| CP-305 | Plugin-conformanceharness | ✅ pytest-conformance |
| CP-306 | OCPP 2.0.1-verkenning en phase-support | ⛔ OCPP tijdelijk verwijderd; later opnieuw toevoegen met testcharger |
| CP-307 | Documentatie voor pluginbouwers | ✅ contractuitleg in `docs/PLUGINS.md` |

**Acceptatie:** een nieuwe plugin toevoegen vereist geen wijziging in
`engine.py`, optimizer of veiligheidslogica.

---

### Fase 4 — Planning voor meerdere assets

**Doel:** een willekeurige woning met meerdere apparaten veilig plannen.

**Duur:** 4–8 weken

| ID | Taak | Status |
|---|---|---|
| CP-400 | Multi-battery, multi-EV en multi-PV | ⛔ multi-EV uitgesteld; één laadpunt/auto wordt afgedwongen |
| CP-401 | Rolgebaseerde planningsdoelen | 🟡 registryrollen aanwezig; optimizerdoelen volgen |
| CP-402 | Planvalidatie tegen device-contracten | ✅ `plan_validation.py` + runtime-integratie |
| CP-403 | Optionele forecastlaag en onzekerheid | ⏳ |
| CP-404 | Strategieën als losse plugins | 🔬 ontwerp nodig; de twee modi blijven in de kern, een uitgewerkte preset komt pas terug volgens ADR-005 |
| CP-405 | Simulatie van een complexe woning | ✅ contracttest met 2 batterijen, 2 EV’s, 2 PV en warmtepomp |

**Acceptatie:** een gesimuleerde woning met twee batterijen, twee auto's, twee
PV-omvormers, een warmtepomp en slimme stekkers levert een veilig en
uitvoerbaar plan.

---

### Fase 5 — Bediening, API en operations

**Doel:** een beheerbaar en ondersteunbaar product.

**Duur:** 3–5 weken

| ID | Taak | Status |
|---|---|---|
| CP-500 | Versioned API `/api/v1` en typed modellen | ✅ typed response-modellen achter flag |
| CP-501 | UI-componenten en typed client | ✅ systeempagina + Python- en JS-v1-client |
| CP-502 | Alerting en externe watchdog | ⏳ |
| CP-503 | Configuratiemigraties en secrets | ✅ OCPP-migratie en geredigeerde configback-up |
| CP-504 | Backup/restore en remote diagnostics | ✅ volledige SQLite-back-up + gestagede restore + diagnostics |
| CP-505 | Incidenten- en gezondheidspagina | ✅ Systeem-tab met adapters, data-health, autoriteit, audit en back-up |

**Acceptatie:** een storing is zonder SSH te diagnosticeren; configuratie kan
veilig migreren en terugrollen; de UI is modulair uitbreidbaar.

---

### Fase 6 — Praktijkvalidatie en uitrol

**Doel:** van beta naar productie.

**Duur:** 4+ weken

| ID | Taak | Status |
|---|---|---|
| CP-600 | Shadow mode naast bestaande regeling | ✅ live gevalideerd met echte Deye-commando’s |
| CP-601 | Vergelijking plan versus werkelijkheid | ✅ shadow-beslissing versus echt adapterresultaat vastgelegd |
| CP-602 | Gefaseerde activering per feature flag | ⏳ |
| CP-603 | Storingstests en herstelvalidatie | 🟡 tests voor authority, backup/restore en contractfouten |
| CP-604 | Productie-uitrol en rollback | ⏳ |
| CP-605 | Documentatie en beheeroverdracht | ⏳ |

**Acceptatie:** minimaal een week zonder onverwachte interventies in de
gesimuleerde woning, daarna gecontroleerde activering in de echte woning.

## 7. Wat is al gedaan?

### Bestaande basis

| Onderdeel | Status |
|---|---|
| Pluginarchitectuur | ✅ |
| Planner/veiligheid-scheiding | ✅ |
| Grootboek en kosten | ✅ |
| EV-sessies | ✅ |
| Deye/Solis/Marstek/RAEDIAN/HA-adapters | ✅ |
| DLB, dead-man en watchdog | ✅ |
| Twee planner-modi, uit-stand en nulmeting-vergelijking | ✅ |
| Webinterface en HA-add-on | ✅ |
| Tests en documentatie | ✅ |

### Voorwerk uit de afgelopen periode

| Fix | Status |
|---|---|
| Deye Remote Mode-herstel | ✅ |
| Lokale CT alleen bij self-consumption | ✅ |
| Hold blijft Hold | ✅ |
| DLB-meetfeedback en settle | ✅ |
| DLB-bevestigingstijd en noodgrens | ✅ |
| EV zachte herstart na DLB | ✅ |
| 3-fase herstel in Extern slim | ✅ |
| Warmtepomp-nullwaarden blokkeren lussen niet | ✅ |
| Prijsniveaus in de grafiek | ✅ |
| Historische energiegrafiek en apparaatreeksen | ✅ |

Deze lijst is **geen** bewijs dat de control-plane af is. Het is de stabiele
basis waarop de roadmap verder bouwt.

## 8. Wat ontbreekt nog voor een willekeurige woning?

Naast de control-plane is dit nodig:

1. **Commissioning**
   - apparaten toevoegen zonder code;
   - rollen en fasen toewijzen;
   - capabilities testen;
   - veilige stand configureren.

2. **Hardware-supportmatrix**
   - firmwareversies;
   - bekende beperkingen;
   - fallback per plugin;
   - teststatus.

3. **Meerdere energiedragers**
   - meerdere accu's;
   - meerdere auto's;
   - warmtepomp;
   - PV en curtailment;
   - noodstroom.

4. **Operationele ondersteuning**
   - remote diagnostics;
   - alarmering;
   - updates en rollback;
   - support zonder woningtoegang;
   - privacy en logging.

5. **Multi-home**
   - home-id;
   - gescheiden configuratie en data;
   - gedeelde modelregistry;
   - tenantisolatie;
   - schaalbare opslag.

## 9. Open beslissingen

| ID | Beslissing | Advies |
|---|---|---|
| D-001 | Langdurige beta-branch of trunk+flags? | Beta-branch, met wekelijkse rebase en kleine PR's |
| D-002 | SQLite of PostgreSQL als standaard? | SQLite voor één woning; Postgres voor multi-home |
| D-003 | API-versie nu invoeren? | Ja, `/api/v1` vóór externe integraties |
| D-004 | OCPP 2.0.1 nu of later? | OCPP voorlopig verwijderd; later correct terugzetten |
| D-005 | Warmtepomp volledig besturen? | Alleen via expliciete capability en veilige fallback |
| D-006 | Meerdere woningen in één proces? | Niet in fase 1–4; aparte deployment per woning |
| D-007 | UI-framework vervangen? | Niet nu; eerst componenten en typed API |

## 10. Risico's en mitigaties

| Risico | Mitigatie |
|---|---|
| Grote big-bang refactor | Faseer, feature flags, beta-add-on |
| Regressie in productie | Main blijft stabiel; fixes apart |
| Plugin-specifieke logica lekt in de kern | Capability-contracten en conformanceharness |
| Data-quality wordt te ingewikkeld | Klein beginnen: source time, age, stale |
| Meerdere assets maken de planner onbeheersbaar | Eerst registry en contracten, daarna planning |
| Beta wordt te lang een fork | Wekelijkse rebase en kleine PR's |
| Onvoldoende hardware voor validatie | Simulator en contracttests als primaire poort |

## 11. Referenties en ontwerprichtingen

- OpenADR 3 en DER-flexibiliteit —
  <https://www.openadr.org/der_v2g>
- SunSpec DER Information Model / IEEE 1547 —
  <https://sunspec.org/wp-content/uploads/2025/01/SunSpec-DER-Information-Model-Specification-V1-2.pdf>
- Home Assistant Integration Quality Scale (device registry en
  kwaliteitsniveaus) —
  <https://developers.home-assistant.io/docs/core/integration-quality-scale/>
- IEC 60269 / gG-zekeringkarakteristieken voor de veiligheidslaag —
  alleen als conservatieve bovengrens, nooit als normale regelgrens.

## 12. Eerstvolgende actie

Fase 0 is afgerond. De eerstvolgende actie is fase 1, in deze volgorde:

1. **CP-100** — `Measurement`-model met bron- en ontvangsttijd.
2. **CP-101** — source-timestamps in de Deye-adapter en de relevante
   meetbronnen.
3. **CP-102** — stale/quality-detectie.
4. **CP-103** — data-health-gate achter `features.data_health`.
5. **CP-104/105** — device registry en capability-descriptors.
6. **CP-106/107** — Deye CT-leeftijd corrigeren en gezondheid zichtbaar maken.

Werkafspraak: kleine, afzonderlijke wijzigingen op beta; geen main-wijzigingen
zonder expliciete toestemming.

## Fase 1 — live beta-meting (2026-12-10)

Beta read-only gevalideerd tegen dezelfde Deye/Waveshare als productie:

- `safe_mode=true`;
- `optimizer.dry_run=true`;
- alleen de Deye-adapter actief;
- `control_enabled=false`;
- `features.data_health=true`;
- geen commando's verstuurd;
- productie bleef ongewijzigd.

Gemeten via `/api/status`:

```text
received_ts   : elke ~2,4 s
source_ts     : elke ~4,9 s, alleen bij gewijzigde CT-waarden
sequence      : loopt op bij nieuwe CT-waarde
received_age  : 0,3–2,3 s
source_age    : 0,3–5,9 s
```

Dat bevestigt dat de Deye-CT ongeveer elke 4–5 seconden nieuwe
vermogensregisters publiceert en dat `received_ts` daar niet meer mee wordt
verward.
