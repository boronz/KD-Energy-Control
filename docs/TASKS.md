# Taken — zelf regels maken

> **Status:** beta op branch `beta/tasks`, achter `features.tasks`.
> De functie is standaard uit. Zet haar aan via **Taken → Taken aanzetten**
> of met `POST /api/tasks/enabled`.

Met **Taken** stel je zelf regels samen zonder code. Een taak bestaat uit
kaarten in drie kolommen:

```text
Als   →  En   →  Dan
```

Er zijn twee soorten taken:

| Soort | Wat het doet | Voorbeeld |
|---|---|---|
| **Beleid** | Geldt zolang alle `En`-voorwaarden kloppen. Vervalt een voorwaarde, dan vervalt de actie automatisch. | "Zolang de auto snel laadt en de stroom duur is, mag de accu de auto niet ondersteunen." |
| **Gebeurtenis** | Heeft precies één `Als`-kaart. De acties vuren één keer, daarna wacht de taak op de volgende gebeurtenis. | "Stuur elke ochtend om 06:30 een melding als de auto nog niet vol is." |

Een beleid heeft geen `Als`-kaart nodig: de engine evalueert het elke ronde
(standaard elke 5 seconden). Daardoor is er geen omgekeerde regel nodig om
iets weer uit te zetten, en na een herstart blijft er geen oude toestand
hangen.

## Een taak maken

1. Open de tab **Taken**.
2. Kies **Nieuwe taak** of een sjabloon.
3. Geef de taak een naam en kies **Beleid** of **Gebeurtenis**.
4. Voeg kaarten toe met **+ kaart toevoegen**.
5. Gebruik **Test nu** om te zien wat de taak op dit moment zou doen.
6. Kies **Opslaan**.

Alleen beheerders kunnen taken wijzigen. Lezen mag iedereen.

## Voorbeeld 1 — geen accu naar de auto bij dure stroom

Dit is de oorspronkelijke wens uit de praktijk.

**Beleid: "Geen accu naar de auto bij dure stroom"**

```text
En   Auto is aangesloten
En   Laadmodus is "Snel"
En   Prijs is hoger dan 22 ct/kWh   (minstens 5 minuten)
Dan  Accu mag de auto niet ondersteunen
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
En   Tijdvenster 23:00–06:00
En   Prijs is lager dan 15 ct/kWh
En   Accu-SoC is lager dan 90%
Dan  Accu van het net laden: ja
Dan  Maximale laadprijs voor de accu: 15 ct/kWh
```

Netladen moet in de installatie zijn aangezet én fiscaal bevestigd. Een taak
mag dat niet verruimen: staat netladen uit, dan doet de kaart niets en blijft
de veilige configuratie leidend.

## Voorbeeld 3 — melding als de auto niet op tijd vol is

**Gebeurtenis: "Melding als de auto niet op tijd vol is"**

```text
Als  Elke dag om 06:30
En   Auto is aangesloten
En   Auto-SoC is lager dan 80%
En   Planning zegt "auto niet laden"
Dan  Stuur melding "De auto is nog niet op 80% en de planning laadt nu niet."
```

Meldingen verschijnen in het paneel **Meldingen** op de Taken-pagina en in het
auditlog. Er wordt (nog) geen pushbericht verstuurd.

## Kaarten

De catalogus is bewust klein en gesloten. Een kaart verschijnt alleen als de
installatie het bijbehorende onderdeel heeft.

### Als (gebeurtenissen)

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

### En (voorwaarden)

| Kaart | Extra |
|---|---|
| Prijs is hoger / lager dan | drempel, prijssoort, minimale duur |
| Prijsniveau is | niveau, minimale duur |
| Tijdvenster | van, tot, weekdagen (mag over middernacht) |
| Auto is aangesloten / aan het laden | — |
| Laadmodus is | uit, slim, snel, PV, PV + minimum |
| Auto-SoC is hoger / lager dan | percentage, minimale duur |
| Accu-SoC is hoger / lager dan | percentage, minimale duur |
| Accu zit op de reserve | — |
| Fasestroom is hoger dan | ampère, minimale duur |
| Zekeringruimte is kleiner dan | ampère, minimale duur |
| Zonproductie is hoger dan | watt, minimale duur |
| Planning zegt | auto laden, auto niet laden, accu laden, accu ontladen, afregelen |
| Apparaat is online | apparaat |
| Apparaatvermogen is hoger dan | apparaat, watt, minimale duur |

