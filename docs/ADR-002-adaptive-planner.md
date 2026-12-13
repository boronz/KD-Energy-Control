# ADR-002 — Adaptieve planner per woning

> **Bijgewerkt in 1.152.0:** de presetarchitectuur in dit ADR is het
> streefbeeld. Alleen kostenminimalisatie en zelfconsumptie zijn geïmplementeerd;
> de overige presets zijn uitgesteld. Zie
> [ADR-005](adr/ADR-005-drie-plannermodi.md).

- **Status:** geaccepteerd als ontwerprichting; fase 1 afgerond in 1.101.0
- **Datum:** 2026-12-07
- **Relatie:** bouwt voort op [ADR-001](ADR-001-docker-first.md) en de
  architectuur in [ARCHITECTURE.md](ARCHITECTURE.md)
- **Scope:** planner, voorspelling, contractmodel, per-woning kalibratie en
  evaluatie; niet de veiligheidslus, adapters of pluginarchitectuur

## Context

De huidige planner is één lineair MILP met HiGHS, een heuristische fallback en
een klein aantal strategieën. De solver is technisch gezond, maar het systeem
eromheen is niet adaptief:

- de planner kreeg 0 W PV en een vast baseloadprofiel, ook als actuele metingen
  beschikbaar waren;
- bij tijdgebrek viel de planner terug op een myopische heuristiek;
- het model kent geen per-woning geleerde parameters;
- er is geen feedbackloop van plan naar werkelijkheid;
- de uitleg per kwartier is een label, geen verklaring.

Fase 1 heeft de eerste twee punten deels opgelost: het eerste kwartier gebruikt
de actuele meting, volgende kwartieren een gemeten baseloadprofiel, en een
time-out met haalbare incumbent gebruikt die oplossing in plaats van de
heuristiek. De rest van dit ADR beschrijft de verdere uitbouw.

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
7. **Eén engine, meerdere presets.** Kosten, eigen zon, zelfvoorzienendheid,
   piek, comfort, back-up en batterijgezondheid zijn combinaties van
   doelstellingen en randvoorwaarden, geen aparte code paden.
8. **De dev-API is tijdelijk.** Een read-only API met OpenAPI-specificatie maakt
   data-inspectie tijdens de bouw mogelijk en verdwijnt bij een release of
   zodra de ontwikkelfase klaar is.

## Architectuur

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

### Per-woning model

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

Alle geleerde parameters zijn begrensd, versioneerd en terugrolbaar. Een geleerd
model mag nooit de veiligheidsgrenzen, de zekering of de SoC-grenzen overnemen.

### Leerloop

1. **Meten** — 15-minutenintervallen, werkelijke PV, verbruik, SoC, plan.
2. **Leren** — baseload, PV-bias, thermiek, batterij en EV-patronen.
3. **Voorspellen** — PV, verbruik en temperatuur met confidence.
4. **Plannen** — MILP met de geleerde parameters en de actuele toestand.
5. **Uitvoeren** — via de veiligheidslaag en de commandogate.
6. **Evalueren** — plan versus werkelijkheid, kosten, comfort, cycli.
7. **Bijstellen** — alleen bij aantoonbare verbetering; anders terugrollen.

Leren gebeurt batchgewijs (dagelijks/wekelijks), niet elke kwartiercyclus.
Daarmee blijft de planner deterministisch, uitlegbaar en testbaar.

### Cold start en degradatie

- Zonder historie: veilige defaults en het bestaande vaste profiel.
- Met één dag data: baseload-persistence.
- Met enkele weken: baseloadprofiel en PV-bias.
- Met enkele maanden: seizoens- en temperatuureffecten.
- Bij ontbrekende metingen, stale data of een slechte fit: terugvallen op de
  vorige gevalideerde modelversie en een waarschuwing tonen.

## Voorspelling

De voorspelling is een optionele laag met deze regels:

- **Geen harde afhankelijkheid.** De planner moet zonder forecast werken.
- **Provider-agnostisch.** Eén interface; providers zijn vervangbaar en alleen
  actief na configuratie.
- **Nooit blokkerend.** Cache, time-out, last-known-good; een providerfout mag
  de runtime niet raken.
- **Kwaliteitsmeting.** Vergelijk forecast met werkelijk; bij slechte kwaliteit
  of stale data automatisch terugvallen.
- **Feature flag en shadow mode.** Eerst meerekenen zonder sturen.
- **Eenvoudig beginnen.** Baseload-persistence en PV clear-sky/bias-correctie
  vóór een externe provider of zware ML.
- **Testen.** Providerfouten, stale data, DST, ontbrekende data en de fallback
  zonder forecast.
- **Privacy.** Lokaal-first; alleen minimale locatie naar een provider; geen
  coördinaten in logs.

De oude forecastimplementatie wordt niet hergebruikt. De nieuwe laag krijgt een
eigen, kleine interface en wordt niet in de veiligheidslus of de UI-huishouding
verweven.

## Presets en doelconflicten

> **Status in 1.152.0:** geïmplementeerd zijn *Kostenminimalisatie* en
> *Zelfconsumptie* (samenvoeging van "Eigen zon" en "Zelfvoorzienend"), plus de
> stand *Uit*. De andere presets hieronder zijn ontwerp, geen code. Zie
> [ADR-005](adr/ADR-005-drie-plannermodi.md) voor de voorwaarden waaronder ze
> terugkomen.

De planner heeft één doelfunctie met:

- **objectief**: kosten, eigen zon, zelfvoorzienendheid, CO2, handel;
- **randvoorwaarden/guardrails**: piek, comfort, reserve, batterijgezondheid,
  zekering, export, belasting;
