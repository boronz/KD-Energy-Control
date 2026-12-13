# ADR-004 — Taken: door de gebruiker programmeerbare regels

- **Status:** Accepted (beta)
- **Datum:** 2026-12-11
- **Fase:** MVP-2 (graaf-canvas, Ja/Nee/Onbekend)
- **Versie:** 1.153.0
- **Feature flag:** `features.tasks` (standaard `false`)

## Context

Elke nieuwe klantwens met betrekking tot energiegedrag wordt nu als aparte
functie gebouwd: een configuratieveld, een tak in de engine, een API-endpoint,
een UI-paneel en tests. Voorbeelden die al in de code staan:

- de accu tijdens een EV-sessie op hold zetten;
- de accu handmatig laten ondersteunen tijdens `fast`;
- de energieprioriteit tussen EV en accu;
- het dynamische batterijdoel vóór een duur venster;
- de EV-modi `pv`, `min_pv`, `smart` en `fast`.

Dat levert veel code op voor één situatie, en iedere nieuwe situatie raakt
dezelfde vijf lagen. De gebruiker vroeg daarom om een algemene manier waarop
hij of zij zelf randgevallen kan instellen, zoals bij node-gebaseerde flow-editors, zonder dat wij
per randgeval code schrijven.

Onderzoek naar Home Assistant, openHAB, evcc, EMHASS en openEMS laat
zien:

1. een **eindige kaartcatalogus** met **onbeperkte gebruikersregels** is het
   model dat schaalt (dit model);
2. **gebeurtenissen** (edge) en **toestanden** (level) moeten verschillend
   worden behandeld; gebruikers halen ze anders door elkaar (Huang & Cakmak,
   2015);
3. **conflicten tussen regels** zijn het echte probleem, niet de syntax
   (SIGFRID, 2025);
4. vrije YAML/Jinja of Python zorgt voor debugging- en veiligheidslast
   (68% van de HA-forumproblemen gaat over debugging; sandbox-escapes in
   Python-gebaseerde regelengines);
5. energie vraagt om **randvoorwaarden in de planner**, niet alleen om
   setpoints; een setpoint wordt bij de volgende solve overschreven.

### Prior art en rechten

Node-gebaseerde editors bestaan al langer, onder andere Node-RED, openHAB en
Homey Advanced Flow. Taken is een eigen implementatie; er is geen code,
grafisch materiaal of merk van derden overgenomen. Genoemde producten zijn
eigendom van hun respectievelijke eigenaren en worden alleen ter vergelijking
genoemd.

## Beslissing

We bouwen **Taken** in de app: een declaratieve laag met een gesloten
kaartcatalogus. De kaarten zijn code; de taken zijn data.

### 1. Twee soorten taken

| Soort | Semantiek | Gebruik |
|---|---|---|
| **Beleid** (`policy`) | Zolang alle voorwaarden kloppen, geldt de actie. Vervalt de voorwaarde, dan vervalt de actie automatisch. | Blijvende grenzen: "accu niet onder 30% tot 21:00", "EV niet uit accu bij dure stroom". |
| **Gebeurtenis** (`event`) | Precies één `Als`-kaart; voorwaarden worden op dat moment gecontroleerd; acties vuuren één keer. | Meldingen en eenmalige schakelingen. |

Beide gebruiken dezelfde catalogus en dezelfde graaf-editor. Het onderscheid is
expliciet in de UI, omdat uit onderzoek blijkt dat gebruikers state- en
event-triggers anders interpreteren.

### 2. Eén graaf met Ja/Nee/Onbekend

Een taak is een gerichte graaf van kaarten. Elke kaart heeft één invoer en
één of meer uitgangen:

| Kaart | Uitgangen |
|---|---|
| `Als` | `next` |
| voorwaarde | `true` (Ja), `false` (Nee), `error` (Onbekend) |
| actie | `next` |

- Een **beleid** start bij alle knopen zonder inkomende verbinding (in de
  praktijk één voorwaarde of actie); de virtuele **Start**-kaart is alleen
  visueel.
- Een **gebeurtenis** start bij precies één `Als`-kaart; andere startknopen
  zijn niet toegestaan.
- Een `Nee`- of `Onbekend`-tak kan een eigen actie krijgen. Zo vervangt de
  graaf de vroegere "alle voorwaarden moeten waar zijn"-beperking door
  expliciete vertakkingen.
- Onbekende data gaat naar `Onbekend`. Is die poort leeg, dan stopt de route
  en gebeurt er niets. Dat is dezelfde veilige drie-waarden-semantiek als
  voorheen, maar nu zichtbaar.
- Per kaart is er maximaal één inkomende verbinding en per poort maximaal één
  uitgaande verbinding. Samenvoegen en `ANY`/`ALL`-blokken komen later.
- Posities (`x`, `y`) worden opgeslagen. Ze veranderen de semantiek niet en
  resetten de dwell-state niet bij het opslaan.

