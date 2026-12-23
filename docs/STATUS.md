# Status, beperkingen en open werk

**Versie:** 1.172.0-beta.1 · **Datum:** 2026-12-23

Dit is de canonieke statuspagina van KD Energy Control. Hij beschrijft wat werkt,
wat bewust beperkt is en welke functies nog niet af zijn. De pagina is bewust
concreet: "nog niet af" betekent dat de code of de validatie aantoonbaar
onvolledig is, niet dat een functie misschien ooit wenselijk zou zijn.

## Samenvatting

| Onderdeel | Status | Toelichting |
|---|---|---|
| Prijzen, saldering en tariefmotor | **Werkend** | Kwartier- en uurprijzen, 2026/2027-tabellen, exportondergrens en dynamische saldering. |
| Planner (MILP) | **Werkend** | Drie modi: kostenminimalisatie, zelfconsumptie en uit. |
| Heuristische fallback | **Werkt, met minder functionaliteit** | Levert altijd een veilig plan, maar niet alle plannerfuncties zijn beschikbaar. |
| Veiligheidslus en DLB | **Werkend** | 1s-lus, curve-DLB, noodafschakeling en gefaseerd herstel voor EV en batterij; overige lasten via Taken. |
| Grootboek en EV-declaratie | **Werkend** | Kwartierallocatie, kosten, E-Flux en ERE. |
| Forecast | **Optioneel, nog niet af** | Open-Meteo werkt, maar kwaliteit wordt niet bewaard of getoond. |
| EV-aansturing | **Werkend** | Vijf modi, EVCC-achtige hysterese en optionele fasewissel. |
| Taken | **Beta** | Achter `features.tasks`; canvas en API werken, een deel van de UI ontbreekt. |
| Deye | **Werkend, live getest** | Remote Mode met readback en watchdog. |
| Solis | **Niet op hardware gevalideerd** | Moderne Remote Dispatch is geïmplementeerd; legacy RC is experimenteel. |
| Marstek | **Niet op hardware gevalideerd** | Open API en Modbus zijn gesimuleerd getest. |
| Zigbee2MQTT | **Niet op hardware gevalideerd** | Alleen gesimuleerde MQTT-payloads. |
| MQTT-export | **Niet op hardware gevalideerd** | Discovery is getest, niet tegen een live HA-broker. |
| Webinterface | **Werkend** | Nederlandstalig, licht thema, Ingress-compatibel. |

## Nog niet af

Deze functies zijn gedeeltelijk aanwezig. Ze worden niet als "af" gepresenteerd.

### Forecastkwaliteit

- De planner meet het verschil tussen voorspelde en actuele PV.
- De kwaliteit wordt **niet persistent opgeslagen** en gaat bij een herstart
  verloren.
- De webinterface toont de kwaliteit niet; alleen bron, leeftijd en locatie.
- Er is nog geen validatie over een lange historie of per uur.
- Zonder forecast blijft de planner werken op de actuele meting, het geleerde
  profiel of 0 W.

### Veiligheidslaag, DLB en Taken

- DLB en noodafschakeling sturen **alleen EV en batterij**. Stekkers en
  warmtepompen worden niet automatisch geschakeld; daarvoor maakt de gebruiker
  Taken met `Zekeringbewaking is actief` of `Noodafschakeling is actief`.
- De Takenlus draait elke 5 seconden. Dit is geen 1s-veiligheidsgarantie; de
  harde beveiliging blijft bij EV en batterij.
- De netmeterkeuze gebruikt de P1 als primaire bron en de Deye-CT als fallback
  en kruiscontrole. De Deye-CT-fasevolgorde kan geroteerd zijn; bij fallback
  moeten fasegebonden instellingen worden gecontroleerd. Ontbreken beide
  metingen of zijn ze verouderd, dan wacht de beveiliging en waarschuwt zij.
- De warmtepomp-Taken-node werkt alleen als de warmtepomp `SET_ON_OFF`
  ondersteunt. De Sparrow P60 is alleen-lezen en kan via Taken niet worden
  geschakeld.
- `recovery_loads_stable_s` is sinds 1.171.0 niet meer in gebruik; de waarde
  blijft voor compatibiliteit in de configuratie.

### Energiehuis

- De kaart toont de actuele stromen en dagtotalen t/m het laatste afgeronde
  kwartier. Het lopende kwartier telt nog niet mee; de cutoff staat zichtbaar
  in de kaart.