- **presets**: een gevalideerde combinatie met een Nederlandse naam.

Kernpresets:

| Preset | Primair doel | Belangrijkste guardrail |
|---|---|---|
| Kosten | Netto energierekening | Comfort, zekering, reserve |
| Eigen zon | PV lokaal gebruiken | Geen verlieslatende export |
| Zelfvoorzienend | Netimport minimaliseren | Comfort, batterijgrenzen |
| Piek | Piek/maandpiek bewaken | Zekering, comfort |
| Comfort | EV en warmtepomp prioriteit | Economie ondergeschikt |
| Back-up | Noodstroomreserve | Ontladen beperken |
| Accu sparen | Degradatie minimaliseren | Gebruik beperken |
| CO2 | Koolstofintensiteit | Comfort, zekering |
| Handel | Arbitrage | Alleen met belastingcorrectie en opt-in |

Niet elke combinatie is toegestaan. Presets worden gevalideerd; geavanceerde
gewichten blijven achter een geavanceerde instelling.

### Piek en capaciteitstarief

De huidige piekvariabele geldt per horizon. Voor een capaciteitstarief is een
maandpiek nodig:

- `peak_month_kw` als toestand buiten de horizon;
- `peak_target_kw` per contract;
- een penalty of harde constraint boven het target;
- per fase, niet alleen totaal;
- batterij, EV en warmtepomp als flexibiliteit;
- exportpieken alleen meenemen als het contract dat doet.

## Planning en solver

- **Invoer:** actuele PV en baseload voor het eerste kwartier; forecast of
  persistence voor de rest; bronlabel per slot.
- **Model:** terminal value, per-fase constraints, apart laad-/ontlaadrendement,
  degradatie, exportlimieten en contractregels.
- **Solver:** houd de MILP, maar budgetteer beter: 15–20 s, 1% gap, haalbare
  incumbent accepteren bij time-out, warm start en een benchmark-suite.
- **Fallback:** alleen als er geen haalbare oplossing is; niet bij elke
  time-out.
- **Stabiliteit:** deadband, ramp limits en minimale wijzigingstijd tegen
  flapperen.
- **Diagnostics:** solverstatus, gap, solve-tijd, bindende constraints,
  schaduwprijzen en invoerbronnen.

## Evaluatie

KPI's per woning:

- kosten versus perfect-foresight oracle;
- zelfconsumptie en zelfvoorzienendheid;
- import, export en batterijcycli;
- comfortafwijkingen (EV/WP);
- solve-tijd, fallback-percentage en forecastfout;
- modelconfidence en validatiestatus.

De nieuwe planner draait eerst in **shadow mode**: hij rekent mee, maar stuurt
niet. Pas na aantoonbare verbetering en veilige fallbacks gaat hij sturen.

## Gevolgen

**Positief**

- De planner wordt per woning nauwkeuriger zonder per-woning code.
- De app blijft werken zonder forecast en zonder volledige data.
- Presets maken het gedrag begrijpelijker dan losse modi.
- De dev-API maakt data-inspectie tijdens de bouw mogelijk zonder productie-
  afhankelijkheid.

**Negatief / risico's**

- Meer data-afhankelijkheid en meer onderhoud aan modellen.
- Kans op overfitting of drift; daarom bounded parameters, validatie en
  rollback.
- Forecastkwaliteit blijft beperkt; de planner moet conservatief omgaan met
  onzekerheid.
- De dev-API is een tijdelijk aanvalsoppervlak; daarom alleen met token,
  read-only en standaard uit.

## Implementatiefasen

1. **Fundament:** dev-API, diagnostics, invoer van actuele PV/baseload,
   solverbudget en tests. **Afgerond in 1.101.0.**
2. **Model:** terminal value, per-fase, rendement, contract- en exportmodel.
   **Gestart in 1.102.0:** terminalewaarde en aparte laad-/ontlaadrendementen.
   **Deels afgerond in 1.103.0:** dynamische exportondergrens en
   belastingcorrectie-guard. **Afgerond in 1.104.0:** per-fase
   zekeringbewaking voor bekende enkelfase-apparaten.
3. **Leren:** baseload, PV-bias, thermiek, batterij en EV; modelregistry en
   evaluatie. **Gestart in 1.105.0:** per-woning baseloadmodel met 192 bins,
   coverage/confidence/MAE, persistente versie en rollback.
4. **Forecast:** optionele laag met fallback, kwaliteitsmeting en shadow mode.
5. **Presets:** kosten, eigen zon, zelfvoorzienend, piek, comfort, back-up.
6. **Later:** CO2, accu sparen, handel, robuuste MPC en V2G.

## Open punten

- Welke forecastprovider (indien extern) en welke databron per woning?
- Hoeveel historie is nodig voordat een geleerd model de defaults mag vervangen?
- Welke piekdefinitie hanteert het contract (maand/kwartaal/per fase)?
- Wordt de dev-API verwijderd of achter een blijvende ontwikkelaarsflag gezet?
- Hoe worden modellen geëxporteerd/geïmporteerd bij back-up en migratie?

## Definition of done voor de eerste fase

- [x] Dev-API is standaard uit, token-beveiligd, read-only en gedocumenteerd.
- [x] Planner gebruikt actuele PV en baseload voor het eerste kwartier.
- [x] Solver-time-out levert een haalbare incumbent of een expliciete waarschuwing.
- [x] Tests dekken fallback, redactie, OpenAPI en de bestaande 2026/2027-grens.
- [x] README, docs, CHANGELOG en planstatus zijn bijgewerkt.
