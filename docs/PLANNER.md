# Planner

De planner is de laag die bepaalt wat de batterij, EV, warmtepomp en PV de
komende 24 uur mogen doen. Hij is opgebouwd uit één MILP-kern met drie
planner-modi en een deterministische fallback. Dit document beschrijft het
gedrag; [ARCHITECTURE.md](ARCHITECTURE.md) beschrijft de plaats in het systeem
en [STATUS.md](STATUS.md) de beperkingen.

## Uitgangspunten

- De planner rekent in UTC op een kwartierrooster (92, 96 of 100 kwartieren per
  lokale dag).
- Het eerste kwartier gebruikt de actuele PV- en baseloadmeting.
- Latere kwartieren gebruiken een gemeten baseloadprofiel uit de laatste 14
  dagen, met het vaste profiel als fallback.
- PV voor latere kwartieren komt uit de optionele forecast, anders uit het
  geleerde PV-profiel of 0 W.
- De planner schrijft alleen het eerste kwartier naar de hardware; de rest is
  plan.
- De veiligheidslus is altijd leidend en wacht nooit op de solver.

## Modi

| Modus | Enum | Gedrag |
|---|---|---|
| Kostenminimalisatie | `cost_minimization` | Minimaliseert de netto energierekening. |
| Zelfconsumptie | `self_consumption` | Stimuleert eigen verbruik, ontmoedigt export met ten minste 2 ct/kWh en laat de accu nooit exporteren. De local-CT-loop is de standaard als `battery.local_self_consumption` aan staat. |
| Uit | `off` | Geen plan en geen automatische sturing. De veiligheidslus, DLB, dead-man en het grootboek blijven werken. |

De drie modi zijn een gesloten set. Een onbekende waarde geeft een
validatiefout. Oude configuraties met `max_self_consumption` of
`self_sufficiency` worden bij het laden naar `self_consumption` gemapt; de vijf
overige vervallen modi naar `cost_minimization`. Zie
[ADR-005](adr/ADR-005-drie-plannermodi.md).

## MILP

De doelfunctie minimaliseert:

```text
Σ_t Δt · ( import_t · c_in,t
           − export_t · c_out,t
           + degradatie · ontladen_t
           + piekboete · piek
           + boetes voor zachte comfort-/EV-tekorten )
− terminalewaarde · (SoC_eind − reserve)
```

Belangrijkste randvoorwaarden:

- vermogensbalans over import, export, PV, curtailment, batterij, EV,
  warmtepomp en baseload;
- geen gelijktijdige import en export;
- batterij-SoC tussen minimum en maximum, eind-SoC boven de reserve;
- optioneel apart laad- en ontlaadrendement; anders `sqrt(efficiency)`;
- terminalewaarde op energie boven de reserve;
- EV laadt met 0 A of tussen minimum- en maximumstroom;
- warmtepomp met minimum/maximumvermogen en minimale aan/uit-tijden;
- netimport onder `grid.plan_limit_a` per fase (standaard `fuse_a − 1 A`);
- per-fase bewaking voor bekende enkelfase-apparaten;
- curtailment alleen tot de PV-productie.

De solver is HiGHS via CVXPY. De doelfunctie en hulpvariabelen zijn lineair
omdat HiGHS geen gemengd-integer kwadratische doelfunctie ondersteunt.

Binnen een vlak prijsplateau zijn veel oplossingen even duur. Een minuscule
deterministische tie-break (1e-5 EUR/kWh per kwartier, ver onder elk
betekenisvol prijsverschil) laat de accu zo vroeg mogelijk laden en zo laat
mogelijk ontladen. Zo verspringt het plan niet meer per solve en blijft de
"waarom"-uitleg stabiel.

`optimizer.prefer_full_power` en `optimizer.full_power_penalty_eur_kwh` gelden
alleen voor de EV: die kent een echte minimumstroom en laadt het efficiëntst
in volle blokken. De accu laadt altijd op het economisch optimale vermogen;
een boete op accu-deellast blokkeerde in de winter elk PV-laden onder het
maximale laadvermogen en kostte daarmee geld.

## Solvergedrag en fallback

1. De planner probeert het MILP met een tijdslimiet en MIP-gap.
2. Bij een time-out met een haalbare oplossing gebruikt hij die incumbent en
   voegt een waarschuwing toe.
3. Bij infeasibility, een solverfout of een time-out zonder haalbare oplossing
   schakelt hij naar de deterministische heuristiek.
4. De heuristiek levert altijd een veilig plan en markeert
   `solver = "heuristic-fallback"`.
