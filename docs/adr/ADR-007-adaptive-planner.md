# ADR-007 — Adaptieve planner per woning

- **Status:** Accepted als ontwerprichting; gedeeltelijk geïmplementeerd
- **Datum:** 2026-12-07
- **Versie:** 1.153.0
- **Relatie:** bouwt voort op [ADR-006](ADR-006-docker-first.md) en de
  architectuur in [ARCHITECTURE.md](../ARCHITECTURE.md)
- **Scope:** planner, voorspelling, contractmodel, per-woning kalibratie en
  evaluatie; niet de veiligheidslus, adapters of pluginarchitectuur
- **Vervangen door:** [ADR-005](ADR-005-drie-plannermodi.md) voor de
  presetarchitectuur

## Context

De planner is één lineair MILP met HiGHS, een heuristische fallback en drie
planner-modi. De solver is technisch gezond, maar het systeem eromheen is niet
volledig adaptief:

- het eerste kwartier gebruikt de actuele meting, latere kwartieren een
  gemeten baseloadprofiel;
- er is een per-woning baseload- en PV-model, maar geen volledig digitaal
  tweelingmodel;
- de evaluatie en modelgezondheid zijn aanwezig, maar de feedbackloop is nog
  beperkt;
- de uitleg per kwartier is een label plus reden, geen volledige verklaring.

De ambitie is dat de app **over tijd elk huis beter leert plannen**. Dat is geen
argument voor één statisch model dat alle huizen hetzelfde behandelt. Het is een
argument voor een universele planner met een per-woning model en een
feedbackloop.

## Besluit

1. **Eén universele planner** blijft de kern: dezelfde MILP, dezelfde
   veiligheidsgrenzen, dezelfde contractstructuur.
2. **Per woning** komen alleen configuratie en een geleerd model: assets,
   fasen, capaciteiten, contract, voorkeuren en gekalibreerde parameters.
3. **Eén digitaal tweelingmodel per woning** levert de invoer voor de planner:
   baseload, PV, thermiek, batterij, EV en net.
4. **De planner blijft model-based.** Geen reinforcement learning als
   besturingslaag; adaptive MPC is veiliger, uitlegbaar en testbaar.
5. **Voorspelling is een optionele laag.** De planner werkt altijd zonder
   forecast en valt terug op actuele metingen, persistence of het vaste profiel.
6. **Forecasts staan nooit in de veiligheidslus.** De 1s-veiligheidslus en de
   commandogate blijven onafhankelijk en leidend.
7. **Drie planner-modi** in plaats van acht presets: kostenminimalisatie,
   zelfconsumptie en uit. Zie [ADR-005](ADR-005-drie-plannermodi.md).
8. **De dev-API is tijdelijk.** Een read-only API met OpenAPI-specificatie maakt
   data-inspectie tijdens de bouw mogelijk en verdwijnt bij een release of
   zodra de ontwikkelfase klaar is.

## Architectuur als streefbeeld

```text
Adapters (P1, PV, batterij, EV, WP)
        ↓
StateEstimator          actuele toestand, per fase, datakwaliteit
        ↓
HomeModel               fysica + per-woning geleerde parameters
        ↓
ForecastService         PV, verbruik, temperatuur; confidence + fallback
        ↓
ContractModel           prijzen, export, belasting, bonussen, ingangsdatums
        ↓
InputBuilder            één OptimizationInput met bronlabels
        ↓
Planner (MILP)          doelfunctie + constraints + terminal value
        ↓
PlanValidator           harde grenzen, veiligheid, haalbaarheid
        ↓
Plan + Diagnostics      solverstatus, binding constraints, uitleg
        ↓
Safety/Controller       1s-lus blijft de baas; readback, rate limits
        ↓
Ledger + Evaluator      plan vs. werkelijk, KPI's, modelupdate
```

**Wat hiervan bestaat:** de adapters, `HomeModel` voor baseload/PV,
`ForecastService`, de MILP, `validate_plan()`, de veiligheidslaag, het
grootboek, de evaluatie en `/api/model-health`. **Wat nog niet als aparte laag
bestaat:** `StateEstimator`, `ContractModel` en `InputBuilder`; hun
verantwoordelijkheden zitten nu verspreid in `runtime/engine.py` en
`config.py`.

## Per-woning model

Het model bestaat uit twee delen:

**HomeProfile (statisch/configuratie)**

- assets, merk/model, fasen, capaciteiten, limieten, capabilities;
- contract: tarief, leverancier, exportregels, belasting, bonussen;
- voorkeuren: preset, comfortband, reserve, batterijgezondheid;
- net: zekering, fase-aansluiting, per-fase lasten.

**LearnedHomeModel (over tijd)**

- baseload: 15-minutenprofiel per weekdag/weekend, seizoen en temperatuur;
- PV: geïnstalleerd vermogen, oriëntatie/helling, schaduw, bias-correctie;
- thermiek: RC-model, warmteverlies, COP;
- batterij: laad-/ontlaadrendement, capaciteitsverlies, temperatuurderating;
- EV: aankomst/vertrekpatronen, verbruik, laadvermogen;
- net: per-fase verhoudingen en teruglevering;
- kwaliteit: confidence per parameter en per voorspelling.

**Nu geïmplementeerd:** baseload met 192 bins, PV-profiel, EV-samenvatting,
coverage/confidence/MAE, persistente versie en rollback. **Nog niet
geïmplementeerd:** thermiek-, batterij- en netleren, en het gebruik van de
EV-statistieken in de planner.

