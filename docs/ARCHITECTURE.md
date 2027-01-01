# Architectuur

KD Energy Control is één gecontaineriseerde service met vier strikt gescheiden
lagen. De scheiding is niet cosmetisch: de veiligheidsregeling moet blijven
werken als de optimizer vastloopt, en de tariefmotor moet los testbaar blijven
van netwerk en hardware.

De planner zelf staat uitgebreider beschreven in [PLANNER.md](PLANNER.md);
de status en beperkingen in [STATUS.md](STATUS.md). Het ontwerp voor de
adaptieve planner staat in [ADR-007](adr/ADR-007-adaptive-planner.md).

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│ 1. Edge control (adapters + runtime)                                         │
│    DSMR P1 · RAEDIAN · Modbus TCP · HA REST · SG-Ready · HomeWizard            │
│    veiligheidslus 1 s  ·  MPC-lus 5–15 min  ·  dead-man  ·  write-throttling  │
├──────────────────────────────────────────────────────────────────────────────┤
│ 2. Optimalisatie (core/optimizer)                                            │
│    MILP-formulering in CVXPY · HiGHS · Strategy Pattern · heuristische fallback│
├──────────────────────────────────────────────────────────────────────────────┤
│ 3. Boekhouding (core/ledger + storage)                                       │
│    kwartiergrootboek · herkomstallocatie · kosten · EV/MID · ERE · export     │
├──────────────────────────────────────────────────────────────────────────────┤
│ 4. Interface (api + web)                                                     │
│    FastAPI REST/WS · Nederlandstalige SPA · Ingress · HA App-verpakking       │
└──────────────────────────────────────────────────────────────────────────────┘
```

## Datastroom per kwartier

1. **Adapters** lezen meter, PV, batterij, EV en warmtepomp. Ze normaliseren alles naar
   UTC, watt en kWh en rapporteren capabilities en health.
2. De **veiligheidslus** leest elke seconde de P1-fasestromen (met de Deye-CT als
   fallback en controle). Bij overschrijding van de ingestelde DLB-drempel verlaagt zij
   de EV-laadstroom en daarna de batterij. Stekkers en warmtepompen worden niet
   automatisch geschakeld; dat gebeurt alleen via Taken. Zij wacht nooit op de solver.
3. De **MPC-lus** verse prijzen en, indien beschikbaar, voorspellingen, bouwt
   `OptimizationInput` en lost het MILP op in een thread. Alleen de eerste
   tijdstap wordt geschreven; de rest is plan. Zonder forecast gebruikt de
   planner actuele metingen, persistence of het vaste profiel.
4. De **grootboeklus** sluit afgeronde kwartieren, integreert vermogens naar energie,
   alloceert naar net/zon/batterij en schrijft kosten, EV-sessies en laadvergoedingscredits.
5. De **watchdog** controleert of de veiligheidslus recent heeft gedraaid. Zo niet, dan
   gaan laadpaal, batterij en SG-Ready naar veilige standen.

De dead-man bewaakt de **besturingscyclus** (MPC). De watchdog bewaakt de
**veiligheidslus**. Dat zijn twee verschillende timers met een verschillend
doel; ze worden hieronder apart beschreven.

## UTC-first tijd

Alle interne tijdstempels zijn timezone-aware UTC. Lokale tijd bestaat alleen aan de
randen:

* het inlezen van een lokale kalenderdag of contracttarief,
* het tonen van grafieken,
* het bepalen van de volgende vertrektijd.

Een lokale etmaal heeft daardoor 92 kwartieren (laatste zondag maart), 96 (normaal) of
100 (laatste zondag oktober). De prijsmotor en optimizer werken op een UTC-rooster en
hebben daarvoor geen speciale DST-takken nodig.

## Tariefmotor

De motor normaliseert elke marktprijs naar **exclusief btw en exclusief Nederlandse
heffingen**. Daarna:

```text
dynamic_import = (market + supplier_markup + purchase_fee + energy_tax_excl) * (1 + vat)
dynamic_export = max(market + export_fee, minimum_pct * kale_leveringsprijs) - teruglever_kosten
fixed_import   = geconfigureerd all-in tarief
fixed_export   = max(fixed_export, minimum_pct * kale_leveringsprijs) - teruglever_kosten
```

Sinds 1 januari 2027 is de salderingsregeling vervallen. De verkoopwaarde is de
terugleververgoeding: marktprijs plus terugleververgoeding, minus
terugleverkosten. Er is geen jaarlijkse netting meer; import en export worden
per kwartier apart verrekend. De wettelijke minimumondergrens van 50% van het
kale leveringstarief is configureerbaar (`enforce_export_minimum`) en geldt ook
voor dynamische contracten; bij negatieve marktprijzen blijft het teken
ongewijzigd.

De **leverancierscorrectie** (`tariffs.tax_correction`) blijft beschikbaar voor
de dubbele energiebelasting op thuisbatterijen. Zonder
`tax_correction = "supplier"` schakelt de planner batterij-export uit zodra
netladen aanstaat. Zo kan er geen net→batterij→net-stroom zonder
belastingcorrectie ontstaan. De keuze kan later in 2027 alsnog op `supplier`
worden gezet; de guard is niet langer datumafhankelijk.

Uurcontracten worden ondersteund door per lokaal klokuur de vier kwartierprijzen te
middelen; de rest van de keten blijft op 15 minuten werken. Zo blijven 96 tijdstippen
en dezelfde optimizer bruikbaar.

Belastingtabellen staan in `hems/config.py` (`TAX_TABLES`) en capaciteitstarieven in
`CAPACITY_TARIFFS`. De jaarkeuze gebeurt per lokaal tijdstip, tenzij `tax_year` is gezet.

## MPC en MILP

Per cyclus wordt één lineair MILP opgelost. De invoer is:

* het eerste kwartier: de actuele PV- en baseloadmeting;
* volgende kwartieren: een gemiddeld gemeten baseloadprofiel uit de laatste
  14 dagen, met het vaste profiel als fallback;
* PV voor volgende kwartieren: de optionele Open-Meteo-forecast, anders het
  geleerde PV-profiel of 0 W.

De doelfunctie:

```text
min  Σ_t Δt · ( import_t · c_in,t
                − export_t · c_out,t
                + degradatie · ontladen_t
                + boetes voor zachte comfort-/EV-tekorten )
     − terminalewaarde · (SoC_eind − reserve)