Elke voorwaarde kan met **niet** worden omgekeerd. **Minstens X minuten**
betekent dat de voorwaarde aaneengesloten waar moet zijn; valt zij terug, dan
begint de teller opnieuw.

### Dan (acties)

| Kaart | Effect | Extra |
|---|---|---|
| Beperk EV-laadstroom tot | aangehouden | ampère |
| Pauzeer het laden | aangehouden | — |
| Houd de accu op 0 W | aangehouden | — |
| Stuur de accu naar vermogen | aangehouden | watt (positief laden, negatief ontladen) |
| Accu mag niet ontladen | aangehouden | — |
| Warmtepomp aan / uit | aangehouden | — |
| Accu mag de auto ondersteunen | planner | ja/nee |
| Accu van het net laden | planner | ja/nee (alleen beperken) |
| Maximale laadprijs voor de accu | planner | ct/kWh |
| Houd accu boven waarde tot | planner | percentage, tijd |
| Stuur melding | eenmalig | tekst, soort |
| Zet stekker aan / uit | eenmalig | stekker |
| Stuur apparaat naar vermogen | eenmalig | stekker, watt |

## Prioriteit, stapelen en conflicten

- **Grenzen stapelen.** Twee taken die de EV-stroom begrenzen op 12 A en 8 A
  leveren samen 8 A. Twee verboden ("accu niet ontladen", "accu mag auto niet
  ondersteunen") versterken elkaar. Een guard werkt dus altijd, ongeacht de
  volgorde.
- **Tegenstrijdige standen gebruiken prioriteit.** "Accu op 0 W" en "accu naar
  1200 W" kunnen niet allebei. De hoogste prioriteit wint; de andere taak
  krijgt in de uitleg **overruled door …**.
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
- Na vijf mislukte opdrachten stopt de runtime die taak en verschijnt een
  waarschuwing.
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
        "triggers": [],
        "conditions": [
          { "id": "c1", "type": "ev_connected", "args": {} },
          { "id": "c2", "type": "price_is_above", "args": { "ct": 22, "price_kind": "import" }, "for_s": 300 }
        ],
        "actions": [
          { "id": "a1", "type": "ev_battery_support", "args": { "allowed": "no" } }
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

## API

| Methode | Pad | Doel |
|---|---|---|
| GET | `/api/tasks` | lijst, status, sjablonen |
| GET | `/api/tasks/catalog` | kaarten en apparaten |
| GET | `/api/tasks/templates` | sjablonen |
| POST | `/api/tasks` | taak aanmaken |
| PUT | `/api/tasks/{id}` | taak wijzigen |
| DELETE | `/api/tasks/{id}` | taak verwijderen |
| POST | `/api/tasks/validate` | taak valideren |
| POST | `/api/tasks/test` | taak nu uitleggen zonder op te slaan |
| GET | `/api/tasks/{id}/trace` | laatste evaluatie |
| POST | `/api/tasks/enabled` | feature aan/uit |
| GET/DELETE | `/api/tasks/notifications` | meldingen lezen/wissen |

Schrijfacties vereisen beheerdersrechten, net als de rest van de
configuratie-API.

## Beperkingen (bewust)

- Geen loops, variabelen, delays of scripts. Een taak is een declaratieve
  regel, geen programma.
- Voorwaarden zijn EN-combinaties. OF kan met meerdere taken (elke tak een
  eigen taak) of met `niet`.
- Stekkers ondersteunen alleen eenmalige acties. Een blijvende stekkerstand
  zou een eigenaar en een terugkeerwaarde nodig hebben; dat is nog niet
  gebouwd.
- Een gebeurtenis die plaatsvond terwijl de app uit stond, wordt na het
  opstarten niet ingehaald.
- Plannerkaarten worden op solve-moment toegepast, niet elke 5 seconden.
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

Deze branch heeft een eigen add-on, los van productie:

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
