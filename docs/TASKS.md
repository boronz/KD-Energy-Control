# Taken — zelf regels maken

> **Status:** beta, achter `features.tasks`.
> De functie is standaard uit. Zet haar aan via **Taken → Taken aanzetten**
> of met `POST /api/tasks/enabled`.

Met **Taken** stel je zelf regels samen zonder code, op een visueel canvas
met kaarten en vertakkingen. Kaarten zijn knopen; je sleept ze, verbindt ze en
kiest per voorwaarde een uitgang.

```text
Start → Auto is aangesloten ─Ja→ Laadmodus is Snel ─Ja→ Prijs > 22 ct ─Ja→ Accu mag auto niet ondersteunen
                                                                    └Nee→ (leeg: niets doen)
```

Er zijn twee soorten taken:

| Soort | Wat het doet | Voorbeeld |
|---|---|---|
| **Beleid** | Wordt elke ronde opnieuw gevolgd. Bereikte acties gelden zolang de route klopt; vervalt de route, dan vervalt de actie automatisch. | "Zolang de auto snel laadt en de stroom duur is, mag de accu de auto niet ondersteunen." |
| **Gebeurtenis** | Start bij precies één `Als`-kaart. Daarna loopt de graaf één keer; bereikte acties vuren. | "Stuur elke ochtend om 06:30 een melding als de auto nog niet vol is." |

Een beleid heeft geen `Als`-kaart nodig: de engine evalueert het elke ronde
(standaard elke 5 seconden) vanaf de virtuele **Start**-kaart. Daardoor is er
geen omgekeerde regel nodig om iets weer uit te zetten, en na een herstart
blijft er geen oude toestand hangen.

## Een taak maken

De pagina is een drieluik: links de lijst met regels en sjablonen, in het
midden het canvas, rechts de inspector.

1. Open de tab **Taken**.
2. Kies **+ Nieuwe regel** of een sjabloon uit de lijst links.
3. Rechts onder **Taak → Instellingen** geef je de regel een naam, soort en
   prioriteit en zet je hem aan of uit.
4. Voeg de eerste kaart toe met **+ Kaart toevoegen** (of de **+** op de
   Start-kaart).
5. Klik op een gekleurde poort van een kaart om een vertakking te maken.
6. Klik op een kaart om de inspector te openen; daar stel je de velden in,
   dupliceer of verwijder je de kaart en zie je de laatste uitvoer.
7. Gebruik **Simuleren** om de route en het resultaat te zien.
8. Kies **Activeren** (nieuwe of gepauzeerde regel) of **Opslaan**.

Importeren en exporteren staan onderaan de linkerkolom. Alleen beheerders
kunnen taken wijzigen; lezen mag iedereen.

## Het canvas

![Taken-canvas: kaarten met Ja/Nee/Onbekend-vertakkingen](images/tasks-canvas.png)

De editor is een eigen implementatie; er is geen code, grafisch materiaal of
merk van derden overgenomen.

Op mobiel staat het canvas bovenaan, daaronder de lijst met regels en pas
daarna de inspector.

![Taken-canvas op mobiel](images/tasks-canvas-mobile.png)

- **Sleep** een kaart om hem te verplaatsen. De positie wordt opgeslagen.
- **Sleep de achtergrond** om te pannen; gebruik het wiel of de zoomknoppen om
  te zoomen. **Passend** zet alles in beeld.
- **Sleep van een poort naar een bestaande kaart** om ze te verbinden; de
  kleur van de lijn volgt de poort.
- **Klik op een poort** om een nieuwe kaart aan die uitgang te hangen.
- **Klik op een verbinding** om hem te selecteren en te verwijderen.
- **Klik op een kaart** om de inspector te openen; daar stel je de velden in,
  dupliceer je de kaart of verwijder je hem. De inspector toont ook de laatste
  uitvoer van die kaart.