Bestaande taken uit de kolommenversie (`triggers`, `conditions`, `actions`)
worden bij het laden automatisch omgezet naar een lineaire graaf:
`Als → voorwaarde ─Ja→ voorwaarde ─Ja→ actie → actie`.

### 3. Drie soorten acties

| Effect | Uitvoering | Voorbeeld |
|---|---|---|
| `event` | Eenmalig via de control-plane met `ControlSource.TASK`. | Melding, stekker aan/uit. |
| `sustained` | Wordt als override aan de bestaande regelaars meegegeven (EV-controller, `_apply_slot`). De regelaar blijft eigenaar van ramp, dwell en throttling. | EV-stroom begrenzen, accu-hold, warmtepomp aan/uit. |
| `planner` | Wordt vóór de solve in `OptimizationParams` en de MILP ingebracht. | "Accu mag de auto niet ondersteunen", "vloer-SoC tot 21:00", "max. laadprijs". |

Een `sustained`-actie stuurt **geen** eigen commando naar de control-plane.
Doet zij dat wel, dan bezet de taak de per-asset-authority en kan de
EV-controller niet meer bijregelen. Daarom zijn het invoerwaarden voor de
bestaande lussen; alleen `event`-acties gaan rechtstreeks door de
control-plane.

### 4. Conflictresolutie

- **Grenzen stapelen:** meerdere taken die de EV-stroom of een verbod zetten,
  worden gecombineerd; de strengste waarde wint. Voor een maximale laadprijs
  en een SOC-vloer geldt op dit moment dat de hoogste prioriteit de waarde
  bepaalt; de lagere taak verschijnt als `overruled` in de trace.
- **Tegenstrijdige standen** (hold versus setpoint, warmtepomp aan versus uit)
  worden door `priority` beslist; de verliezer staat als `overruled` in de
  trace.
- **Onbekend blokkeert:** ontbreekt een prijs, SoC of meting, dan is het
  resultaat `onbekend` en wordt er niets toegepast. Nooit een aanname.
- **Beleid wordt elke ronde opnieuw geëvalueerd.** Er is geen opgeslagen
  "loopt nog"-toestand en dus geen verloren delay na een herstart.

### 5. Veiligheid

- Kaarten zijn **capability-gated**: een EV-kaart verschijnt alleen als er een
  EV-laadpunt is; een actie alleen als het apparaat de capability heeft.
- Waarden worden geklemd op de configuratie en de apparaatlimieten.
- De veiligheidslaag en DLB blijven altijd boven de taken staan.
- Een taak kan de feature flag, `safe_mode`, zekeringgrenzen, SOC-grenzen of
  het dead-man-mechanisme niet uitschakelen.
- Na vijf mislukte **gebeurtenisacties** stopt de runtime die taak (circuit
  breaker) en verschijnt een waarschuwing. Aangehouden acties tellen nog niet
  mee.
- De planner-randvoorwaarden zijn **beperkingen**. Een taak mag netladen of
  batterij-export niet verruimen als de configuratie dat niet toestaat.
- **Los van de planner.** Een taak heeft `run_without_planner` (standaard
  `false`). Zonder die vlag wordt de taak overgeslagen zolang de planner op
  `off` staat. Met de vlag blijven gebeurtenissen en aangehouden accu- en
  warmtepompacties werken, via een planloos pad met dezelfde gate,
  control-plane-prioriteit en audit; plannerkaarten zijn dan inert omdat er geen
  plan is.

### 6. Geen programmeertaal

Er komen **geen** loops, variabelen, delays, scripts, Jinja-templates of vrije
expressies. De taal bestaat uit:

- `Als` (alleen gebeurtenissen), `En` (voorwaarden), `Dan` (acties);
- vergelijkingen op een vaste, getypeerde context;
- `minstens X minuten` op voorwaarden;
- `niet` op voorwaarden.

Dat is bewust minder dan bij bestaande flow-editors. De complexiteit die daarmee verdwijnt
(delay-state, variabelen, regelinterferentie) weegt zwaarder dan de vrijheid
die zij toevoegt. Nieuwe behoeften worden opgelost met een nieuwe **kaart**,
niet met een nieuwe taalconstructie.

### 7. Opslag, API en UI

- Opslag in `config.json` onder `tasks.items`, met `interval_s` en
  `max_tasks`. Zo blijven back-up, restore en de HA-add-onopties kloppen.
- REST: `GET/POST /api/tasks`, `GET/PUT/DELETE /api/tasks/{id}`,
  `/api/tasks/catalog`, `/api/tasks/templates`, `/api/tasks/validate`,
  `/api/tasks/test`, `/api/tasks/{id}/trace`, `/api/tasks/enabled`,
  `/api/tasks/notifications`, `/api/tasks/export.yaml` en
  `/api/tasks/import`.
- UI: een nieuwe tab **Taken** met een canvas-editor met sleepbare kaarten,
  Ja/Nee/Onbekend-poorten, actieketens, pan/zoom, een inspector per kaart,
  testknop, uitleg per knoop en een trace per taak.