5. Als ook de heuristiek faalt, volgt een noodplan zonder flexibiliteit.

De heuristiek is bewust eenvoudiger dan het MILP. Zij heeft geen per-fase
zekeringbewaking, geen maximale laadprijs, geen dynamisch doel, geen
terminalewaarde en geen EV-full-power-laadblokken. Zie
[STATUS.md](STATUS.md#heuristische-fallback).

## Accu-uitvoermodus

Na de solve schrijft `hems/core/optimizer/battery_policy.py` per kwartier een
`battery_mode` en `battery_reason`:

| Mode | Betekenis |
|---|---|
| `setpoint` | De accu volgt het geplande laad-/ontlaadvermogen. |
| `self_consumption` | De runtime laat de lokale CT/zero-exportregeling het werk doen. |
| `hold` | De accu gaat naar 0 W; het net levert. |

De mode wordt alleen geannoteerd in `self_consumption` én als
`battery.local_self_consumption` aan staat. In andere gevallen blijft de mode
`setpoint`. Een laadplan of een taak die ontladen blokkeert, gaat vóór de
CT-loop. Bij het bereiken van de reserve gaat de accu naar 0 W.

De prijsdrempel voor lokaal ontladen is de goedkoopste laadprijs in het plan
(dan wel `max_charge_price_eur_kwh`) gedeeld door het round-triprendement, plus
de degradatiekosten. Ligt de actuele importprijs daaronder, dan houdt de accu
0 W vast.

## Dynamisch batterijdoel

Met `battery.dynamic_target=true` kiest de planner elke run een toekomstig
venster van `target_window_h` uur. Het doel dekt de verwachte baseload, de
warmtepomp (als die bestuurbaar is) en optioneel de EV (`target_include_ev`),
minus de verwachte PV. De veiligheidsmarge is `target_margin_pct`.

Vóór de solve controleert de engine of het doel haalbaar is met de huidige SoC,
het laadvermogen, het rendement en de resterende tijd. Zo niet, dan wordt het
doel verlaagd en gemeld. Een haalbaar doel wordt als harde SOC-conditie aan het
MILP opgelegd. `max_charge_price_eur_kwh` begrenst netladen; 0 betekent geen
grens.

## Zero-export

De generieke zero-exportregeling is optioneel:

- `battery.zero_export_enabled` (standaard `false`) schakelt de regeling in;
- `battery.zero_export_per_phase` (standaard `false`) regelt per fase in plaats
  van op het totale netvermogen;
- `zero_export_deadband_w`, `zero_export_interval_s` en `zero_export_gain`
  bepalen de regelkarakteristiek.

De harde zekeringgrens blijft altijd leidend. Zonder zero-export of local CT
volgt de accu het plan-setpoint.

## Forecast

De planner gebruikt de forecast alleen als die beschikbaar en vers is:

- PV: Open-Meteo global tilted irradiance, omgerekend met kWp,
  systeemverlies en temperatuurcorrectie;
- temperatuur: voor de warmtepomp-RC-band;
- cache: laatste succesvolle reeks blijft geldig tot `stale_after_s`;
- fallback: actuele meting, geleerd PV-profiel, de gemeten PV-vorm van
  gisteren (persistence) of 0 W.

De forecast is nooit onderdeel van de veiligheidslus. Zie
[CONFIGURATION.md](CONFIGURATION.md#voorspelling) voor de velden.

## Evaluatie en modelgezondheid

De runtime bewaart plannen en vergelijkt ze achteraf met het grootboek:

- `GET /api/plan/evaluation`: energie, kosten, MAE en coverage van het laatste
  plan;
- `GET /api/plan/execution`: de laatste afgesloten kwartieren versus het plan
  dat toen van kracht was;
- `GET /api/model-health`: status, confidence, MAE en vorige versie van het
  per-woning model;
- `POST /api/model/rollback`: terug naar de vorige modelversie;
- `GET /api/plan/presets`: vergelijking van kostenminimalisatie,
  zelfconsumptie en de nulmeting "geen slimme sturing" op dezelfde historie.

De evaluatie is bedoeld om de planner uitlegbaar te houden, niet om
achteraf het plan te herschrijven.

## Configuratie

De belangrijkste plannervelden staan in
[CONFIGURATION.md](CONFIGURATION.md#optimizer). Instellingen die alleen via
`config.json` of de API bereikbaar zijn, staan in
[STATUS.md](STATUS.md#alleen-via-configjson-of-api).