- **Actieketens**: een `Dan`-kaart heeft één uitgang (`next`); daar hang je de
  volgende actie aan.
- **Knoppen onder het canvas**: links het aantal knopen en verbindingen, rechts
  de zoomknoppen en **Passend**.

### Poorten: Ja, Nee, Onbekend

Een voorwaarde heeft drie uitgangen:

| Poort | Betekenis |
|---|---|
| **Ja** (groen) | De voorwaarde is waar. |
| **Nee** (oranje) | De voorwaarde is onwaar. |
| **Onbekend** (rood) | De prijs, SoC of meting ontbreekt. Er wordt niets aangenomen. |

Dit is de drie-waarden-logica uit de engine. Een lege poort betekent: stop
hier, doe niets. Zo kun je een `Nee`-tak bijvoorbeeld de accu juist wél laten
ondersteunen, terwijl de `Ja`-tak hem blokkeert.

De `Als`-kaart van een gebeurtenis heeft één uitgang (`next`). Een beleid start
bij de virtuele **Start**-kaart; die heeft geen instellingen en kan niet
verdwijnen.

## Voorbeeld 1 — geen accu naar de auto bij dure stroom

Dit is de oorspronkelijke wens uit de praktijk.

**Beleid: "Geen accu naar de auto bij dure stroom"**

```text
Start → Auto is aangesloten ─Ja→ Laadmodus is "Snel" ─Ja→ Prijs > 22 ct (5 min) ─Ja→ Accu mag auto niet ondersteunen
                                                                              └Nee→ (leeg)
```

De actie is een **planner-randvoorwaarde**. De MILP krijgt één extra
ongelijkheid: tijdens een laadblok mag de accu alleen het huis voeden, niet de
auto. De accu mag dus wel het huis blijven ondersteunen en de EV blijft laden
van PV en net. Zodra de prijs zakt of de auto stopt, vervalt de beperking bij
de volgende solve.

Zonder deze kaart zou je een setpoint naar de accu sturen; de planner
overschrijft dat bij de volgende ronde. Daarom is dit een plannerkaart en geen
gewone actie.

## Voorbeeld 2 — accu laden in de goedkope nacht

**Beleid: "Accu laden in goedkope nacht"**

```text
Start → Tijdvenster 23:00–06:00 ─Ja→ Prijs < 15 ct ─Ja→ Accu-SoC < 90% ─Ja→ Netladen ja → Max. laadprijs 15 ct
```

Netladen moet in de installatie zijn aangezet én fiscaal bevestigd. Een taak
mag dat niet verruimen: staat netladen uit, dan doet de kaart niets en blijft
de veilige configuratie leidend.

## Voorbeeld 3 — melding als de auto niet op tijd vol is

**Gebeurtenis: "Melding als de auto niet op tijd vol is"**

```text
Als: Elke dag 06:30 → Auto is aangesloten ─Ja→ Auto-SoC < 80% ─Ja→ Planning zegt "niet laden" ─Ja→ Stuur melding
```