```

Belangrijkste variabelen en randvoorwaarden:

* `import`, `export`, `battery_charge`, `battery_discharge`, `ev_power`, `hp_power`,
  `curtail`, `peak` ≥ 0, plus binaire `ev_on`, `hp_on`, `battery_charging_mode` en
  `grid_importing`;
* vermogensbalans: `import − export + (pv − curtail) + ontladen = baseload + ev + hp + laden`;
* geen gelijktijdige import en export;
* accu-SoC tussen grenzen, eind-SoC ≥ reserve, degradatiekosten, netladen alleen met
  fiscale bevestiging;
* accu met optioneel apart laad- en ontlaadrendement; zonder aparte waarden geldt
  `sqrt(efficiency)`;
* terminalewaarde op energie boven de reserve voorkomt leegloop aan het
  horizon-einde;
* EV: 0 of minimaal 6 A × fase × 230 V, maximumstroom, doel-SoC vóór vertrek;
* warmtepomp: min/max vermogen, minimale aan/uit-tijden, RC-temperatuurband;
* net: netto import onder de planninglimiet per fase (`grid.plan_limit_a`,
  standaard `fuse_a − 1 A`);
* per-fase: bekende enkelfase-batterij/EV/WP-belasting wordt op de juiste fase
  opgeteld; bij een onbekende enkelfase-EV-fase wordt de per-fase optimalisatie
  overgeslagen met een waarschuwing;
* curtailment alleen tot de PV-productie.

HiGHS via CVXPY ondersteunt geen gemengd-integer kwadratische doelfunctie. Alle hulpvariabelen
en boetes zijn daarom lineair. De solver krijgt een tijdslimiet en MIP-gap. Bij een
time-out met een haalbare oplossing gebruikt de planner die incumbent en markeert
het plan met een waarschuwing. Alleen bij infeasibility, een solverfout of een
time-out zonder haalbare oplossing schakelt de engine naar de deterministische
heuristiek. Die levert altijd een veilig plan en markeert
`solver = "heuristic-fallback"`. De heuristiek is bewust eenvoudiger; zie
[STATUS.md](STATUS.md) voor de verschillen.

### Planner-modi

Er zijn drie planner-modi. Alleen de eerste twee komen bij de solver; `off` slaat
de solve volledig over.

| Modus | Aanpassing |
|---|---|
| `cost_minimization` | Ongewijzigde netto kosten. |
| `self_consumption` | Export wordt met ten minste 2 ct/kWh ontmoedigd en de accu exporteert nooit; de local-CT-loop is de standaard als `battery.local_self_consumption` aan staat. Zonder die optie valt de modus terug op een setpoint met exportboete. |
| `off` | Geen plan en geen automatische sturing. De veiligheidslus, DLB, dead-man en het grootboek blijven werken en de accu wordt aan de omvormer overgedragen. |

De modus verandert uitsluitend coëfficiënten en hard/zacht-randvoorwaarden; er is
één MILP-kern. De vijf experimentele modi (piekbewaking, comfort, back-up, accu
sparen en max-power arbitrage) zijn in 1.152.0 verwijderd; zie
[ADR-005](adr/ADR-005-drie-plannermodi.md) voor wat er later terugkomt en onder
welke voorwaarden.

De planner schrijft de gekozen accu-uitvoermodus per kwartier in
`PlanSlot.battery_mode` (`setpoint`, `self_consumption` of `hold`), met een
korte `battery_reason`. De runtime voert die mode uit; bij `self_consumption`
wordt alleen de Remote Mode losgelaten en daarna geen hold- of setpointcommando
meer gestuurd. Zo blijft het plan de bron van waarheid en gaat de Deye/Solis
naar de lokale CT/0-exportregeling.

In `self_consumption` bepaalt niet alleen het plan maar ook de actuele
importprijs of de accu lokaal mag ontladen. De grens is de goedkoopste
laadprijs in het plan (anders `max_charge_price_eur_kwh`) gedeeld door het
round-triprendement, plus degradatie. Ligt de importprijs daaronder, dan houdt
de accu 0 W vast en levert het net. Een laadplan of een taak die ontladen
blokkeert, gaat vóór de CT-loop.

Bij `off` wist de runtime het plan, stuurt één eindopdracht per bestuurbare
asset (accu naar de omvormer, EV-sessie stoppen, SG-Ready normaal, curtailment
opheffen) en plant daarna niets meer. De MPC-lus blijft draaien om prijzen en
metingen te verversen en de dead-man aan te raken; zonder dat laatste zou de
watchdog na de time-out alle assets passief zetten.

### Dynamisch batterijdoel en zero-export

`battery.dynamic_target` kiest elke MPC-run een toekomstig venster op basis van
vermeden kosten. Het doel dekt de verwachte baseload, de warmtepomp (als die
bestuurbaar is) en optioneel de EV, minus de verwachte PV. Vóór de solve wordt
gecontroleerd of het doel haalbaar is; zo niet, dan wordt het verlaagd en
gemeld. Zie [CONFIGURATION.md](CONFIGURATION.md#batterij) voor de velden.

De generieke zero-exportregeling is optioneel (`battery.zero_export_enabled`,
standaard uit) en regelt standaard op het totale netvermogen. Met
`battery.zero_export_per_phase` wordt per fase bijgestuurd. De harde
zekeringgrens blijft altijd leidend.

## Veiligheid en besturing

De veiligheidslus draait elke seconde en gebruikt de actuele netmeting (P1 primair,
Deye-CT fallback/kruiscontrole) en het laatste plan:

1. hoogste fasecurrent boven `safety.dlb_start_a` (standaard 25,5 A bij 3×25 A)
   → EV-stroom verlagen; bij een te grote verlaging eerst naar de
   minimumlaadstroom (6 A) en pas na de grace-tijd naar 0 A;
2. nog te hoog → batterijlaadstroom verlagen; een batterij die ontlaadt blijft
   ontladen binnen de reserve-SoC;
3. anders geleidelijk herstellen richting het kwartierplan.

Boven `safety.emergency_cutoff_a` (standaard 27 A) volgt **noodafschakeling**:
alleen EV en batterij gaan naar 0; een accu die ontlaadt blijft ontladen.
Stekkers en warmtepompen worden niet automatisch geschakeld; gebruikers kunnen
daarvoor in Taken de voorwaarden `Noodafschakeling is actief` of
`Zekeringbewaking is actief` gebruiken. Het herstel start onder
`emergency_cutoff_a − emergency_release_margin_a`, wacht `emergency_release_s`
en bouwt daarna gefaseerd op: de EV op minimum en na `recovery_ev_min_s` de
EV-ramp met `recovery_ev_step_a` per `recovery_ev_step_s`. De batterij volgt
daarna de normale regeling. Blijft de fasecurrent na EV- en batterijmaatregelen
hoog, dan waarschuwt HEMS. Een verouderde meting schakelt nieuwe ingrepen uit.

Bij meerdere batterijen is de ontlaadstap fasebewust: de lus kiest alleen de units op de
overbelaste fase, rekent met 230 V per enkelfase-unit en laat units op andere fasen
ongemoeid. De planner ziet één geaggregeerde batterij (`BatteryState`); een aparte
setpointverdeler splitst het plan over de units op basis van SOC-ruimte, maximaal
vermogen en het faseplafond.

Daarnaast begrenst de runtime het batterijlaadvermogen op de werkelijke
fasecurrenten. Is de EV in het huidige kwartier lager aan het laden dan gepland,
dan mag de batterij de ongebruikte ruimte benutten. Bij een dreigende
faseoverschrijding wordt eerst de batterijlaadstroom verlaagd en pas daarna de
EV door DLB teruggeschroefd. De veiligheidslus blijft de harde grens.

### Netmeterkeuze en fallback

Een HomeWizard P1 (of andere externe P1-meter) is leidend boven een
omvormer-CT. De P1 is onafhankelijk van de Deye Modbus-verbinding en levert
fasecurrenten. De Deye-CT blijft beschikbaar als fallback wanneer de P1
ontbreekt of langer dan 10 seconden niet is bijgewerkt. Zijn beide meters
vers, dan wint de hoogste prioriteit (P1), behalve wanneer de andere meter meer
dan 2 A hoger meet: die conservatieve waarde wordt dan gebruikt en er volgt een
waarschuwing. Een verschil in totaalvermogen van meer dan 20% (minimaal 500 W)
geeft eveneens een waarschuwing. Bij twee verouderde meters wacht de
beveiliging en waarschuwt zij.

De P1-fasevolgorde is leidend. In de praktijk kan de Deye-CT fasevolgorde
geroteerd zijn; dat maakt voor de max-fasebewaking niet uit, maar bij gebruik
van de Deye-CT als fallback moeten fasegebonden instellingen opnieuw worden
gecontroleerd.

`CommandGate` voorkomt onnodige schrijfacties: alleen bij gewijzigde waarde, buiten een
dode band, met een minimuminterval en een maximum per uur. Dit beschermt EEPROM/flash van
omvormers en batterijen. Veiligheidscommando's kunnen de gate met `force` passeren.

De dead-man's switch controleert of de MPC-besturingscyclus recent heeft gedraaid. Bij uitval:
EV-laadstroom naar 0 A, batterij passief, SG-Ready stand 2 (Normaal).
Daarnaast heeft de laadpaal zelf een lokaal veilig terugvalprofiel. De watchdog
controleert de veiligheidslus en zet bij uitval dezelfde veilige standen.

## Per-woning model

De planner leert uit het grootboek een baseloadprofiel per woning:

* 192 bins: weekdag/weekend × 96 kwartieren;
* baseload- en PV-profiel per bin;
* EV-patroon: aantal sessies, mediane sessie-energie, aankomst- en vertrektijd;
* mediaan per bin, zodat uitschieters weinig invloed hebben;
* coverage, confidence en validatie-MAE op de laatste 20% van de periode;
* status `insufficient`, `preliminary` of `ready`;
* opgeslagen in de `settings`-tabel, met de vorige versie voor rollback;
* zonder voldoende data: het vaste huishoudprofiel of de 14-daagse meting.

Het model wordt maximaal eens per 24 uur ververst. Een trainingsfout laat de
planner terugvallen op de bestaande meting of het vaste profiel. Het PV-profiel
wordt alleen gebruikt als `optimizer.use_learned_pv_profile` aan staat en er
voldoende dekking is; het is een climatologie, geen weersvoorspelling.

## Forecastlaag

De optionele forecastlaag staat los van de planner en de veiligheidslus:

| Onderdeel | Gedrag |
|---|---|
| Provider | Open-Meteo, geen API-key; uurwaarden voor temperatuur en global tilted irradiance. |
| Locatie | `site.latitude`/`site.longitude`, anders de locatie uit `GET /api/config` van Home Assistant. |
| PV-model | `kWp × GTI × systeemverlies × temperatuurcorrectie`; een eenvoudig model, geen paneelmodel. |
| Interpolatie | Uurwaarden worden lineair naar kwartieren geïnterpoleerd. |
| Cache | Laatste succesvolle reeks blijft geldig tot `stale_after_s`; bij een fout gebruikt de planner die reeks met een waarschuwing. |
| Fallback | Zonder locatie, providerfout of stale cache: actuele meting, geleerd PV-profiel of 0 W. |
| Kwaliteit | De runtime vergelijkt de voorspelde PV met de actuele PV en bewaart MAE en bias in het geheugen. Deze meting is niet persistent en wordt nog niet in de UI getoond. |
| Veiligheid | De veiligheidslus leest nooit de forecast; een providerfout kan de runtime niet blokkeren. |

## Grootboek en allocatie

Per afgesloten kwartier worden opgeslagen:

* werkelijke netafname/-levering (cumulatieve meterstanden of vermogensintegratie),
* PV-productie, batterij laden/ontladen, EV- en warmtepompenergie,
* baseload,
* inkoop- en verkoopprijs,
* per-apparaatallocatie naar herkomst.

De allocatie is proportioneel of op prioriteitsreeks. Zon wordt eerst aan actieve lasten
toegewezen, daarna batterijontlading, daarna net. De som van alle toegerekende kWh sluit
aan op het gemeten verbruik. Batterijladen en export zijn systeemstromen en geen
apparaatlast; batterijverliezen en niet-toegerekende laadkosten staan als reconciliatie in
het intervaldetail.

Kosten per apparaat zijn een transparante toerekening, geen vervanging van de
meterrekening. Het dashboard toont beide naast elkaar.

## EV, MID, laadvergoeding en ERE

RAEDIAN/Alfen-sessies worden omgezet naar
`EvSession`-events. Het grootboek bewaart:

* sessie-ID, tag, voertuig, start/eind,
* begin- en eindstand van de MID-meter (Wh → kWh),
* alle MeterValues,
* de energiekosten naar herkomst,
* vaste kosten naar rato,
* de laadvergoeding als apart veld.

De integrale kostprijs is de som van variabele kosten, energiebelasting/btw voor zover
van toepassing en het vaste-kostenaandeel. De laadvergoeding verlaagt die kostprijs bij
integrale vergoeding, maar niet bij een marktconforme doorleveringsafspraak. Zonder
MID-meter wordt bij `compensation.require_mid_meter` geen laadvergoeding toegekend.

De ERE-koppeling met Joulo staat hier los van: die leest alleen de ERE-positie,
openstaande verkopen en marktprijs en boekt niets automatisch.

## Adaptercontract

Elke adapter implementeert:

```python
async def start() -> None
async def stop() -> None
async def read() -> AdapterSnapshot        # nooit exceptions
async def apply(command) -> CommandResult  # nooit exceptions
def health() -> DeviceHealth
def drain_events() -> list[AdapterEvent]
def capabilities(asset_id) -> set[Capability]
```

`read()` en `apply()` mogen nooit een exception naar de runtime laten ontsnappen. Een
kapotte kabel of een offline laadpaal wordt een warning en een `ok=False`-resultaat.
Events zijn de enige weg waarlangs EV-sessies het grootboek bereiken.

Home Assistant-entiteiten worden per asset gemapt, niet op de adapter. De
universele `homeassistant`-adapter en `ha_entity` lezen de mapping uit
`asset.options["entities"]`; de wizard stelt die automatisch voor op
eenheid/device_class en Nederlandse/Engelse naamhints, en laat de gebruiker
haar voor stekkers en energiemeters handmatig corrigeren. Bij het wijzigen van
een bestaande adapter met één asset zet `configure_config` de gekozen mapping
door naar dat asset en werkt het de capabilities bij.

## Taken en stekkerholds

De takenlaag is deterministisch en doet geen I/O: `hems/core/tasks` levert
overrides en de runtime voert ze uit via dezelfde gate en control-plane als de
planner. `Laadmoment actief` heeft een release-grace van 2 minuten, zodat korte
dips in batterijvermogen of EV-status geen uit/aan-fladdering veroorzaken;
onbekende metingen houden een actieve voorwaarde binnen die grace-periode en
laten haar daarna vervallen.

Een `plug_hold`-override wordt pas als afgerond beschouwd als de adapter de
gewenste schakelaarstand terugmeldt. Niet-bevestigde opdrachten worden met een
backoff herhaald en na drie pogingen als waarschuwing gemeld. De vastgehouden
stand en het hersteldoel staan in `<data_dir>/plug_holds.json`, zodat een
herstart of configuratiewijziging de stekker alsnog herstelt. Een uit-taak
herstelt naar aan; een aan-taak naar de stand van vóór de taak. Adapters zonder
terugmeldbare schakelaarstand (zoals de simulator) krijgen de opdracht één keer.

## Control-plane

De control-plane staat tussen planner/veiligheid en de adapters en kent
prioriteiten, een owner per asset, een commandolevenscyclus en een auditlog.
Zie [CONTROL_PLANE.md](CONTROL_PLANE.md) voor de actuele werking en de
belangrijke nuance dat niet elk schrijfpad er al doorheen loopt.

## Energiehuis-overzicht

Het Energiehuis-overzicht op de Overzicht-tab is een read-only visualisatie van
dezelfde `HouseState` en hetzelfde grootboek als de rest van het dashboard.
`hems/core/energy_house.py` bouwt de payload puur uit de live status, de
kwartierintervallen van vandaag en de toerekeningen. De API-route
`GET /api/energy-house` leest die data en schrijft niets naar hardware.

- **Actueel**: net, zon, accu (incl. SoC), EV, warmtepomp, huisverbruik,
  direct gemeten stekkers en de restpost `overige`.
- Leidingen blijven bij een geconfigureerd onderdeel zichtbaar; bij 0 W doven
  ze (`.is-idle`) in plaats van te verdwijnen. De pulsen lopen van de HEMS naar
  het onderdeel; bij netimport en accu-ontlading keert de pulsrichting om
  (`.is-reverse`). Er zijn geen pijlpuntjes.
- Meten staat los van besturen: een gemeten warmtepomp verschijnt ook wanneer
  de besturingsflag `heat_pump.enabled` uit staat, omdat de runtime die meting
  wel meeneemt in `house.thermal` en `baseload_w`. Accu en EV volgen de
  runtime: zonder die meting worden zij niet als apart component getoond.
- **Dagtotalen**: netimport/-export, zon, accu laden/ontladen, EV,
  warmtepomp, direct gemeten stekkers, huisverbruik en `overige`, opgeteld
  over de afgeronde kwartieren tot en met het laatste interval. Het lopende
  kwartier telt niet mee; `today.until` is de zichtbare cutoff.
- **Restpost**: `overige = huisverbruik - EV - warmtepomp - direct gemeten
  stekkers`. De huiswaarde komt uit de canonieke meter en dezelfde
  `baseload_w`-formule als de planner. Ontbreekt een meting, dan blijft het
  bedrag een schatting (`overige.estimated`) en toont de betreffende rij
  `geen meting`.
- **Indeling**: de backend bepaalt `layout.rows` (3/4/5 rijen) en het aantal
  zichtbare apparaten; de frontend rendert het paneel als HTML/CSS. De scene
  gebruikt vaste coördinaten in een 1000×620-stage die naar de kaartbreedte
  schaalt; de stagehoogte groeit mee met 4 of 5 rijen. Op smalle schermen
  toont de kaart een compacte lijst in plaats van de geschaalde scene.
- **Assets**: de huisafbeeldingen staan in `web/static/energy-house/`; de
  Lucide-iconen zijn lokaal als SVG-symbolen ingebed en de ISC/MIT-licentie
  staat ernaast. Er zijn geen externe requests of CDN-afhankelijkheden.

## Packaging

Dezelfde image draait zelfstandig en als HA App:

* `Dockerfile` — multi-stage, non-root, healthcheck, `/data`-volume.
* `docker-compose.yml` — lokale installatie met web/API-poort.
* `ha-app/config.yaml` — App-manifest met Ingress, opties en een GHCR-image.
* `ha-app/Dockerfile` — bouwt de App lokaal uit `ha-app/src` wanneer de
  image-regel ontbreekt.
* `ha-app/src/` — versiegebonden kopie van `hems/`, `web/`, `pyproject.toml`,
  `uv.lock` en `README.md`, zodat de App-repository self-contained is.
* `scripts/sync_ha_app_src.sh` — houdt die kopie gelijk aan de rootbron.
* `scripts/stage_ha_app.sh` — kopieert de complete App naar `/addons` of
  `dist/` en verwijdert de `image:`-regel voor een lokale build.

De App draait niet privileged en gebruikt geen host-netwerk. P1-over-IP, RAEDIAN en Modbus
verlopen via gewone TCP-poorten; USB-serieel vereist in HA OS een expliciete device-mapping
(buiten deze standaardconfiguratie).

## Beveiliging en netwerk

- De webinterface gebruikt relatieve paden en is onder Ingress bereikbaar.
- Met `HEMS_AUTH_TOKEN` is lezen open en schrijven beheerder-only; zonder token is
  de app volledig open. Publiceer de poort niet rechtstreeks op internet.
- De optionele directe poort (8098) is standaard geblokkeerd buiten
  Ingress/localhost/Supervisor.
- `WS /ws/status` heeft nog geen aparte tokencontrole. Behandel de poort als een
  vertrouwd netwerk en publiceer hem niet rechtstreeks. Een auth-fix is als
  aparte codewijziging voorbereid.
- Geheimen staan in `/data/config.json` en worden in de API, diagnostiek en
  back-ups geredigeerd waar dat kan.