Alle geleerde parameters zijn begrensd, versioneerd en terugrolbaar. Een geleerd
model mag nooit de veiligheidsgrenzen, de zekering of de SoC-grenzen overnemen.

## Forecast

De forecast is een optionele laag met deze regels:

- **Geen harde afhankelijkheid.** De planner moet zonder forecast werken.
- **Provider-agnostisch.** Eén interface; providers zijn vervangbaar en alleen
  actief na configuratie.
- **Nooit blokkerend.** Cache, time-out, last-known-good; een providerfout mag
  de runtime niet raken.
- **Kwaliteitsmeting.** Vergelijk forecast met werkelijk; bij slechte kwaliteit
  of stale data automatisch terugvallen.
- **Eenvoudig beginnen.** Baseload-persistence en PV clear-sky/bias-correctie
  vóór een externe provider of zware ML.
- **Testen.** Providerfouten, stale data, DST, ontbrekende data en de fallback
  zonder forecast.
- **Privacy.** Lokaal-first; alleen minimale locatie naar een provider; geen
  coördinaten in logs.

**Nu geïmplementeerd:** Open-Meteo voor PV en temperatuur, locatie via HA,
cache/fallback, forecaststatus en PV-MAE/bias in het geheugen. **Nog niet
geïmplementeerd:** persistente kwaliteitshistorie, kwaliteit in de UI,
validatie op lange historie en een aparte shadow-stand voor de forecast.

## Presets en doelconflicten

De oorspronkelijke presetarchitectuur is vervangen door drie modi. Zie
[ADR-005](ADR-005-drie-plannermodi.md). De vroegere presets (piek, comfort,
back-up, accu sparen, CO2, handel) zijn ontwerp, geen code. Ze komen alleen
terug onder de voorwaarden in ADR-005.

## Planning en solver

- **Invoer:** actuele PV en baseload voor het eerste kwartier; forecast of
  persistence voor de rest; bronlabel per slot.
- **Model:** terminal value, per-fase constraints, apart laad-/ontlaadrendement,
  degradatie, exportlimieten en contractregels.
- **Solver:** MILP met tijdslimiet en MIP-gap; een haalbare incumbent wordt
  geaccepteerd bij een time-out.
- **Fallback:** alleen als er geen haalbare oplossing is; niet bij elke
  time-out.
- **Stabiliteit:** deadband, ramp limits en minimale wijzigingstijd tegen
  flapperen.
- **Diagnostics:** solverstatus, gap, solve-tijd, bindende constraints,
  schaduwprijzen en invoerbronnen.

**Nu geïmplementeerd:** terminalewaarde, per-fase bewaking, rendementen,
exportondergrens, belastingcorrectie-guard en de time-outincumbent.
**Nog niet volledig:** warm start, een benchmark-suite met vaste oracle,
schaduwprijzen in de UI en volledige diagnose van bindende constraints.

## Evaluatie

KPI's per woning:

- kosten versus perfect-foresight oracle;
- zelfconsumptie en zelfvoorzienendheid;
- import, export en batterijcycli;
- comfortafwijkingen (EV/WP);
- solve-tijd, fallback-percentage en forecastfout;
- modelconfidence en validatiestatus.

**Nu geïmplementeerd:** `/api/plan/evaluation`, `/api/plan/execution`,
`/api/model-health`, `/api/model/rollback` en de vergelijking met de nulmeting.
**Nog niet geïmplementeerd:** een volledige perfect-foresight-oracle en een
automatische modelupdate op basis van de evaluatie.

## Implementatiefasen

1. **Fundament:** dev-API, diagnostics, invoer van actuele PV/baseload,
   solverbudget en tests. **Afgerond in 1.101.0.**
2. **Model:** terminal value, per-fase, rendement, contract- en exportmodel.
   **Afgerond:** terminalewaarde, aparte rendementen, dynamische
   exportondergrens, belastingcorrectie-guard en per-fase bewaking.
3. **Leren:** baseload, PV-bias, thermiek, batterij en EV; modelregistry en
   evaluatie. **Deels afgerond:** baseload/PV/EV-samenvatting, evaluatie en
   rollback. Thermiek, batterij en netleren staan open.
4. **Forecast:** optionele laag met fallback, kwaliteitsmeting en shadow mode.
   **Deels afgerond:** Open-Meteo, cache/fallback en kwaliteitsmeting in het
   geheugen. Persistentie, UI en shadow mode staan open.
5. **Presets:** kosten, eigen zon, zelfvoorzienend, piek, comfort, back-up.
   **Vervangen door ADR-005:** drie modi.
6. **Later:** CO2, accu sparen, handel, robuuste MPC en V2G.

## Open punten

- Welke forecastprovider (indien extern) en welke databron per woning?
- Hoeveel historie is nodig voordat een geleerd model de defaults mag vervangen?
- Welke piekdefinitie hanteert het contract (maand/kwartaal/per fase)?
- Wordt de dev-API verwijderd of achter een blijvende ontwikkelaarsflag gezet?
- Hoe worden modellen geëxporteerd/geïmporteerd bij back-up en migratie?
- Hoe wordt de kwaliteitsmeting van de forecast persistent en zichtbaar?

## Definition of done voor de eerste fase

- [x] Dev-API is standaard uit, token-beveiligd, read-only en gedocumenteerd.
- [x] Planner gebruikt actuele PV en baseload voor het eerste kwartier.
- [x] Solver-time-out levert een haalbare incumbent of een expliciete waarschuwing.
- [x] Tests dekken fallback, redactie, OpenAPI en de bestaande 2026/2027-grens.
- [x] README, docs, CHANGELOG en planstatus zijn bijgewerkt.
