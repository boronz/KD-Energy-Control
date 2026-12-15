# ADR-005 — Drie planner-modi in plaats van acht presets

- **Status:** Accepted (beta)
- **Datum:** 2026-12-13
- **Versie:** 1.153.0
- **Vervangt:** de presetroute in
  [ADR-007](ADR-007-adaptive-planner.md#presets-en-doelconflicten) voor zover
  die als geïmplementeerd gold.

## Context

De planner had acht strategieën. Vijf daarvan waren nooit afgemaakt en deden
minder dan de naam beloofde:

- `peak_guard` zette een piekboete, terwijl de zekeringgrens in de MILP-kern al
  hard is; een maandpiek of capaciteitstarief bestond niet;
- `comfort` maakte een temperatuurband hard op een warmtepomp die in de praktijk
  SG-Ready aan/uit is;
- `backup` was een SOC-vloer van 50 %, geen eilandbedrijf;
- `battery_health` was één vermenigvuldiger op de degradatiekosten;
- `max_power_arbitrage` was experimenteel en niet getest tegen DLB en de
  fiscale exportguard.

Daarnaast benaderden `max_self_consumption` ("Eigen zon") en
`self_sufficiency` ("Zelfvoorzienend") hetzelfde doel op twee manieren: de ene
met een exportboete, de andere met een kunstmatige importboete van 1 EUR/kWh en
de goede per-kwartier accuregeling.

Elke modus is een belofte aan de gebruiker. Acht half werkende modi maken het
gedrag onvoorspelbaar en de code onnodig groot.

## Beslissing

Er zijn drie planner-modi:

| Modus | Enum | Betekenis |
|---|---|---|
| **Kostenminimalisatie** | `cost_minimization` | Ongewijzigd: minimaliseer de netto energierekening. |
| **Zelfconsumptie** | `self_consumption` | De omvormer is leidend: de accu staat per kwartier op `self_consumption` (lokale CT-loop), en de HEMS ontlaadt niet via setpoints. De enige HEMS-actie is netladen op de goedkoopste toegestane momenten wanneer de voorspelde zon tekortschiet (dynamisch laaddoel). Exportboete van ten minste 2 ct/kWh en geen accu-export. (Vernieuwd in 1.163.0.) |
| **Uit** | `off` | Geen plan en geen automatische sturing. De accu wordt aan de omvormer overgedragen (local-CT, of 0 W als de adapter die modus niet kent), een slimme EV-sessie stopt, SG-Ready gaat naar normaal en curtailment wordt opgeheven. Veiligheidslus, DLB, dead-man, grootboek en handmatige bediening blijven werken. |

Verder:

- De modi zijn een gesloten set; een onbekende waarde in een request geeft 422.
- Een oude `config.json` blijft werken: bij het laden worden verwijderde waarden
  gemapt (de twee self-consumption-modi naar `self_consumption`, de rest naar
  `cost_minimization`) en één keer gelogd.
- Historische plannen blijven leesbaar; `PlanReason` houdt `peak` en `comfort`
  als waarden voor bestaande data.
- Taken doen niets zolang de planner uit staat, tenzij de gebruiker per taak
  `run_without_planner` aanzet.
- De vergelijking toont beide modi plus een solver-vrije nulmeting "geen slimme
  sturing" die de local-CT-regeling simuleert.

## Gevolgen

### Positief

- het gedrag per modus is uit te leggen en te testen;
- minder dode code en minder gewichten in de MILP;
- één coherente zelfconsumptie-modus om later te optimaliseren;
- "Uit" heeft expliciete, veilige semantiek in plaats van een lege strategie.

### Negatief

- gebruikers van piekbewaking, comfort, back-up of accu sparen verliezen die
  modus totdat hij opnieuw is gebouwd;
- de vergelijking heeft nog maar twee echte varianten plus een nulmeting;
- `off` vereist expliciete overgangslogica in de runtime (plan wissen,
  eindopdrachten, dead-man blijven aanraken).

## Wat later terugkomt

Een verwijderde preset komt pas terug als:

1. het bijbehorende meetsignaal bestaat (maandpiek, capaciteitstarief,
   koolstofintensiteit);
2. de randvoorwaarden echt afdwingbaar zijn (comfort op een modulerende
   warmtepomp, eilandbedrijf voor back-up);
3. er tests zijn voor foutpaden, DST en interactie met DLB en de fiscale guard;
4. de modus zich in de vergelijking met de nulmeting bewijst.

Voor piek/capaciteit geldt bovendien het ontwerp in
[ADR-007](ADR-007-adaptive-planner.md#piek-en-capaciteitstarief).

## Niet gekozen

- **Acht modi laten staan en ze langzaam verbeteren:** de gebruiker ziet het
  verschil niet en elke modus blijft een bron van onvoorspelbaar gedrag.
- **Alleen "Uit" toevoegen zonder op te ruimen:** laat dezelfde belofte-problemen
  staan.
- **Modi verbergen in de UI maar in de API houden:** de configuratie en
  documentatie blijven dan acht modi beloven.