- Individuele waarden voor een slimme stekker vereisen een gekoppelde
  vermogens- en/of energiemeting. Zonder meting toont de rij **geen meting**.
  De restpost **Overige apparaten** wordt dan als **geschat** gelabeld en
  bevat alle lasten die niet direct zijn gemeten.
- De metingen komen uit de HA-entiteiten die bij de asset zijn gemapt. De
  automatische suggestie is een voorstel op basis van eenheid/device_class en
  naam; bij meerdere sensoren of afwijkende namen moet je de keuze controleren
  in de wizard of via **Wijzig setup**. De mapping-editor is beschikbaar voor
  slimme stekkers en energiemeters bij een adapter met één asset; EV- en
  warmtepompmapping blijft automatisch.
- De restpost is een berekening (huisverbruik min EV, warmtepomp en direct
  gemeten stekkers), geen eigen meter. Hij kan niet los historisch worden
  geraadpleegd; de kaart is een live-overzicht en geen vervanging van het
  grootboek.

### Heuristische fallback

De fallback is bewust veilig en deterministisch, maar niet gelijkwaardig aan de
MILP:

- geen per-fase zekeringbewaking;
- geen maximale laadprijs voor netladen;
- geen dynamisch batterijdoel;
- geen terminalewaarde;
- geen full-power-laadblokken.

De MILP is de primaire route. Bij een solverfout of time-out zonder haalbare
oplossing neemt de fallback over en verschijnt een waarschuwing.

### Control-plane als enige schrijfpad

De control-plane kent prioriteiten, locks, een commandolevenscyclus en audit.
Niet elk schrijfpad loopt er echter doorheen:

- de EV-stroom wordt rechtstreeks via de adapter geschreven;
- de zekeringbewaking en de dead-man hebben eigen directe paden.

De documentatie presenteert de control-plane daarom als **hoofdroute**, niet als
enige route. Er is nog geen architectuurtest die directe writes blokkeert.

### Planvalidatie

- De runtime valideert plannen en voegt meldingen toe aan `plan.warnings`.
- Validatie is **adviserend**: een plan wordt niet tegengehouden.
- De registry wordt uit de configuratie afgeleid; pluginmanifests, modes en
  readback worden niet volledig meegenomen.

### Readback

- Deye en Solis lezen na een commando echt terug.
- Alfen, RAEDIAN, de generieke Modbus-adapter en Marstek declareren
  `readback=True`, maar werken na een write vooral met hun eigen cache.
- De documentatie belooft daarom geen algemene readbackgarantie.

### SG-Ready

- De plugin adverteert `SET_ON_OFF` en `READ_TEMPERATURE`.
- De adapter weigert alles behalve `SG_READY` en levert geen temperatuurmeting.
- `read()` is een lokale echo van de laatst gezette stand, geen hardwarefeedback.
- SG-Ready blijft bruikbaar als zwakke aan/uit-koppeling, niet als
  meet- of regellaag.

### Veiligheidscurve en thermiek

- De B/C/D/gG-curve wordt gebruikt om de DLB-wachttijd te verkorten en om
  inzicht te geven in de geschatte trip-tijd.
- Er is geen continue "toegestane stroom"-regelaar die de curve als harde grens
  oplegt.
- De thermische derating gebruikt de statische `grid.ambient_c`, niet een
  gemeten meterkasttemperatuur.

### Zelfconsumptie en zero-export

- De local-CT-modus in zelfconsumptie werkt alleen als
  `battery.local_self_consumption` aan staat. De standaard is `false`; zonder
  die optie valt de modus terug op een setpoint met exportboete.
- De generieke zero-exportregeling start alleen bij
  `battery.zero_export_enabled=true`. De standaard is `false`.
- `battery.zero_export_per_phase` is een aparte opt-in en geen algemene
  standaard.

### Taken

- De canvas-editor, validatie, simulatie, YAML-export en de API werken.
- De **YAML-importdialoog** ontbreekt in de webinterface; importeren kan via de
  API.
- Het **meldingenpaneel** ontbreekt; meldingen zijn via de API en het auditlog
  beschikbaar en blijven in het geheugen.
- De circuit breaker telt alleen mislukte **gebeurtenisacties**, niet elke
  aangehouden actie.
- Bij stapelende plannerkaarten wint de hoogste prioriteit; de "strengste
  waarde" is niet in alle gevallen leidend.

## Experimenteel of niet gevalideerd