Meldingen zijn beschikbaar via `GET /api/tasks/notifications` en het auditlog.
Een meldingenpaneel op de Taken-pagina en een pushkanaal ontbreken nog; zie
[STATUS.md](STATUS.md#taken).

## Kaarten

De catalogus is bewust klein en gesloten. Een kaart verschijnt alleen als de
installatie het bijbehorende onderdeel heeft.

### Als-kaarten (gebeurtenissen)

| Kaart | Extra |
|---|---|
| Prijs stijgt boven / daalt onder | drempel, inkoop of teruglevering |
| Prijs wordt negatief | — |
| Prijsniveau verandert | niveau of "elk niveau" |
| Goedkoopste kwartier begint | — |
| Auto wordt aangesloten / losgekoppeld | — |
| Auto begint / stopt met laden | — |
| Accu-SoC stijgt boven / daalt onder | percentage |
| Netafname stijgt boven | watt |
| Zonproductie stijgt boven | watt |
| Nieuwe planning | — |
| Planning onhaalbaar | — |
| Zekeringbewaking grijpt in | — |
| Elke dag om | lokale tijd |
| Elke N minuten | 1–1440 |

### Voorwaarden

| Kaart | Extra |
|---|---|
| Prijs is hoger / lager dan | drempel, prijssoort, minimale duur |
| Prijsniveau is | niveau, minimale duur |
| Tijdvenster | van, tot, weekdagen (mag over middernacht) |
| Auto is aangesloten / aan het laden | — |
| Laadmoment actief | EV, accu, EV of accu, EV én accu; korte dips (< 2 min) tellen niet als stoppen |
| Laadmodus is | uit, slim, snel, PV, PV + minimum |
| Auto-SoC is hoger / lager dan | percentage, minimale duur |
| Accu-SoC is hoger / lager dan | percentage, minimale duur |
| Accu zit op de reserve | — |
| Fasestroom is hoger dan | ampère, minimale duur |
| Zekeringruimte is kleiner dan | ampère, minimale duur |
| Zekeringbewaking is actief | DLB actief (vanaf de DLB-drempel, inclusief nood), minimale duur |
| Noodafschakeling is actief | tijdens noodafschakeling en herstel, minimale duur |
| Zonproductie is hoger dan | watt, minimale duur |
| Planning zegt | auto laden, auto niet laden, accu laden, accu ontladen, afregelen |
| Apparaat is online | apparaat |
| Apparaatvermogen is hoger dan | apparaat, watt, minimale duur |

Elke voorwaarde kan met **niet** worden omgekeerd. **Minstens X minuten**
betekent dat de voorwaarde aaneengesloten waar moet zijn; valt zij terug, dan
begint de teller opnieuw.

Voor **Laadmoment actief** geldt daarnaast een release-grace van 2 minuten:
een korte dip in batterijvermogen of EV-status, of een kort ontbrekende
meting, beëindigt het laadmoment niet. Pas na 2 minuten onafgebroken
onwaar/onbekend vervalt de voorwaarde. Dit voorkomt dat een apparaat tijdens
het laden steeds aan en uit gaat.

### Acties

| Kaart | Effect | Extra |
|---|---|---|
| Beperk EV-laadstroom tot | aangehouden | ampère |
| Pauzeer het laden | aangehouden | — |
| Houd de accu op 0 W | aangehouden | — |
| Stuur de accu naar vermogen | aangehouden | watt (positief laden, negatief ontladen) |
| Accu mag niet ontladen | aangehouden | — |
| Warmtepomp aan / uit | aangehouden | alleen bij een schakelbare warmtepomp; herstel na vervallen |
| Houd apparaat uit of aan | aangehouden | stekker, stand; herstel na vervallen |
| Accu mag de auto ondersteunen | planner | ja/nee |
| Accu van het net laden | planner | ja/nee (alleen beperken) |
| Maximale laadprijs voor de accu | planner | ct/kWh |
| Houd accu boven waarde tot | planner | percentage, tijd |
| Stuur melding | eenmalig | tekst, soort |
| Zet stekker aan / uit | eenmalig | stekker |
| Stuur apparaat naar vermogen | eenmalig | stekker, watt |

**Houd apparaat uit of aan** stuurt de gekozen stekkerstand en controleert na
de opdracht de werkelijke schakelaarstand. Een niet-bevestigde opdracht wordt
met een korte backoff herhaald; blijft bevestiging uit, dan verschijnt een
waarschuwing. De vastgehouden stand wordt over een herstart of
configuratiewijziging heen bewaard, zodat de stekker niet onbedoeld uit blijft
staan. Vervalt de taak, dan herstelt een uit-taak naar **aan** en een aan-taak
naar de stand van vóór de taak (of uit als die onbekend was).

**Warmtepomp aan / uit** werkt op dezelfde manier, maar is alleen beschikbaar
als de geconfigureerde warmtepomp daadwerkelijk `SET_ON_OFF` ondersteunt. Een
alleen-lezen warmtepomp (zoals de Sparrow P60) kan hiermee niet worden
geschakeld; de node wordt dan niet aangeboden.

### DLB, noodafschakeling en Taken

De DLB en de noodafschakeling sturen sinds 1.171.0 **alleen EV en batterij**.
Stekkers en warmtepompen worden nooit automatisch door de veiligheidslaag
geschakeld. Wil je dat een apparaat bij netbelasting of nood wordt
uitgeschakeld, maak dan een beleidstaak:

- **Alleen bij de noodgrens**: voorwaarde **Noodafschakeling is actief** +
  actie **Houd apparaat uit of aan** (of **Warmtepomp aan / uit**). Zodra de
  noodfase en het herstel voorbij zijn, herstelt de taak de stand.
- **Al vanaf de DLB-drempel**: voorwaarde **Zekeringbewaking is actief** +
  dezelfde actie. Dit is een expliciete keuze per apparaat.
- **Eigen drempel**: gebruik **Fasestroom is hoger dan** of
  **Zekeringruimte is kleiner dan**.

Een taak kiest één apparaat, dus per stekker of voor de warmtepomp is het een
aparte opt-in. De Takenlus draait elke 5 seconden; de harde 1s-beveiliging
blijft bij EV en batterij. Als de fasecurrent na EV- en batterijmaatregelen
hoog blijft, waarschuwt HEMS en worden overige lasten niet stil geschakeld.

## Prioriteit, stapelen en conflicten

- **Grenzen stapelen.** Twee taken die de EV-stroom begrenzen op 12 A en 8 A
  leveren samen 8 A. Twee verboden ("accu niet ontladen", "accu mag auto niet
  ondersteunen") versterken elkaar. Een guard werkt dus altijd, ongeacht de
  volgorde.
- **Tegenstrijdige standen gebruiken prioriteit.** "Accu op 0 W" en "accu naar
  1200 W" kunnen niet allebei. De hoogste prioriteit wint; de andere taak
  krijgt in de uitleg **overruled door …**. Dit geldt ook voor een maximale
  laadprijs en een SOC-vloer: de hoogste prioriteit bepaalt de waarde, niet
  automatisch de strengste waarde.
- **Onbekend doet niets.** Ontbreekt de prijs, SoC of meting, dan wordt de
  voorwaarde *onbekend* en vuurt de taak niet. Er is geen aanname en geen
  terugval op 0.

## Veiligheid

Taken zijn een beleidslaag, geen hardwarelaag.

- De veiligheidslus (1 s), DLB, zekeringgrenzen, SOC-grenzen, watchdog en
  dead-man blijven altijd leidend.
- Waarden worden geklemd op de configuratie en de apparaatlimieten.
- Een taak kan de feature flag of `safe_mode` niet uitzetten.
- Een taak kan geen registers schrijven; alleen de acties uit de catalogus
  zijn toegestaan.
- Na vijf mislukte **gebeurtenisacties** stopt de runtime die taak en verschijnt
  een waarschuwing. Aangehouden acties tellen op dit moment niet mee.
- In dry-run worden taken wel geëvalueerd en getoond, maar niet toegepast.

## Uitleg en testen

- **Test nu** in de editor toont per voorwaarde *waar*, *onwaar* of
  *onbekend* en welke acties nu zouden gelden. Er wordt niets toegepast.
- **Uitleg** bij een bestaande taak toont de laatste evaluatie en de laatste
  trace.
- De trace bevat per taak: de trigger, de voorwaarden, de toegepaste acties en
  eventuele overruling.

## Sjablonen

Er zijn vijf sjablonen:

1. Geen accu naar de auto bij dure stroom;
2. Auto pauzeren boven 30 ct;
3. Accu laden in goedkope nacht;
4. Avondreserve voor de accu;
5. Melding als de auto niet op tijd vol is.

Een sjabloon is een gewone taak: toevoegen, aanpassen, opslaan. Het is
content, geen aparte code.

## YAML importeren en exporteren

**Exporteren** op de Taken-pagina downloadt alle taken als YAML. Importeren kan
via de API (`POST /api/tasks/import`) met `dry_run` en de modi `add` of
`replace`. De importdialoog in de webinterface ontbreekt nog; gebruik de API of
de YAML-validatie in de ontwikkelomgeving.

```yaml
version: 1
tasks:
  - id: geen_accu_voor_ev
    name: Geen accu naar de auto bij dure stroom
    kind: policy
    enabled: true
    priority: 60
    nodes:
      - {id: c1, type: ev_connected, x: 340, y: 120}
      - {id: c2, type: price_is_above, args: {ct: 22}, for_s: 300, x: 640, y: 120}
      - {id: a1, type: ev_battery_support, args: {allowed: 'no'}, x: 940, y: 120}
    edges:
      - {source: c1, port: 'true', target: c2}
      - {source: c2, port: 'true', target: a1}
```

- Poorten zijn `'true'`, `'false'` of `'error'`. YAML leest een onbewaakte
  `true` als boolean; de import accepteert dat en zet het om naar de juiste
  poort. Quoten is duidelijker.
- `x` en `y` zijn optioneel. Ontbreken ze, dan krijgt de taak automatisch een
  eenvoudige layout.
- Onbekende velden, dubbele taak-id's en ongeldige kaartargumenten worden
  geweigerd; je krijgt de foutmelding vóór er iets wordt opgeslagen.
- Importeren kan ook als de functie nog uit staat; de taken staan dan klaar
  zodra je Taken aanzet.

## Configuratie

```json
{
  "features": { "tasks": true },
  "tasks": {
    "interval_s": 5.0,
    "max_tasks": 25,
    "items": [
      {
        "id": "geen_accu_voor_ev",
        "name": "Geen accu naar de auto",
        "kind": "policy",
        "enabled": true,
        "priority": 60,
        "nodes": [
          { "id": "c1", "type": "ev_connected", "args": {}, "x": 40, "y": 120 },
          { "id": "c2", "type": "price_is_above", "args": { "ct": 22 }, "for_s": 300, "x": 320, "y": 120 },
          { "id": "a1", "type": "ev_battery_support", "args": { "allowed": "no" }, "x": 600, "y": 120 }
        ],
        "edges": [
          { "source": "c1", "port": "true", "target": "c2" },
          { "source": "c2", "port": "true", "target": "a1" }
        ]
      }
    ]
  }
}
```

- `interval_s`: evaluatieronde in seconden (1–300, standaard 5).
- `max_tasks`: maximaal aantal taken (1–200, standaard 25).
- `items`: de taken. Een ongeldige taak blokkeert de runtime niet; hij wordt
  overgeslagen en in de UI gemeld.
- Een taak is een graaf: `nodes` met `x`/`y` en `edges` met een `port`
  (`next`, `true`, `false` of `error`). Oude configuraties met `triggers`,
  `conditions` en `actions` worden bij het laden automatisch omgezet naar een
  lineaire graaf.
- Een taak heeft `description`, `run_without_planner` en `cooldown_s` (0–3600).
  `run_without_planner` laat een gebeurtenis of aangehouden accu-/
  warmtepompactie doorwerken als de planner op `uit` staat.

## API

| Methode | Pad | Doel |
|---|---|---|
| GET | `/api/tasks` | lijst, status, sjablonen |
| GET | `/api/tasks/catalog` | kaarten en apparaten |
| GET | `/api/tasks/templates` | sjablonen |
| POST | `/api/tasks` | taak aanmaken |
| PUT | `/api/tasks/{id}` | taak wijzigen |
| DELETE | `/api/tasks/{id}` | taak verwijderen |
| GET | `/api/tasks/{id}` | taak met laatste trace |
| GET | `/api/tasks/{id}/trace` | laatste evaluatie |
| POST | `/api/tasks/validate` | taak valideren |
| POST | `/api/tasks/test` | taak nu uitleggen zonder op te slaan |
| POST | `/api/tasks/enabled` | feature aan/uit |
| GET/DELETE | `/api/tasks/notifications` | meldingen lezen/wissen |
| GET | `/api/tasks/export.yaml` | alle taken als YAML |
| POST | `/api/tasks/import` | YAML importeren (`add`/`replace`, `dry_run`) |

Schrijfacties vereisen beheerdersrechten, net als de rest van de
configuratie-API.

## Beperkingen (bewust)

- Geen loops, variabelen, delays of scripts. Een taak is een declaratieve
  regel, geen programma.
- Eén inkomende verbinding per kaart en één uitgaande verbinding per poort.
  Er zijn nog geen samenvoeg- of `ANY`/`ALL`-blokken; OF kan met de Ja/Nee-
  vertakkingen of met meerdere taken.
- Een lege poort betekent: stop hier. Een `Nee`- of `Onbekend`-tak zonder
  kaart doet dus niets.
- Stekkers ondersteunen alleen eenmalige acties. Een blijvende stekkerstand
  zou een eigenaar en een terugkeerwaarde nodig hebben; dat is nog niet
  gebouwd.
- Een gebeurtenis die plaatsvond terwijl de app uit stond, wordt na het
  opstarten niet ingehaald.
- Plannerkaarten worden op solve-moment toegepast, niet elke 5 seconden.
- De YAML-importdialoog en het meldingenpaneel in de webinterface ontbreken
  nog; de API en YAML-export werken wel.
- Staat de planner op **Uit**, dan doet een taak niets. Zet per taak
  "ook actief als de planner uit staat" aan om dat te doorbreken: de taak wordt
  dan wel geëvalueerd en haar aangehouden accu- en warmtepompacties worden via
  een planloos pad uitgevoerd, met dezelfde commandogate, control-plane en
  audit als normale sturing. Plannerkaarten hebben in dat geval geen effect,
  omdat er geen plan is.
- Er is één actief EV-laadpunt (zoals in de rest van de app).
- Meldingen blijven in de app; er is nog geen pushkanaal.

## Een nieuwe kaart toevoegen (ontwikkelaar)

1. Voeg een `CardSpec` toe in `hems/core/tasks/cards.py` met `kind`, `effect`,
   `args`, `task_kinds` en eventueel `requires_asset`.
2. Voeg de signaalfunctie toe in `hems/core/tasks/evaluate.py` (trigger of
   voorwaarde) of de compilatie in `hems/core/tasks/evaluator.py` (actie).
3. Voeg de plannermapping toe in `hems/runtime/engine.py` als het een
   `planner`-kaart is.
4. Voeg tests toe: catalogus, validatie, evaluatie, en minimaal één
   runtimepad.
5. Werk deze pagina bij.

Een kaart toevoegen mag **geen** nieuwe tak in de engine per klant worden. Als
een wens niet in de catalogus past, is de vraag: is dit een nieuwe kaart of
een nieuwe taalconstructie? In de regel: nieuwe kaart.

## Beta-add-on

De taken-beta heeft een eigen add-on, los van productie:

```bash
scripts/stage_tasks_beta_addon.sh
# of naar een eigen map:
scripts/stage_tasks_beta_addon.sh /addons/kd_energy_control_tasks_beta
```

De add-on heet **KD Energy Control Tasks (Beta)** met slug
`kd_energy_control_tasks_beta`, draait met `safe_mode: true`, heeft geen
directe poort en start handmatig. Zo kan hij naast productie draaien.

Voor Docker:

```bash
docker compose -f docker-compose.tasks-beta.yml up --build
```

Webinterface op <http://localhost:8097>. Data staat in
`.hems-tasks-beta/data`.