- Sjablonen zijn content: vijf voorbeelden die de gebruiker kan toevoegen en
  aanpassen.

### 8. Plannerkoppeling

De eerste planner-randvoorwaarde is "accu mag de auto niet ondersteunen". In
de MILP wordt dat één lineaire ongelijkheid per slot:

```text
battery_discharge[t] ≤ baseload[t] + hp_power[t] + M · (1 − ev_on[t])
```

Met `M = max_discharge`. Als de EV laadt, dekt de accu alleen het huis; laadt
de EV niet, dan is de beperking inactief. De heuristische fallback begrenst de
ontlading op dezelfde manier. Zo blijft het gedrag ook zonder MILP veilig.

De tweede is een SOC-vloer tot een tijdstip:

```text
soc[t] ≥ floor_kwh   voor alle slots vóór het tijdstip
```

De vloer wordt geklemd op de huidige SoC, zodat een onhaalbare wens de solve
nooit infeasible maakt.

## Alternatieven

| Alternatief | Waarom niet |
|---|---|
| Home Assistant-automatiseringen via MQTT | Vereist HA, kan geen planner-randvoorwaarden zetten, en de planner overschrijft setpoints binnen een kwartier. Twee breinen. |
| Vrije YAML/Jinja (HA-model) | Geen types, debugginglast, YAML-valkuilen (booleans, indentatie) en geen veilige koppeling met de planner. |
| Node-gebaseerd canvas | In eerste instantie te duur geacht in vanilla JS en op mobiel. Na de eerste versie toch gebouwd, omdat de Ja/Nee/Onbekend-vertakkingen precies passen op de drie-waarden-logica en de gebruikerservaring sterk verbeteren. Geen `ANY`/`ALL`-blokken in deze fase. |
| Python-scripts in de app | Sandbox-escape-risico, geen voorspelbare latentie, geen capability-gating. |
| Alleen vaste beleidsprofielen | Dekt de eenvoudige gevallen, maar niet de combinaties die de gebruiker zelf wil maken. |

## Gevolgen

### Positief

- Een nieuwe randgeval is een nieuw taakdocument, geen release.
- De planner wordt niet meer bevochten met ad-hocsetpoints.
- Uitleg en testbaarheid zijn ingebouwd (trace, testknop, uitleg per
  voorwaarde).
- Nieuwe plugins komen automatisch in het taaksysteem zodra zij de juiste
  capabilities hebben.
- De basis-HEMS blijft klein; de lange staart wordt gebruikersdata.

### Negatief

- De kaartcatalogus is een nieuwe onderhouds- en documentatielast.
- De UI is het duurste onderdeel (vanilla JS, geen build-stap).
- Support verschuift van "jullie bouwen het" naar "de gebruiker stelt het
  in"; trace en testknop zijn daarom geen extra's maar noodzaak.
- Planner-randvoorwaarden worden op solve-moment geëvalueerd, niet elke 5 s.
  Een beleid dat snel flipt, kan extra herplanningen veroorzaken.

## Implementatie en acceptatie

Geïmplementeerd:

1. `hems/core/tasks/` — graafmodel, catalogus, context, evaluator, templates.
2. `hems/runtime/tasks_engine.py` — context, status, circuit breaker.
3. `ControlSource.TASK` + autoriteit 60.
4. MILP- en heuristiekrandvoorwaarden voor EV-accusteun en SOC-vloer.
5. API en canvas-UI.
6. Tests voor catalogus, driedubbele logica, dwell, randen, vertakkingen,
   graafvalidatie, migratie, conflicten, planner, API en configuratie.

Acceptatie:

- [x] Een taak is een graaf met Ja/Nee/Onbekend-vertakkingen en actieketens.
- [x] Een bestaande kolommen-taak wordt zonder verlies naar een graaf gemigreerd.
- [x] Onbekende data volgt de Onbekend-poort; zonder die tak stopt de route.
- [x] Een nieuwe taak aanmaken vereist geen Python en geen herstart.
- [x] Een beleid vervalt automatisch als de voorwaarde vervalt.
- [x] Onbekende data leidt nooit tot een actie.
- [x] Twee taken met tegengestelde grenzen geven een deterministisch resultaat
      en een zichtbare `overruled`-melding.
- [x] De veiligheidslaag en DLB winnen altijd.
- [x] Een herstart laat geen taaktoestand achter.
- [x] De MILP en de heuristiek respecteren "geen accu naar de auto".
- [x] De feature staat achter `features.tasks` en is standaard uit.

## Open punten

- YAML-importdialoog in de webinterface (de API en export bestaan al).
- Meldingenpaneel in de webinterface (de API bestaat al).
- Samenvoegen, `ANY`/`ALL`-blokken en slepen van poort naar poort.
- Extra kaarten voor warmtepomp, stekkers en notificaties buiten de app.
- Geleerde of voorgestelde taken op basis van historie.