| Onderdeel | Status | Wat ontbreekt |
|---|---|---|
| Solis moderne Remote Dispatch | **Niet op hardware gevalideerd** | Bevestiging op een echte S5/S6, firmware, failsafe en readback. |
| Solis legacy RC | **Experimenteel** | Alleen voor oude firmware; niet aanbevolen voor continue sturing. |
| Marstek Open API/Modbus | **Niet op hardware gevalideerd** | Validatie op een Venus E 3.0 en andere modellen. |
| Zigbee2MQTT | **Niet op hardware gevalideerd** | Test met echte stekkers, schakelaars en meters. |
| MQTT-export | **Niet op hardware gevalideerd** | Test tegen een live Home Assistant/Mosquitto-broker. |
| Alfen Eve | **Beperkt gevalideerd** | Modbus- en heartbeatgedrag zijn niet in deze repository op hardware vastgelegd. |
| Home Assistant-entiteitpicker | **Niet op hardware gevalideerd** | Alleen in de testomgeving gebruikt. |

## Bewust beperkt

- **Eén actief EV-laadpunt en één actieve auto.** Meerdere laadpunten worden bij
  het laden van de configuratie geweigerd.
- **OCPP is niet aanwezig.** RAEDIAN en Alfen zijn de EV-route. OCPP 2.0.1 komt
  later terug met een testcharger/CSMS.
- **De MQTT-export publiceert alleen EV-sensoren.** Niet alle apparaten,
  kosten of grootboekwaarden.
- **Zigbee2MQTT voegt één apparaat per adapter toe** en heeft geen automatische
  apparaatdiscovery.
- **De HA-bridge mapt automatisch alleen warmtepomp/Weheat.** Voor algemene
  stekkers is de entiteitpicker of de universele HA-adapter nodig.
- **Warmtepompmodellering dekt ruimteverwarming.** Tapwater wordt niet
  onderbroken.
- **De salderingsjaarcap wordt per kwartier benaderd.** Bij een bijna volle
  salderingsruimte kan de planning optimistischer zijn dan de werkelijkheid.
- **De warmtepomp is alleen bestuurbaar met `SET_ON_OFF` of `SG_READY`.**
  Een alleen-lezen koppeling zoals Weheat krijgt geen plan en geen
  dead-man-commando.
- **De simulator is test-only.** Hij hoort niet in een productieconfiguratie.

## Alleen via config.json of API

Deze instellingen werken, maar zijn niet in de webinterface opgenomen:

| Instelling | Functie |
|---|---|
| `optimizer.dry_run` | Plannen zonder te schakelen; alleen voor ontwikkeling en diagnose. |
| `optimizer.soft_constraint_penalty_eur_kwh` | Boete voor zachte comfort-/EV-tekorten. |
| `optimizer.prefer_full_power` | Volledige EV-laadblokken in de goedkoopste kwartieren. |
| `optimizer.full_power_penalty_eur_kwh` | Boete op EV-deelbelasting die de volledige-blokvoorkeur afdwingt. |
| `battery.terminal_value_eur_kwh` | Waarde van resterende accu-energie aan de horizon. |
| `battery.zero_export_per_phase` | Zero-export per fase in plaats van op het totaal. |
| `grid.connection` | Gereserveerd compatibiliteitsveld; wordt niet gebruikt. |

## Bekende technische aandachtspunten

Deze punten zijn bewust **niet** in deze release opgelost; ze horen bij
een code- of UI-wijziging.

1. **WebSocket-authenticatie.** `WS /ws/status` heeft geen aparte tokencontrole
   en omzeilt de direct-API-guard. Publiceer poort 8098 daarom niet rechtstreeks
   op internet. Een auth-fix of het uitschakelen van de socket bij
   `direct_api=false` is als aparte codefix voorgesteld; die is nog niet
   uitgevoerd.
2. **Dode code.** Enkele oude helpers en DOM-id's zijn niet meer aangesloten.
   Opruimen is apart werk en geen documentatiefout.

## Volgende stappen

- forecastkwaliteit persistent maken en op lange historie valideren;
- de heuristische fallback gelijktrekken met de MILP of de verschillen bewust
  blijven documenteren;
- directe schrijfpaadjes onder de control-plane brengen en met een
  architectuurtest bewaken;
- pluginmanifests meegeven aan de planvalidatie;
- readback per plugin daadwerkelijk implementeren of `readback=False` zetten;
- de YAML-importdialoog en het meldingenpaneel in de UI afmaken;
- hardwarevalidatie van Solis, Marstek, Zigbee2MQTT en de MQTT-export;
- WebSocket-authenticatie toevoegen.
