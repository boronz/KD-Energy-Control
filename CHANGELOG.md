# Changelog

Alle noemenswaardige wijzigingen aan KD Energy Control. Opzet volgens
[Keep a Changelog](https://keepachangelog.com/nl/1.1.0/) en semantische versienummering.

## [1.173.0-beta.1] — 2027-01-01

### Verwijderd

- **Salderingsregeling volledig verwijderd.** Per 1 januari 2027 is er geen
  jaarlijkse netting meer; teruglevering wordt per kwartier verrekend tegen de
  terugleververgoeding. Verwijderd zijn `SALDERING_END`, `saldering_active()`,
  de salderingstak en `components["saldering"]` in de tariefmotor,
  `PriceSlot.saldering`, `TaxTable.saldering_ends_on`, de configuratievelden
  `saldering_enabled`, `saldering_remaining_kwh` en `saldering_applies_dynamic`,
  de salderingskolom in nieuwe `tariff_slots`-schema's en de
  salderingsopties in de webinterface.
- **Salderingsjaarcap-waarschuwing** en de bijbehorende documentatie zijn
  vervallen.

### Behouden

- **Leverancierscorrectie batterij** (`tariffs.tax_correction` / dubbele
  energiebelastingcorrectie) en de batterij-exportguard blijven volledig
  intact. Zonder `supplier` schakelt de planner batterij-export uit wanneer
  netladen aanstaat; de keuze kan later in 2027 alsnog worden aangezet. De
  guard is niet langer datumafhankelijk.
- **Terugleververgoeding, terugleverkosten en de wettelijke
  minimumondergrens** (`enforce_export_minimum`, 50%-regel) blijven werken.

### Migratie

- Oude configuraties met `saldering_*`-velden worden bij het laden
  gemigreerd; de velden worden verwijderd en `tax_correction` blijft behouden.
- Bestaande databases met de oude kolom `tariff_slots.saldering` blijven
  bruikbaar; de kolom wordt niet meer gelezen of geschreven. Nieuwe databases
  krijgen de kolom niet (`SCHEMA_VERSION` 3).

### Tests

- Salderingstests vervangen door tests dat import en export ook in 2026/2027
  gescheiden blijven, dat de export-ondergrens blijft werken, dat de
  leverancierscorrectie `none`/`unknown` blokkeert en `supplier` toestaat, dat
  oude configvelden worden opgeruimd en dat prijsopslag en oude databases
  zonder salderingskolom werken.

## [1.172.0-beta.2] — 2026-12-23

### Opgelost

- **LFP-kalibratie houdt de accu niet meer de rest van de dag op 100 % vast.**
  Tijdens een kalibratiedag stond `max_soc_pct` voor de hele horizon op 100 %;
  het kalibratiedoel eindigde wel na de hold, maar daarna was er geen enkele
  prikkel om boven het normale `max_soc_pct` te ontladen. De MILP krijgt nu na
  de hold + ontlaadgrace weer het normale plafond (bij jou 90 %), waardoor het
  plan na de hold direct het surplus ontlaadt. In het live-plan van 23 december
  betekent dit: vol om 04:45 UTC, 2 uur vasthouden tot 06:45 UTC en om 07:15 UTC
  weer op 90 % — in plaats van 100 % vasthouden tot 15:30 UTC.
- **Kalibratiedoel blijft zichtbaar en wordt niet gewist.** De dynamische-doel-
  laag gooide `_battery_target_info` tijdens de kalibratie weg; daardoor toonde
  de status geen kalibratiedoel en verdween de uitleg. Het kalibratiedoel wordt
  nu behouden zolang de kalibratie actief is.
- **Hold-afronding werkt ook tijdens de geplande ontlading.** De hold-teller
  controleert nu eerst of de hold-tijd verstreken is; een geplande ontlading
  naar 90 % telt niet meer als voortijdige afbreking. Alleen een diepe dip
  (onder het normale plafond minus 5 procentpunt) breekt de hold af.

### Tests

- Nieuwe MILP-test voor het zachte plafond na een tijdelijk 100 %-doel, met en
  zonder export; nieuwe runtime-tests voor het kalibratiedoel, het behoud van
  statusinfo, afronding tijdens de geplande ontlading en een diepe SoC-dip.

## [1.172.0-beta.1] — 2026-12-23

### Opgelost

- **Vergelijker telt zelfconsumptie niet langer te laag.** De vergelijking
  modelleerde de zelfconsumptie-modus via de MILP, die bewust nooit via
  setpoints ontlaadt (`battery_no_discharge`); daardoor ontbrak het ontladen
  door de omvormer en leek “sturing uit” vaak voordeliger dan zelfconsumptie.
  Zelfconsumptie wordt nu doorgerekend als de omvormer-zelfconsumptie (laden op
  overschot, ontladen bij tekort) plus netladen op goedkope momenten wanneer dat
  goedkoper is dan een later duur tekort. Zelfconsumptie is daarmee nooit duurder
  dan de nulmeting.
- **Besparing in de vergelijking is nu eenduidig.** `savings_eur`/`savings_pct`
  per modus worden uitgedrukt ten opzichte van de nulmeting “geen slimme
  sturing” (positief = goedkoper dan niets doen) in plaats van ten opzichte van
  de modus die op dat moment toevallig draaide. `/api/plan/presets` geeft nu ook
  `baseline_cost_eur` terug.
- **Winst van laadsessies is zichtbaar.** `EvCostBreakdown` heeft een
  `profit_eur` (vergoeding minus kostprijs); de laadsessietabel en -detail tonen
  “Winst” in plaats van alleen de netto kosten.

### Gewijzigd

- **Kerncijfers op de Overzicht-pagina.** Bovenaan Overzicht staat een compact
  blok met kosten totaal, opbrengst laden, winst laadsessies en de besparing van
  de beste modus ten opzichte van sturing uit. De vergelijking toont per modus
  het verschil met “sturing uit”.

## [1.171.1] — 2026-12-21

### Opgelost

- **Taken: “Kaart toevoegen” opent weer betrouwbaar de kaartenlijst.** In de
  loginmodal ontbrak een sluitende `</div>`, waardoor de kaartkiezer en het
  uitlegvenster in de verborgen loginmodal stonden en niet zichtbaar konden
  worden. De modalstructuur is hersteld; ook het login-foutmeldingselement is
  teruggezet.
- **Eerste klik na een poortactie wordt niet meer ingeslikt.** De
  `suppressClick`-afhandeling gold voor de hele Taken-pagina; daardoor kon een
  snelle klik op “+ Kaart toevoegen” of een zoomknop verloren gaan. Alleen de
  synthetische klik binnen het canvas wordt nu onderdrukt.
- **Gebeurtenistaak met bestaande Als-kaart:** de knop “+ Kaart toevoegen” is
  dan uitgeschakeld met uitleg; nieuwe kaarten voeg je via een uitgang toe.

## [1.171.0] — 2026-12-21

### Gewijzigd

- **DLB en noodafschakeling sturen alleen nog EV en batterij.** Slimme stekkers
  en warmtepompen worden niet meer automatisch uitgeschakeld, ook niet bij de
  harde noodgrens. De normale DLB verlaagt eerst de EV en daarna de batterij;
  de noodfase zet alleen EV en batterij op 0. Blijft de fasecurrent daarna
  hoog, dan verschijnt een waarschuwing dat overige lasten via Taken moeten
  worden geschakeld.
- **Nieuwe Taken-voorwaarden** `Zekeringbewaking is actief` (`grid_dlb_active`)
  en `Noodafschakeling is actief` (`grid_emergency_active`). Gebruikers kunnen
  per stekker of voor de warmtepomp een taak maken die alleen bij DLB of alleen
  bij de noodgrens ingrijpt; de bestaande voorwaarden voor fasestroom en
  zekeringruimte blijven bruikbaar. De bestaande trigger `dlb_active` blijft
  voor gebeurtenistaken.
- **Warmtepomp-node werkt alleen bij een schakelbare warmtepomp.** De bestaande
  node `Warmtepomp aan / uit` (`hp_set_on`) is nu capability-bewust: hij wordt
  alleen aangeboden en uitgevoerd als de warmtepomp `SET_ON_OFF` ondersteunt.
  Een uit-taak herstelt de warmtepomp naar aan, een aan-taak naar de vorige
  stand; dezelfde hold-administratie en verificatie als voor stekkers worden
  gebruikt. Voor de alleen-lezen Sparrow blijft de node onbeschikbaar.
- **P1-meter is leidend voor netstroom.** De HomeWizard P1 krijgt voorrang
  boven de Deye-CT. De Deye-CT blijft als fallback en controle: ontbreekt de
  P1 of is die verouderd, dan neemt HEMS de Deye-CT; meet een andere verse
  meter meer dan 2 A hoger, dan wordt die conservatieve waarde gebruikt en
  volgt een waarschuwing. Bij ontbrekende/verouderde metingen wacht de
  beveiliging en waarschuwt zij.
- **Deye Modbus-leesfouten zijn beter bestand tegen losse time-outs.** Het
  Modbus TCP-transport herhaalt een mislukte leesactie één keer voordat de
  adapter als offline wordt gemarkeerd. Dit voorkomt dat één time-out de
  batterijregeling en Remote Mode onnodig laat wegvallen.

### Opgelost

- **Batterij-hoofdruimteregeling onderdrukt de EV-verlaging niet meer bij een
  blokkade.** `_guard_battery_headroom()` geeft alleen nog `true` terug als de
  batterijopdracht daadwerkelijk is aanvaard. Voorheen werden de
  EV-verlagingen van de veiligheidslaag in dezelfde tik onderdrukt wanneer
  safety de batterijopdracht blokkeerde.
- **Taken mogen tijdens een noodfase stekkers en de warmtepomp schakelen.**
  De eerdere blokkade waardoor `_apply_plug_holds()` tijdens
  `emergency_active` werd overgeslagen is verwijderd; juist dan moet een
  gebruikersTaak kunnen ingrijpen.
- **Fasevolgorde P1 versus Deye-CT** is onderzocht: de totalen komen overeen,
  maar de fasevolgorde is geroteerd. De P1 is daarom leidend; de Deye-CT blijft
  fallback. Documentatie is bijgewerkt.

### Tests

- Nieuwe tests voor DLB/nood zonder stekker- of warmtepompcommando's, P1-selectie
  met fallback en kruiscontrole, Deye-retry, de nieuwe Taken-voorwaarden,
  warmtepomp-hold/herstel, noodtaak tijdens `emergency_active` en de
  hoofdruimteregeling bij een geblokkeerde opdracht.

## [1.170.0] — 2026-12-19

### Opgelost

- **Laadmoment-taak fladdert niet meer.** `Laadmoment actief` houdt een
  eenmaal actieve voorwaarde nog 2 minuten vast wanneer de meting kort
  wegvalt. Korte dips in batterijvermogen of EV-status veroorzaakten eerder
  tientallen afwisselende uit/aan-opdrachten voor dezelfde stekker terwijl EV
  én accu nog laadden. Onbekende metingen blokkeren binnen die grace-periode
  en vervallen daarna alsnog; de kaartbeschrijving in de editor noemt de
  termijn.
- **Vastgehouden stekkers worden betrouwbaar hersteld.** De taakruntime
  controleert na een schakelopdracht de werkelijke schakelaarstand, herhaalt
  een niet-bevestigde opdracht met backoff en logt een waarschuwing als dat
  blijft mislukken. De vastgehouden stand en het hersteldoel worden in
  `plug_holds.json` bewaard, zodat een herstart of configuratiewijziging de
  stekker alsnog herstelt. Een uit-taak herstelt naar **aan**; een aan-taak
  herstelt naar de stand van vóór de taak. Dit voorkomt dat een verloren
  HA/Tuya-schakelopdracht de Quooker de hele dag uit laat staan.
- **HA-metingen zijn weer te koppelen.** De automatische mapping van de
  universele Home Assistant-adapter herkent nu eenheid/device_class en
  Nederlandse én Engelse naamhints (`vermogen`, `energie`, `verbruik`,
  `teruglever`, enzovoort), met een terugval op de eerste sensor van het
  juiste type. In de wizard kunnen gebruikers de entiteiten voor
  vermogensmeting, energiemeting en schakelaar (en voor energiemeters
  import/export) **handmatig selecteren en corrigeren**. Bij een bestaande
  adapter met één asset haalt **Wijzig setup** de entiteiten automatisch op en
  toont de keuzelijsten; de gekozen mapping wordt naar het asset doorgezet.
  Zo kunnen ook bestaande stekkers met alleen een schakelaar worden hersteld
  zonder ze opnieuw toe te voegen.

## [1.169.0] — 2026-12-16

### Toegevoegd

- **Energiehuis-overzicht** op de Overzicht-tab, tussen het uurplan en het
  grootboek. De kaart vult de beschikbare breedte met de goedgekeurde scene:
  de aangeleverde huis-, PV-, accu-, laadpaal- en warmtepompafbeeldingen,
  orthogonale gloeiende leidingen langs dak, muren, vloer en plint, en de
  HEMS-box als knooppunt. Alleen geconfigureerde onderdelen verschijnen.
- **Tekstwolken en apparatenpaneel**: elke component heeft een wolk met
  actueel vermogen, dagtotaal en een lokaal ingebed Lucide-icoon (ISC; licentie
  meegeleverd in `web/static/energy-house/`). Het paneel is HTML/CSS met twee
  kolommen en 3/4/5 rijen voor 0–6/7–8/9–10 individuele apparaten; boven tien
  blijven de eerste tien zichtbaar met een `+N meer`-badge. De restpost
  **Overige apparaten** is het huisverbruik na aftrek van EV, warmtepomp en
  direct gemeten slimme stekkers en krijgt een **geschat**-label zodra
  metingen ontbreken.
- **`GET /api/energy-house`**: read-only combinatie van de live
  `HouseState` met de dagtotalen en toerekeningen t/m het laatste afgeronde
  kwartier. De kaart toont de cutoff (`Live · Dagtotalen t/m HH:MM`), pollt
  elke 2 seconden zolang Overzicht zichtbaar is en valt op smalle schermen
  terug op een compacte lijstweergave. Geen hardware-schrijfacties en geen
  wijzigingen aan de veiligheidslaag.
- Slimme stekkers zonder gekoppelde vermogens- of energiemeting tonen
  **geen meting** in plaats van een kunstmatige 0 W; hun verbruik valt in de
  geschatte restpost. Blijft de meter- of dagdata ontbreken, dan toont de
  kaart `—`.

## [1.168.0] — 2026-12-16

### Opgelost

- **Kalibratiedag houdt de accu niet meer de hele dag op 100 %.** Het
  kalibratiedoel is tijdgebonden (einde van de goedkoopste laadkwartieren plus
  `calibration_hold_h`) in plaats van op het einde van de horizon, zodat het
  plan niet meer naar 100 % teruglaadt en de accu na de hold wordt vrijgegeven.
  Na de hold ontlaadt de planner het surplus boven `battery.max_soc_pct` weer
  actief (bijv. 100 % → 90 %) in plaats van die SOC stilzwijgend weg te
  clammen.
- **Geen valse "SoC boven maximum"-meldingen meer** tijdens de kalibratie: de
  planvalidatie gebruikt het effectieve plafond (100 %) op de kalibratiedag.

## [1.167.0] — 2026-12-16

### Opgelost

- **LFP-kalibratie laadt nu echt door naar 100 %.** De kalibratie verhoogde
  alleen het planner-plafond, niet de SOC-grens van de Deye zelf. Het
  effectieve plafond (`max_soc_pct`) wordt nu via de command-payload aan de
  Deye-controller doorgegeven, zodat tijdens een kalibratiedag ook het
  hardware-register (1110) en de interne laadstop op 100 % staan in plaats van
  op de normale 90 %.

## [1.166.0] — 2026-12-15

### Opgelost

- **Configuratie-migratie voor `calibration_day`.** Bestaande configuraties met
  de oude `battery.calibration_mode`/`calibration_day_of_week` (1.164.0) worden
  bij het laden automatisch omgezet naar `battery.calibration_day`; een
  handmatige dag blijft behouden. Dit voorkomt dat de app crasht bij het
  opstarten na de update naar 1.165.0.

## [1.165.0] — 2026-12-15

### Gewijzigd

- **Kalibratiedag vereenvoudigd.** In plaats van twee keuzemenu's (automatisch/
  vaste dag én een dag) is het nu één lijst: `battery.calibration_day` met
  "Automatisch (goedkoopste dag)" of een vaste dag (maandag–zondag).

## [1.164.0] — 2026-12-15

### Toegevoegd

- **Periodieke LFP-kalibratie (top-balancing).** `battery.calibration_*` laat de
  accu periodiek (standaard elke 30 dagen) naar 100% laden en daar ±2 uur
  vasthouden, zodat het BMS zijn SOC-ijking herstelt en de cellen balanceert.
  De dagkeuze is `auto` (de statistisch goedkoopste weekdag uit de
  prijshistorie van de laatste 4 weken) of `manual` (vaste weekdag). Het
  `max_soc_pct` wordt die dag tijdelijk naar 100% gebracht en de voltooiing
  wordt persistent bijgehouden.
- **Batterijtemperatuur-bewaking.** De al uitgelezen accutemperatuur geeft nu
  waarschuwingen (koud/warm) en blokkeert laden buiten het veilige bereik
  (standaard < 0 °C en ≥ 50 °C), via `battery.temp_*`.
- **Extra Deye-modbus-uitlezing.** De LV/HV-profielen lezen nu ook de
  batterij-energietellers (laad/ontlaad vandaag en totaal, registers 514–517)
  en de BMS-temperatuur (register 217), zichtbaar in de adapter-diagnostics.
  (De afgeleide cyclusteller/capaciteitsmeting volgt na verificatie van deze
  registers op de hardware.)

## [1.163.0] — 2026-12-15

### Gewijzigd

- **Zelfconsumptie-modus overgedragen aan de omvormer.** In `self_consumption`
  houdt de HEMS zich nu vrijwel volledig afzijdig: de accu staat per kwartier
  op `self_consumption` (de lokale CT-loop van de omvormer regelt eigen
  verbruik), in plaats van dat de HEMS de accu met 0 W-`hold`s blokkeert. De
  enige uitzondering is het geplande **netladen**: wanneer de voorspelde
  zonnestroom de vraag niet dekt, laadt de HEMS de accu bij op de goedkoopste
  toegestane momenten (≤ `max_charge_price_eur_kwh`). De accu ontlaadt niet
  meer via HEMS-setpoints; het dynamische laaddoel is in deze modus altijd
  actief (de aparte toggle vervalt binnen zelfconsumptie). EV en warmtepomp
  blijven gewoon gepland en zijn via taken te beperken.

### Toegevoegd

- **Eenmalige Deye-herinnering:** zolang `battery.deye_self_consumption_ack`
  niet is bevestigd, toont de status een waarschuwing om de Deye-omvormer in
  het omvormermenu op zelfconsumptie te zetten, zodat dat de veilige fallback
  is wanneer de HEMS (Remote Mode) niet aanstuurt. Te bevestigen onder
  Instellingen → Accu.

## [1.162.0] — 2026-12-15

### Gewijzigd

- **Takenfunctie staat nu standaard aan.** Nieuwe installaties krijgen
  `features.tasks` op `true`; bestaande installaties met een expliciete
  `features.tasks`-waarde behouden hun keuze. De planner en de veiligheidslaag
  blijven leidend (taken hebben autoriteit 60, veiligheid 90), dus een taak kan
  de noodafschakeling of DLB nooit overrulen.

## [1.161.0] — 2026-12-15

### Toegevoegd

- **Twee nieuwe takenkaarten** (functie `features.tasks`):
  - voorwaarde **"Laadmoment actief"** (`charging_active`) met de keuze
    EV / Accu / EV of accu / EV én accu (onbekend blokkeert);
  - aangehouden actie **"Houd apparaat uit of aan"** (`plug_hold`): zolang de
    taak geldt blijft een slimme stekker in de gekozen stand, en zodra de
    voorwaarde vervalt gaat hij automatisch terug.
  Hiermee kan iemand bijvoorbeeld de Quooker uitschakelen terwijl EV én accu
  tegelijk laden, en hem daarna vanzelf weer laten inschakelen.

## [1.160.0] — 2026-12-14

### Gewijzigd

- **Veiligheidscommando's wachten nooit meer op de schrijfthrottle.** De
  noodafschakeling en het gefaseerde herstel konden tot 30 s worden opgehouden
  door een planner-write naar dezelfde asset; alle `ControlSource.SAFETY`-
  commando's omzeilen de gate nu.
- **Dode band op de DLB-activering.** De DLB grijpt pas in boven de grens plus
  0,5 A (bijvoorbeeld 26,5 A bij een grens van 26 A), zodat meetruis rond de
  grens geen pendelgedrag geeft. Het herstel blijft ongewijzigd onder grens − 2 A.
- **Noodteller reset na herstel.** Na een voltooid herstel begint een volgende
  noodsituatie weer met de basiswachttijd in plaats van de verdubbelde
  backoff-wachttijd.

### Toegevoegd

- **Aansluitfase in de apparaatwizard.** Bij het toevoegen van een warmtepomp,
  slimme stekker, EV-lader of batterij vraagt de wizard of het apparaat 3-fase
  of 1-fase (L1/L2/L3) is aangesloten. De fase wordt op het asset opgeslagen
  (en bij een EV op `ev.phase`), zodat de hoofdruimtebewaking en de DLB per
  fase kunnen sturen en de rest van het huis ongemoeid laten.

## [1.159.0] — 2026-12-14

### Gewijzigd

- **Accu-energie telt nu als vermeden kosten.** In de grootboektoerekening
  krijgt een apparaat dat accu-energie verbruikt de inkoopprijs toegerekend
  die het net op dat moment zou hebben gekost — niet langer een vaste 2 ct/kWh.
  Laden 's nachts en gebruiken tijdens een duur moment levert zo een eerlijk
  beeld per apparaat én een zichtbaar accu-voordeel.
- **Nieuw systeemsaldo in de kostenweergave.** Het verschil tussen de
  toerekening en de meterrekening (accu-inkoop, round-tripverliezen en het
  accu-voordeel) wordt als "Systeem & accu" getoond in de samenvatting, de
  controlekaart, de categoriebalken en het dagdetail. Alles sluit nu op de
  meter aan.
- **EV-declaratie gebruikt de werkelijke inkoopprijs.** De integrale kostprijs
  van een laadsessie rekent accu-energie tegen de gemiddelde inkoopprijs van de
  accu-inhoud (netlading 's nachts, PV-lading tegen 0). Vóór de inkoopprijs-
  registratie vervalt de waarde conservatief naar de actuele importprijs.
- **Opgeruimd:** `ledger.battery_marginal_cost_eur_kwh` en het nergens
  toegepaste `ledger.energy_tax_refund_export` zijn uit de configuratie
  verwijderd. Bestaande configuraties blijven laden; de velden worden één keer
  gelogd en genegeerd. Historische intervallen worden niet herrekend.

## [1.158.0] — 2026-12-14

### Verwijderd

- **De piekboete is uit de planner verwijderd** (`optimizer.peak_penalty_eur_kw`).
  De zekeringgrens zit al hard in de MILP en de DLB bewaakt de aansluiting;
  een zachte piekboete vervormde zonder capaciteitstarief alleen de
  kostenoptimalisatie: de accu smeerde het laden uit om de piek laag te houden
  en liet daardoor geld liggen. Het instellingsveld is ook uit de webinterface
  verwijderd. Bestaande configuraties blijven laden; een aanwezige waarde wordt
  één keer gelogd en daarna genegeerd.

## [1.157.0] — 2026-12-14

### Gewijzigd

- **Kostenminimalisatie laadt nu ook op deellast.** De full-powerboete
  (`optimizer.full_power_penalty_eur_kwh`) gold voor álle acculading en maakte
  laden onder het maximale laadvermogen economisch onmogelijk: in de winter
  werd PV-overschot geëxporteerd en de avondpiek uit het net gedekt. De boete
  geldt nu alleen nog voor de EV; de accu laadt altijd op het economisch
  optimale vermogen.
- **Stabielere plannen binnen vlakke prijsplateaus.** Een minuscule
  deterministische tie-break in de MILP-doelfunctie laat de accu zo vroeg
  mogelijk laden en zo laat mogelijk ontladen wanneer de prijs gelijk blijft.
  Voorheen koos de solver elke run andere kwartieren en versprong het plan in
  de UI.

### Toegevoegd

- **PV-persistence-fallback.** Zonder forecast of geleerd PV-profiel gebruikt
  de planner de gemeten PV-vorm van gisteren voor toekomstige kwartieren in
  plaats van 0 W. Het plan wordt daarmee realistischer en stabieler;
  ontbrekende of foutieve data valt terug op 0 W.

## [1.156.0] — 2026-12-14

### Toegevoegd

- **Slimme apparaten** hebben een eigen tab onder Instellingen → Apparaten.
  Slimme stekkers en energiemonitoren worden daar toegevoegd en beheerd; de
  toevoegknop en configuratiekaarten zijn uit Koppelingen verwijderd.
- De **Apparaten**-knop in de hoofdnavigatie is een dropdown met **Laadpaal** en
  **Warmtepomp**. De aparte subnavigatie op de apparatenpagina is vervallen.

### Gewijzigd

- De **Weheat-wizard** meldt expliciet dat Weheat alleen via Home Assistant
  werkt. Als de gedeelde HA-URL en het token onder Koppelingen al zijn
  ingevuld, worden de credentialvelden overgeslagen en haalt de wizard
  automatisch alleen Weheat-apparaten op.

### Opgelost

- **ERE/Joulo Test & ververs** sluit de wizard niet meer. De configuratie wordt
  opgeslagen, de wizard blijft open en de ERE-status wordt direct opgehaald.

## [1.155.0] — 2026-12-14

### Opgelost

- **Configuratiewizards verschenen niet als pop-up.** De CSS verborg elke
  `.wizard` met `display:none`, terwijl de JavaScript alleen de klasse `hidden`
  omschakelde. Daardoor bleef ook de wizard van Accu/omvormer toevoegen
  onzichtbaar.
- **Alle wizards gebruiken nu één gedeelde modal:** apparaat toevoegen en
  wijzigen, auto toevoegen en wijzigen, prijsbron/contract, laadvergoeding en
  ERE. Sluiten kan met de sluitknop, een klik op de achtergrond of Escape.

### Gewijzigd

- De wizardvelden blijven binnen `#configForm`, zodat `collectConfig()` alle
  tarief-, vergoedings- en ERE-velden blijft meenemen.
- De apparaattabbladen tonen geen inline wizard meer; de wizard opent boven de
  actieve tab.

### Documentatie

- README en PLUGINS beschrijven dat de configuratiewizard als pop-up opent.

## [1.154.0] — 2026-12-13

### Toegevoegd

- **Huidige setup-kaarten voor apparaten.** Een geconfigureerde netmeter, accu,
  hybride omvormer, PV-omvormer, laadpaal, warmtepomp of slimme stekker toont
  in zijn eigen Instellingen-tab een compacte kaart met **Wijzig setup**,
  **Diagnose** en **Verwijderen**.
- **Apparaten toevoegen vanuit hun eigen tab:** Netmeter onder Net &
  beveiliging, accu/omvormer onder Batterij, PV onder Batterij, laadpaal onder
  Laadpaal, warmtepomp onder Warmtepomp en slimme stekkers onder Koppelingen.
  De wizard opent direct in die tab.
- **Auto's gebruiken dezelfde setup-kaart** met de actieve auto, het
  laadschema en **Wijzig setup**.

### Gewijzigd

- **De Instellingen-tab Apparaten & adapters is vervallen.** Elk apparaat
  configureer je in de bijbehorende tab. Algemene adapters, discovery en
  diagnostiek staan ingeklapt onder **Koppelingen → Gevorderd**.
- De Instellingen-pagina telt nu tien tabs in plaats van elf.
- De losse apparaatkaarten met technische adaptergegevens zijn vervangen door
  dezelfde setup-kaartstijl als Energie & tarieven.

### Documentatie

- README, PLUGINS, INSTALL_HA_APP, HA_ENTITY, ZIGBEE2MQTT en de plugin-README's
  verwijzen naar de nieuwe tabstructuur.

## [1.153.0] — 2026-12-13

### Documentatie

- **Documentatieset gecontroleerd en herschreven.** README, architectuur,
  configuratie, API, plugins, taken, bedrijfsvoering en de Home Assistant-/
  hardwarepagina's beschrijven nu de werkelijke code en de actuele gebruikers-
  interface.
- **`docs/STATUS.md` toegevoegd** met de canonieke status, bewuste beperkingen,
  experimentele koppelingen en de functies die nog niet af zijn.
- **API-referentie aangevuld** met alle ontbrekende routes, de juiste
  auth- en foutcodes, API v1, de Deye-testacties en de WebSocket-beperking.
- **Installatie- en configuratiedocumentatie gecorrigeerd:** GHCR-image in
  plaats van een lokale build, de vijf echte App-opties, de actuele
  instellingenstructuur, live adapterreload en de nog actieve DLB-velden.
- **Architectuur en planner verduidelijkt:** DLB-drempels, dead-man versus
  watchdog, `grid.plan_limit_a`, de voorwaarde voor local CT, de
  heuristische fallback en de forecaststatus.
- **Plugin- en hardwarestatus geüniformeerd.** Deye en Marstek hebben een eigen
  actuele pagina; Solis, Zigbee2MQTT, MQTT-export en de HA-entiteitpicker zijn
  expliciet als niet-gevalideerd gelabeld.
- **Taken-documentatie bijgewerkt:** `run_without_planner`, `cooldown_s`, de
  ontbrekende importdialoog, het ontbrekende meldingenpaneel en de reikwijdte
  van de circuit breaker.
- **AGENTS.md bijgewerkt:** de HA-adapterregel en de repositorykaart zijn in
  lijn gebracht met de pluginarchitectuur; de planstatus staat op 1.153.0.

### Verwijderd

- Historische en dubbele documenten die als actueel werden gepresenteerd:
  de control-plane-roadmap, de losse beta-/branch-/rolloutverslagen, de oude
  Deye- en Marstek-implementatieplannen en de losse control-plane-fasedocumenten.
- De verouderde architectuurafbeelding en niet-gebruikte screenshots.
- De dubbele nummering van de product-ADR's; deze staan nu als ADR-006 en
  ADR-007 in `docs/adr/`.

### Gewijzigd

- Versie opgehoogd naar **1.153.0**.
- Geen functionele codewijzigingen; de WebSocket-authenticatie is als
  bekend aandachtspunt gedocumenteerd en vraagt een aparte codefix.

## [1.152.0] — 2026-12-13

### Toegevoegd

- **Drie planner-modi** in plaats van acht presets: kostenminimalisatie,
  zelfconsumptie en de nieuwe stand **uit**. Zie
  `docs/adr/ADR-005-drie-plannermodi.md`.
- **Modus Uit**: geen plan en geen automatische sturing. De accu wordt aan de
  omvormer overgedragen (local CT, of 0 W als de adapter die modus niet kent),
  een slimme EV-sessie stopt, SG-Ready gaat naar normaal en curtailment wordt
  opgeheven. Veiligheidslus, DLB, dead-man en grootboek blijven werken.
- **`run_without_planner` per taak**: taken doen niets zolang de planner uit
  staat, tenzij de gebruiker dat per automatisering aanzet.
- **Vergelijking met geen slimme sturing**: beide modi plus een solver-vrije
  nulmeting op dezelfde historie.

### Gewijzigd

- **Zelfconsumptie** vervangt "Eigen zon" en "Zelfvoorzienend": exportboete van
  ten minste 2 ct/kWh, nooit accu-export en per kwartier local-CT/hold/setpoint
  uit `battery_policy`. De kunstmatige importboete van 1 EUR/kWh is vervallen.
- De strategiekeuze in de UI en Instellingen heeft drie opties met dezelfde
  labels; de plan-kop toont "Planner uit" in plaats van een solverregel.
- `/api/plan/presets` levert drie regels met `key`/`label`; `/api/plan` geeft
  `plan: null` en `/api/plan/run` `ok: false` zolang de planner uit staat.
- `StrategyProfile` is versmald tot de knoppen die de twee resterende modi
  gebruiken.

### Verwijderd

- De vijf niet-afgemaakte modi `peak_guard`, `comfort`, `backup`,
  `battery_health` en `max_power_arbitrage`, inclusief hun profielen en de
  bijbehorende MILP- en heuristiektakken. Wat later terugkomt en onder welke
  voorwaarden staat in ADR-005.

### Opgelost

- Bestaande configuraties met een verwijderde strategie migreren bij het laden;
  een `config.json` met UTF-8 BOM wordt niet meer stil door de
  standaardwaarden vervangen.
- Historische plannen met een vervallen strategie laten de Plan-pagina en de
  model-health niet meer falen.
- Als de overdracht van de accu aan de omvormer bij "uit" mislukt, valt de
  runtime terug op een expliciete 0 W in plaats van een oud setpoint te laten
  staan.
- De image-workflow bouwt nu op elke `beta/**`-branch, zodat een bèta-add-on
  die een branch volgt ook echt een image heeft.

De losse bètastappen staan in de entry 1.152.0-beta.1 hieronder.

## [1.152.0-beta.1] — 2026-12-13

### Toegevoegd

- **Modus Uit**: de planner kan volledig uit. Er wordt geen plan berekend en
  niets automatisch gestuurd; de veiligheidslus, DLB, dead-man en het grootboek
  blijven werken. Bij de overgang krijgt de accu één eindopdracht (local CT bij
  Deye/Solis, anders een hold van 0 W), stopt een lopende slimme EV-sessie, gaat
  SG-Ready naar normaal en wordt curtailment opgeheven. Ook bij een koude start
  met Uit gebeurt dat, zodat een oud setpoint niet blijft hangen.
- **`run_without_planner` per taak**: standaard doen taken niets zolang de
  planner uit staat. Met deze schakelaar in de taak-inspector blijven
  gebeurtenissen en aangehouden accu- en warmtepompacties werken, via een
  planloos pad met dezelfde commandogate, control-plane-prioriteit en audit.
- De vergelijking toont naast beide planner-modi een solver-vrije nulmeting
  **Geen slimme sturing**: een local-CT-simulatie op dezelfde historie, zodat
  zichtbaar is wat plannen oplevert.

### Gewijzigd

- **Zelfconsumptie** vervangt "Eigen zon" en "Zelfvoorzienend": exportboete van
  ten minste 2 ct/kWh, nooit accu-export en per kwartier local-CT/hold/setpoint
  uit `battery_policy`. De kunstmatige importboete van 1 EUR/kWh is vervallen,
  zodat de echte kwartierprijzen weer leidend zijn.
- De strategiekeuze in de UI en Instellingen heeft nog drie opties en dezelfde
  labels; de plan-kop toont "Planner uit" in plaats van een solverregel.
- `POST /api/plan/run` geeft met de planner uit `ok: false` en
  `message: "Planner staat uit."`; `/api/plan` levert `plan: null`.
- `GET /api/plan/presets` levert drie regels met `key`/`label` in plaats van de
  acht strategieën met `strategy`.
- `StrategyProfile` is versmald tot de knoppen die de twee resterende modi
  gebruiken; `import_price_factor`, `export_price_factor`, `economy_weight`,
  `thermal_hard`, `terminal_soc_mode`, `reserve_floor_pct`,
  `degradation_multiplier` en `max_power_blocks` zijn verwijderd.

### Verwijderd

- De vijf niet-afgemaakte planner-modi `peak_guard`, `comfort`, `backup`,
  `battery_health` en `max_power_arbitrage`, inclusief hun profielen, de
  bijbehorende takken in de MILP en heuristiek en hun tests. Zie
  `docs/adr/ADR-005-drie-plannermodi.md` voor wat later terugkomt en onder welke
  voorwaarden.

### Opgelost

- Een bestaande `config.json` met een verwijderde strategie laat de app niet
  meer stuklopen: bij het laden wordt de waarde gemapt (`max_self_consumption`
  en `self_sufficiency` naar `self_consumption`, de rest naar
  `cost_minimization`) en één keer gelogd.
- Een strategiewissel via Instellingen (`PUT /api/config`) voert dezelfde
  overgang uit als de keuze op de planpagina (`PUT /api/strategy`).
- De dead-man blijft in leven als de planner uit staat; anders zou de watchdog
  na de time-out onterecht alle assets passief zetten.

## [1.151.0-beta.5] — 2026-12-13

### Gewijzigd

- **Apparaatconfiguratie verplaatst**: algemene apparaten (P1-meter, slimme
  stekkers, overige adapters) staan nu onder **Instellingen → Apparaten &
  adapters** in plaats van onder Algemeen.
- **Warmtepomp via Home Assistant** verschijnt nu in **Instellingen →
  Warmtepomp**, inclusief de gekoppelde assetnaam en een knop **Bekijk live**
  naar de warmtepompweergave. Adapters worden ingedeeld op basis van hun
  werkelijke assets (warmtepomp, laadpaal, batterij, PV), niet meer op basis
  van het adaptertype.

## [1.151.0-beta.4] — 2026-12-13

### Toegevoegd

- **Grootboek verrekent de opbrengst van de laadpaal**: E-Flux-laadvergoeding
  en een schatting van ERE worden in de samenvatting, het netto KPI en de
  categorieverdeling meegenomen. De netto regel toont de meterkosten minus
  EV-opbrengst.

## [1.151.0-beta.3] — 2026-12-13

### Gewijzigd

- **Laadpaal- en warmtepomp-pagina's opnieuw vormgegeven** in dezelfde stijl
  als Instellingen en Grootboek: hero-kaarten met live status, duidelijke
  laadmodi, samenvattingen in de rail en technische details ingeklapt.
- Warmtepompgrafiek in plan-stijl: warmte boven, elektriciteit onder en een
  COP-lijn, met tooltip.
- Sessieoverzicht en sessiedetail van de laadpaal krijgen dezelfde kaart- en
  tabelopmaak.
- **Grootboek verrekent EV-opbrengst**: laadvergoeding (E-Flux) en een schatting
  van ERE worden in de samenvatting, het netto KPI en de categorieverdeling
  meegenomen; de netto regel toont de meterkosten minus EV-opbrengst.

### Opgelost

- Grootboek-energiegrafiek: verbruik/bestemming staat nu boven en bronnen
  (net, zon, accu) onder, zodat een warmtepomp niet als teruglevering lijkt.
  De legenda-kleuren komen exact overeen met de balkkleuren.

## [1.151.0-beta.2] — 2026-12-13

### Gewijzigd

- **Grootboek opnieuw vormgegeven**: een boekingenlijst per kwartier met tijd,
  omschrijving, tegenpartij, richting, energie, kosten en status, met filters
  op apparaat en zoekveld. De periodekeuze blijft gelijk.
- Nieuwe samenvattingskaart per periode met afname, teruglevering, vaste kosten
  en netto; een categorieverdeling en een controlekaart met datakwaliteit en
  toerekening versus meter.
- **Energieverloop in de stijl van de plan-grafiek**: gestapelde balken met
  bronnen boven (net, zon, accu) en verbruik/teruglevering onder (huis, EV,
  warmtepomp, accu laden, teruglevering), prijsachtergrond, prijs- en
  SoC-lijn, legenda-toggles en tooltip.
- Export CSV van de boekingen.

## [1.151.0-beta.1] — 2026-12-13

### Gewijzigd

- **Instellingen opnieuw ingedeeld en vormgegeven**: elf tabs in drie
  groepen, kaarten met duidelijke labels, ingeklapte "Gevorderd"-secties,
  sticky opslaanbalk, dirty-indicator per tab, undo en een waarschuwing bij
  het verlaten met niet-opgeslagen wijzigingen. De indeling is responsief voor
  mobiel gebruik.
- **Hoofdnavigatie gegroepeerd**: Overzicht, Energie (Plan/Grootboek),
  Apparaten en Beheer (Taken/Systeem/Instellingen) met dropdowns. Instellingen
  is daarnaast altijd bereikbaar via een tandwielknop naast Vernieuwen; op
  mobiel blijven alle groepen in één rij zichtbaar.
- Uitleg-pagina verwijderd; de uitleg staat nu in de relevante schermen en
  documentatie.
- `grid.connection` en `optimizer.dry_run` zijn uit de UI verwijderd;
  `grid.connection` wordt afgeleid uit fasen en zekering, dry-run blijft alleen
  voor ontwikkelaars beschikbaar.

### Opgelost

- De Instellingen-pagina houdt de configuratie en de Apparaten-pagina
  (uitlezen/besturen) gescheiden; de gegroepeerde menubalk voorkomt dat
  pagina's buiten beeld raken op smalle schermen.

## [1.150.0] — 2026-12-13

### Toegevoegd

- **EV-aansturing volledig herschreven** naar één controller met vijf modi
  (Uit, PV, PV+min, Slim, Snel), EVCC-achtige PV-hysterese, slimme
  planner-laadblokken en optionele gefaseerde fasewissel.
- **Beveiliging op curvebasis**: instelbare B/C/D/gG-karakteristiek,
  meterkasttemperatuur, planlimiet, DLB-drempel, noodafschakeling en
  herstelinstellingen, met thermisch geheugen.
- **Gefaseerd herstel** na noodafschakeling: eerst warmtepomp en slimme
  stekkers, dan EV op minimumstroom met ramp, daarna de batterij.
- **Full-power-laadblokken** (`optimizer.prefer_full_power`) voor EV en
  netgeladen batterij, uit main behouden.
- **Prebuilt HA App-images**: GitHub Actions bouwt multi-arch images op GHCR;
  Supervisor pullt bij updates in plaats van lokaal te bouwen.

### Gewijzigd

- Planner plant standaard tot 24 A per fase (3×25 A); de oude
  `safety_margin_a` beïnvloedt de planning niet meer.
- EV-fasewisselen staat standaard uit (`ev.switch_phases`); aanzetten kan via
  de laadpagina.
- De status pollt elke seconde; live-updates overschrijven geen invoervelden.
- De DLB gebruikt curve en thermisch budget in plaats van één vaste drempel.

### Opgelost

- Slim laden startte niet als de laadpaal op autorisatie wachtte.
- Moduswissels konden de laadsessie onnodig onderbreken door fasewissels.
- De Docker-buildcache op de HA-machine kon de schijf vullen.

### Compatibiliteit

- Bestaande configuraties en databases blijven bruikbaar; nieuwe velden
  krijgen defaults.
- Vervallen velden (waaronder de oude DLB-instellingen en `horizon_h`) worden
  genegeerd; de full-power-velden worden ondersteund.

## [1.146.0-beta.28] — 2026-12-13

### Gewijzigd

- **De Home Assistant App wordt nu als kant-en-klare multi-arch image
  gepubliceerd** (`ghcr.io/boronz/kd-energy-control-addon`, tag = App-versie).
  GitHub Actions bouwt amd64 en aarch64 bij elke push naar `main` of
  `beta/tasks`; Supervisor pulled de image bij een update in plaats van lokaal
  te bouwen. Updates zijn daardoor veel sneller en er groeit geen
  Docker-buildcache meer op de HA-machine.
- Lokaal stagen blijft mogelijk: `scripts/stage_ha_app.sh` verwijdert de
  `image:`-regel, zodat Supervisor voor lokale ontwikkeling uit de Dockerfile
  bouwt.
- `ha-app/README.md` en de hoofd-README beschrijven de nieuwe installatie- en
  updatestroom.

## [1.146.0-beta.27] — 2026-12-13

### Gewijzigd

- **Instellingen → Algemeen & net** toont de nieuwe beveiligingsvelden:
  planlimiet, curve (B/C/D/gG), meterkasttemperatuur, DLB-start,
  noodafschakeldrempel en alle herstelinstellingen. De vervallen velden
  (veiligheidsmarge en de oude DLB-wachttijden) zijn uit de UI verwijderd.
- **Veiligheidslus-paneel** toont nu de DLB-start, de noodafschakeldrempel en
  de stand van de beveiliging (inactief, DLB actief, noodafschakeling met
  herstelfase). De badge in de topbar toont "noodafschakeling" bij een
  noodrem.
- API-test toegevoegd voor het opslaan van de nieuwe net-/beveiligingsvelden.

## [1.146.0-beta.26] — 2026-12-13

### Gewijzigd

- **DLB op de gemeten fasecurrent met twee drempels**:
  `safety.dlb_start_a` (standaard `fuse_a + 0,5 A` = 25,5 A) laat de DLB
  bijsturen; `safety.emergency_cutoff_a` (standaard `fuse_a + 2 A` = 27 A)
  schakelt alle aanstuurbare verbruikers naar 0. De thermische curve en
  `ambient_c` bepalen wanneer een meting als urgent geldt.
- **Noodafschakeling**: EV 0 A, slimme stekkers en warmtepomp uit, accu-laden
  0 W. Een accu die ontlaadt/teruglevert blijft ongemoeid.
- **Gefaseerd herstel** in de volgorde die de gebruiker wil: eerst warmtepomp
  en slimme stekkers, daarna de EV op minimumstroom en vervolgens met
  +1 A per 5 s omhoog, en pas daarna de batterij. De wachttijd verdubbelt na
  een nieuwe noodafschakeling (max. 5 min) om pendelen te voorkomen.
- Tijdens noodafschakeling/herstel pauzeren de normale EV-, plan- en
  batterijbesturing; daarna wordt het plan opnieuw toegepast.
- Verouderde CT-metingen triggeren geen noodafschakeling en zetten het herstel
  tijdelijk stil.
- Oude DLB-velden (`dlb_overload_delay_s`, `dlb_emergency_extra_a`,
  `dlb_overload_max_s`, `dlb_recovery_s`) zijn vervallen.

## [1.146.0-beta.25] — 2026-12-13

### Gewijzigd

- **Planner plant nu standaard tot 24 A per fase** (`grid.plan_limit_a`,
  standaard `fuse_a - 1 A`) in plaats van tot `fuse_a - safety_margin_a`. De
  1 A buffer is bedoeld voor onvoorspelbare loads (quooker, wasmachine, oven).
  Bij 3×25 A plant de MPC dus tot 16,56 kW en 5,52 kW per fase.
- Nieuwe pure module `hems/core/protection.py` met de tijd-stroomcurves
  **B/C/D/gG** en thermische derating op basis van de meterkasttemperatuur
  (standaard **25 °C**). De curves zijn conservatieve IEC-benaderingen; de
  planner gebruikt de planlimiet, de DLB gaat dezelfde curves in de volgende
  stap gebruiken.
- Configuratie uitgebreid met `grid.plan_limit_a`, `grid.protection_curve` en
  `grid.ambient_c`; de oude `safety_margin_a` beïnvloedt de planning niet meer
  (blijft voor compatibiliteit en de huidige veiligheidslaag).
- Runtime-guards voor batterijlaadruimte en EV-terugschroeiing rekenen met
  dezelfde planlimiet, zodat plan en uitvoering consistent zijn.
- Tests toegevoegd voor de planlimiet, de curve-/deratingberekeningen en de
  koppeling naar de optimizer-parameters.

Volgende stap: de DLB op de curve laten werken (start 25,5 A, noodafschakeling
27 A, gefaseerd herstel met EV-ramp).

## [1.146.0-beta.24] — 2026-12-13

### Opgelost

- **Slim laden startte niet als de laadpaal op autorisatie wachtte.** De
  RAEDIAN valt na een 0 A-stop (bijvoorbeeld `smart` buiten een laadblok) terug
  naar de status `plugged_in_pending_auth`. De EV-policy stuurde in alle
  niet-`fast`-modi géén stroom in die toestand, waardoor de laadpaal nachtenlang
  in "wacht op autorisatie" bleef staan terwijl het plan wél laadblokken had
  (in de nacht van 12 op 13 december: status 1 van 19:21 tot 05:08, geen enkel
  EV-commando, terwijl elk plan 35 kWh inplande).
- Vanaf nu blijft de **modus leidend**: `smart` biedt de geplande stroom aan
  zodra er een laadblok is, `pv` bij voldoende overschot en `min_pv` altijd de
  minimumstroom — ook als de lader nog op autorisatie wacht. `fast` deed dit al.
  De statusregel toont dan `…; wacht op auto`.
- Regressietests toegevoegd voor de policy (auth + plan/min_pv/PV) en de
  controller (stroomaanbod bij een wachtende laadpaal).

## [1.146.0-beta.23] — 2026-12-12

### Gewijzigd

- **Live-updates elke seconde**: de status wordt elke seconde opgehaald en
  gerenderd. Zware data blijft op de oude cadans: prijzen/plan elke 60 s,
  kosten alleen op de kostenpagina, warmtepomp en taken elke 5 s. De poll
  pauzeert als het browsertabblad verborgen is en als er al een verzoek loopt.
- **Invoervelden blijven heel tijdens live-updates**: select- en
  checkboxwaarden worden niet overschreven zolang de gebruiker ze focus heeft,
  de keuzelijst van de actieve auto wordt niet meer elke seconde herbouwd, de
  waarschuwingslijst wordt niet vernieuwd terwijl er focus in zit en
  configuratievelden worden alleen gevuld als ze niet in bewerking zijn.
- Live data gaat nog via polling. De renderer is gescheiden van de
  formulierwaarden, zodat een latere overstap naar SSE/WebSocket alleen de
  transportlaag raakt (`loadStatus`-payload blijft gelijk).

## [1.146.0-beta.22] — 2026-12-12

### Gewijzigd

- **Fasewissel opnieuw opgebouwd naar EVCC-gedrag**: niet langer 0 A →
  wachten tot de auto stopt → 60 s settle, maar eerst terug naar de
  **minimumstroom**, dan direct de fase schrijven terwijl de laadsessie
  doorloopt. Daarna volgt 60 s **meet-guard** (gemeten fasen niet gebruiken,
  geen tweede wissel), maar het laden gaat gewoon door. Dit voorkomt de
  1–2 minuten onderbreking bij een moduswissel.
- Fasewisselen blijft standaard uit en is nu **zonder config-bestand aan te
  zetten**: selectievakje **"Automatisch 1↔3-fase wisselen"** op de
  laadpagina (API `PUT /api/ev/switch-phases`). Bij een niet-ondersteunde
  wissel volgt 10 minuten backoff en blijft HEMS op de huidige fase laden.
- **Opgeruimd**: ongebruikte EV-actuatorstate (startup-pending, switch-
  timestamp), de ongebruikte `EV_MODES`-export, `EvReason.ERROR`, de
  `running`-property van de policy en de oude pycache van de verwijderde
  `ev_control.py`.

## [1.146.0-beta.21] — 2026-12-12

### Opgelost

- Een **moduswissel onderbrak de laadsessie 1–2 minuten** doordat de controller
  automatisch van fase wisselde (0 A → wachten tot de auto stopt → fase schrijven
  → 60 s settle). De auto hoefde daarna niet opnieuw aangesloten te worden: bij
  terugschakelen naar Snel hervatte de sessie, maar de onderbreking was
  onnodig en verwarrend.
- **Fasewisselen staat nu standaard uit.** PV en PV+min gebruiken de
  geconfigureerde 1/3-fase; Slim en Snel herstellen de fase niet meer als
  `switch_phases` uit staat. Wie een auto/laadpaal heeft die fasewisselen
  zonder sessieverlies ondersteunt, kan `ev.switch_phases` op `true` zetten.
- Na een fasewissel wordt een nieuwe fasewens (bijvoorbeeld door een
  moduswissel tijdens de settle) eerst afgehandeld voordat de stroom weer
  aangaat; dat voorkomt een korte laadpiek op de oude fase.

## [1.146.0-beta.20] — 2026-12-12

### Gewijzigd

- **EV-aansturing volledig herschreven** naar één controller in
  `hems/runtime/ev/` met vier lagen: gedeelde types, een pure policy, een
  actuator met ramp/fasewissel en een controller die de hardware aanstuurt.
  Er is nog maar één plek die EV-stroom schrijft; `_apply_slot` schrijft geen
  EV-commando's meer en de oude `ev_control.py` is verwijderd.
- Vijf modi met duidelijke semantics: **Uit**, **PV** (alleen overschot, met
  enable-delay van 60 s en disable-delay van 180 s), **PV + min** (altijd
  minimaal de minimumstroom, net toegestaan), **Slim** (de planner bepaalt het
  laadblok en de stroom per kwartier) en **Snel** (maximaal beschikbaar; auto
  of externe partij bepaalt start/stop).
- **Fasewissel** zoals EVCC: automatisch in PV en PV+min, vast in Slim en
  Snel. Bij een wissel gaat de stroom naar 0, wacht HEMS tot de auto stopt
  (max. 30 s), schakelt de fase en houdt 60 s settle-tijd aan voordat de
  sessie weer op minimumstroom start.
- Start altijd op de minimumstroom en schaal daarna op; dode zone van 0,4 A
  tegen onnodige commando's. Taak-overrides (`ev_pause`,
  `ev_max_current_a`) en DLB worden op één plek toegepast.
- Nieuwe configuratievelden `enable_delay_s`, `disable_delay_s` en
  `switch_phases`; de UI toont in Slim het volgende laadblok en de modusknoppen
  staan in de volgorde Uit, PV, PV+min, Slim, Snel.
- Eén voertuigprofiel actief; de accu-steunknop blijft als expliciete override
  in Snel. De oude "extern slim"-voorspelling bestaat niet meer in de
  codebase; Snel is puur "maximaal beschikbaar".

## [1.146.0-beta.19] — 2026-12-12

### Opgelost

- De balken in de planbalkgrafiek werden gevuld met **kWh per kwartier**,
  terwijl de vaste as in **kW** staat. Daardoor leken een ontlading van 9 kW of
  een laadstroom van 5 kW maar een klein balkje (4× te laag). De balken rekenen
  nu per kwartier de gemiddelde **kW** uit; de hoogte komt overeen met de
  kwartierdetails en de tooltip toont ook kW in plaats van kWh.

## [1.146.0-beta.18] — 2026-12-12

### Gewijzigd

- De prijsniveau-gradient op de achtergrond van de planbalkgrafiek loopt nu
  **verticaal** (boven naar onder) in plaats van per kwartier over de tijdas:
  boven de kleur van "zeer duur", onder die van "zeer goedkoop", met de drie
  tussenliggende niveaus ertussenin. Zo blijft de achtergrond rustig en lees je
  de prijs nog steeds af aan de stippellijn en de tooltip.

## [1.146.0-beta.17] — 2026-12-12

### Gewijzigd

- De planbalkgrafiek heeft een **vaste vermogensschaal** op de
  aansluitcapaciteit: bij 3×25 A loopt de as van **+17 kW tot −17 kW**, met
  labels links (+17 / 0 / −17 kW). Zo zie je direct hoeveel ruimte het plan
  tot de zekeringgrens laat.
- Op de achtergrond loopt een **prijsniveau-gradient**: de vijf
  prijsniveaus (zeer goedkoop, goedkoop, normaal, duur, zeer duur) kleuren
  zacht mee over de breedte, zodat dure en goedkope blokken ook zonder de
  prijslijn opvallen.
- De SoC-lijn heeft geen eigen aslabels meer; de waarde staat in de
  hover-tooltip en de legenda.

## [1.146.0-beta.16] — 2026-12-12

### Gewijzigd

- De planbalkgrafiek staat **altijd op kwartierbalken**; de grove uurbalken
  zijn vervallen. Zo zie je in één oogopslag het echte kwartierpatroon, ook
  zonder te zoomen.
- Zoomen blijft voor detail: met **− / +**, het muiswiel of slepen kies je een
  smaller venster; **Passend** toont weer de hele horizon. De ondertitel laat
  het venster in uren zien.

## [1.146.0-beta.15] — 2026-12-12

### Opgelost

- De **prijs- en SoC-lijnen** schaalden niet mee als je inzoomde: de SVG kreeg
  zijn intrinsieke breedte in plaats van de breedte van het grafiekvlak. Ze
  lopen nu over de volle breedte en blijven op de balken uitgelijnd.
- Inzoomen splitst de **uurbalken meteen in kwartierbalken**. De grafiek heeft
  nog twee standen: de hele horizon op **per uur**, en zodra je zoomt **per
  kwartier**. De ondertitel en de tijdas volgen dat.

## [1.146.0-beta.14] — 2026-12-12

### Gewijzigd

- De planbalkgrafiek **zoomt**: standaard per uur, bij inzoomen per half uur en
  per kwartier. Zoomen met de knoppen **− / +**, het muiswiel of slepen;
  **Passend** zet de hele horizon terug. De ondertitel laat de resolutie zien.
- **Prijs en SoC als lijnen** over de balken, met een schakelaar in de legenda:
  SoC op de linker-as (0–100%), prijs op de rechter-as (ct/kWh).
- **Hover-tooltip** per balk: het kwartier of uur met de kWh per apparaat, de
  prijs en de SoC.
- De legenda schakelt nu ook prijs en SoC uit.

## [1.146.0-beta.13] — 2026-12-12

### Gewijzigd

- De planbalkgrafiek toont nu **gestapelde balken per apparaat**: baseload,
  warmtepomp, EV en accu laden boven de nullijn, zon en accu ontladen eronder.
  De schaal past de nullijn aan de verhouding tussen verbruik en teruglevering
  aan, zodat de balken de volle hoogte benutten.
- De legenda is **schakelbaar per reeks** (zon, accu, EV, warmtepomp,
  baseload); de keuze wordt in de browser bewaard.
- De losse lijngrafiek "Vandaag: net, batterij, EV en prijs" is van de
  planpagina gehaald; prijs en SoC staan in de kwartierdetails.

## [1.146.0-beta.12] — 2026-12-12

### Gewijzigd

- **Plan herbouwd** volgens het ontwerp: een balkgrafiek met het uurplan voor
  de komende 24 uur (kleur per dominante actie, solver en verwachte kosten in
  de kop), een **Per asset**-tabel met aandeel, gepland kWh, kosten en reden,
  en een **Uitvoering**-tabel met de laatste vier afgesloten kwartieren
  (plan versus werkelijk).
- De rail toont de **volgende solve** met voortgangsbalk, de actieve
  **planregels** (veiligheidslus, fasegrens, DLB, dead-man), de
  **presetvergelijking** en de waarschuwing.
- De daggrafiek, kwartierdetails, handmatige accu-override, control-plane en
  modelgezondheid staan nu in het ingeklapte analyseblok.
- Nieuwe API `GET /api/plan/execution?slots=4`: vergelijkt de laatste
  kwartieren met het plan dat **toen** van kracht was, opgezocht in de
  planhistorie.
- **Vervallen** op de planpagina: de "Nu"-kaart (staat op Overzicht), de
  dag-KPI-strip en het aparte waarom-paneel; de motivatie zit nu in de
  per-asset-redenen en de uitvoeringstabel. De knop **Opnieuw oplossen** is
  vervallen; de topbar heeft **Plan opnieuw**.

## [1.146.0-beta.11] — 2026-12-11

### Gewijzigd

- **Taken herbouwd als drieluik**: links de automatiseringen en sjablonen,
  in het midden het canvas met een kruimelpad en de acties **Simuleren** en
  **Activeren/Opslaan**, rechts de inspector. De editor opent niet langer in
  een modal maar direct in de pagina.
- De inspector toont bij een geselecteerde kaart de velden, de laatste uitvoer
  van die kaart en de knoppen **Dupliceren** en **Verwijderen**; zonder
  selectie toont hij de taakinstellingen.
- Het canvas heeft onderin het aantal knopen en verbindingen, de legenda en de
  zoomknoppen. De primaire knop heet **Activeren** zolang een regel nieuw of
  gepauzeerd is en anders **Opslaan**.
- Op mobiel staat het canvas bovenaan, daaronder de lijst en de inspector.
- **Vervallen**: de losse **Verversen**-knop (de lijst ververst bij openen en na
  elke actie), het **Meldingen**-paneel, het vaste **Nu actief**-paneel (nu een
  compacte strip die alleen verschijnt als er overrides zijn), de
  **Uitleg**-knop per kaart (Simuleren dekt dit) en **Annuleren** (de editor
  staat inline).
- **Behouden**: sjablonen, YAML-import/export, per regel aan/uit, verwijderen
  en de actieve overrides.

## [1.146.0-beta.10] — 2026-12-11

### Gewijzigd

- **Overzicht herbouwd** volgens het ontwerp: één "NU"-kaart met de actie van
  dit kwartier, de uitvoeringstijd, vijf metingen (net, PV, accu, woning,
  warmtepomp) en de fasestromen als verticale balken.
- **Uurplan komende 24 uur** als matrix: per uur samengevatte accu-, EV-,
  warmtepomp- en PV-activiteit met legenda en tijdas.
- **Grootboek vandaag** en **Commando's** staan naast elkaar; de rail bevat
  veiligheidslus, waarom-dit-kwartier, presetvergelijking, actieve taken en
  waarschuwingen.
- De topbar toont nu een lus- en een planchip (`Lus OK · 1 s`,
  `Plan 14:45 · 2,1 s`) naast de bestaande acties.
- `/api/ledger/day` geeft per asset ook `grid_kwh`, `solar_kwh` en
  `battery_kwh`, zodat het grootboek de herkomst per bron kan tonen.
- De rail is 316px breed en de hoofdkolom 1028px, zoals in het ontwerp.

### Opgelost

- Een enkele vermogenssample van een EV, warmtepomp of slimme stekker werd als
  kWh geboekt (3000 W werd 3000 kWh). De noodfallback rekent nu met de
  intervalduur; de trapeziumintegratie blijft leidend zodra er twee samples
  zijn. Regressietest toegevoegd.

## [1.146.0-beta.9] — 2026-12-11

### Gewijzigd

- **Volledige UI-rework** volgens het aangeleverde FigCraft-ontwerp: één licht
  designsysteem met warme neutralen, groen accent, 4px-raster en radii 4/8/12.
  Het donkere thema en de themaknop zijn vervallen.
- Vaste topbar met merk, locatie, acht tabs, statuschips en de actie
  **Plan opnieuw**.
- Per scherm een hoofdkolom met een rail van 360px: veiligheidsstatus en
  waarschuwingen op Overzicht, plannergezondheid en presets op Plan,
  tariefopbouw en inzichten op Grootboek.
- Nieuwe tab **Uitleg** met een uitleg van de kwartierplanning, de
  veiligheidslus, de prioriteiten, het grootboek en de laadmodi.
- **Apparaten** is één tab geworden met de sub-tabs Laadpalen en Warmtepomp;
  `#laden` en `#warmtepomp` blijven als deep link werken.
- **Systeem** blijft een eigen tab (adaptergezondheid, meetkwaliteit,
  control-plane, audit, diagnostiek en back-up/restore).
- **Grootboek** en **Plan** zijn de nieuwe namen van de kosten- en
  planningspagina; de pagina's zelf houden hun bestaande id's en logica.
- Knoppen, invoervelden, tabellen, chips, wizards, modals en het taken-canvas
  zijn herstijld; de grafieken blijven eigen canvas-code en lezen dezelfde
  CSS-variabelen.
- De begroeting is grammaticaal hersteld ("Goedenavond" in plaats van
  "Goed avond").

### Opgelost

- De grafiek-canvassen hebben nu een vaste hoogte in de HTML, zodat een
  mislukte tekening de layout niet meer oprekt.

## [1.146.0-beta.8] — 2026-12-11

### Gewijzigd

- De planner plant nu per kwartier de accu-uitvoermodus in
  `PlanSlot.battery_mode` (`setpoint`, `self_consumption` of `hold`) met een
  korte `battery_reason`. De runtime voert die mode uit in plaats van hem
  achteraf uit strategie en prijs te bepalen.
- `self_consumption` stuurt alleen de release naar de omvormer (Remote Mode
  los) en daarna geen hold- of setpointcommando meer. De Deye/Solis gaat naar
  de lokale CT/0-exportregeling; de accu wordt niet meer gehold.
- `hold` blijft alleen voor een laadplan-uitzondering, een te kleine
  prijsmarge, de accu-reserve of een taak die ontladen blokkeert.
- De plan-UI toont "Lokaal CT" en "Hold" en de planreden per kwartier.

### Tests

- Zes beleidstests voor local CT, laden, prijsdrempel, geplande laadprijs,
  reserve en de optimizer-uitvoer, plus vijf runtime-uitvoertests.

## [1.146.0-beta.7] — 2026-12-11

### Gewijzigd

- **Zelfvoorzienend**: de lokale CT-loop van de omvormer is nu de standaard
  voor de accu (wanneer `local_self_consumption` aan staat). De accu gaat niet
  meer alleen in expliciete self-consumption-kwartieren naar de CT-loop.
- Uitzonderingen: een laadplan van de planner, een importprijs die te dicht
  bij de laadprijs ligt (inclusief round-tripverlies en degradatie), en een
  taak die ontladen of accu-ondersteuning voor de auto blokkeert. In de
  prijs- en taakgevallen houdt de accu 0 W vast en levert het net.
- De laadprijsreferentie is de goedkoopste laadprijs in het plan; zonder
  laadplan wordt `max_charge_price_eur_kwh` gebruikt.
- Tijdens een EV-sessie geldt in deze strategie dezelfde local-CT-regel, tenzij
  een taak accu-ondersteuning voor de auto blokkeert.
- Bij het bereiken van de accu-reserve gaat de accu naar 0 W in plaats van
  lokaal verder te ontladen.

### Tests

- Vijf runtime-tests voor local CT, laadplan, prijsdrempel, de geplande
  laadprijs en de accu-reserve.

## [1.146.0-beta.6] — 2026-12-11

### Toegevoegd

- **Taken-canvas**: verbindingen maken door van een poort naar een bestaande
  kaart te slepen; verbindingen aanklikken en verwijderen; mobiele
  canvas-first indeling met een pan-hint.
- **YAML import/export** voor taken: alle taken downloaden, importeren uit een
  bestand of geplakt tekstblok, eerst controleren (dry-run), toevoegen of alles
  vervangen, automatische layout als posities ontbreken en duidelijke
  validatiefouten.
- Tests voor YAML-roundtrip, booleaanse poorten, automatische layout,
  dubbele id's en de import-API.

### Opgeruimd

- Dode engine-methodes `_apply_battery_hold`, `_apply_battery_assist` en
  `_fuse_limited_*` verwijderd.
- Genegeerde veiligheidsvelden `dlb_enabled`, `emergency_margin_a` en
  `max_ev_pause_s` verwijderd; oude configuraties worden bij het laden
  gemigreerd.
- Vijf verouderde feature flags verwijderd (`control_plane`,
  `shadow_control_plane`, `data_health`, `multi_asset`, `api_v1`). De
  control-plane, data-health-gate en API v1 staan altijd aan; oude sleutels
  worden genegeerd. Shadow mode is uit de runtime verwijderd.
- Oude kolommen-editor-CSS opgeruimd.

### Documentatie

- README, TASKS, API en de control-plane-documentatie bijgewerkt voor YAML, de
  altijd actieve lagen en de verwijderde flags.

## [1.146.0-beta.5] — 2026-12-11

### Gewijzigd

- Documentatie: merkverwijzingen naar een derde partij zijn uit README, `docs/TASKS.md`
  en de changelog gehaald en vervangen door neutrale beschrijvingen
  ("visueel canvas", "node-gebaseerde regeleditor").
- ADR-004 bevat nu één feitelijke prior-art-vermelding met een expliciete
  verklaring dat Taken een eigen implementatie is en dat er geen code,
  grafisch materiaal of merk van derden is overgenomen.
- Het verouderde open punt "visuele graaf-editor" is uit ADR-004 verwijderd;
  die editor is in beta.3 gebouwd.

## [1.146.0-beta.4] — 2026-12-11

### Verbeterd

- Canvas: poortlabels staan nu binnen de kaart met een legenda in de
  werkbalk, zodat ze niet meer door de volgende kaart worden afgedekt.
  De startkaart is klikbaar en heeft geen losse plusknop meer.
- De taaktitel staat in de modalkop; de canvasmodus is compacter.
- Screenshot van de canvas-editor toegevoegd aan `docs/TASKS.md`.

## [1.146.0-beta.3] — 2026-12-11

### Toegevoegd

- **Taken-canvas**: de editor is nu een visueel graaf-canvas. Kaarten zijn
  sleepbare knopen met een inspector; pannen, zoomen en "Passend" horen erbij.
- **Ja/Nee/Onbekend-vertakkingen** op voorwaarden. Onbekende data volgt de
  Onbekend-poort; een lege poort stopt de route. Acties kunnen aan elkaar
  gekoppeld worden via de `next`-uitgang.
- **Graafmodel**: taken bestaan uit `nodes` met posities en `edges` met een
  poort (`next`, `true`, `false`, `error`). Bestaande kolommen-taken worden
  bij het laden automatisch naar een lineaire graaf gemigreerd.
- Uitleg en trace tonen de gevolgde route per knoop en de gekozen poort.
- Sjablonen worden als graaf geopend en zijn direct op het canvas aan te
  passen.

### Gewijzigd

- Het API-formaat van een taak is nu `nodes`/`edges`; oude
  `triggers`/`conditions`/`actions` worden nog steeds geaccepteerd en
  omgezet.
- Het verplaatsen van een kaart reset de dwell- en triggerstatus niet meer;
  alleen inhoudelijke wijzigingen doen dat.
- Validatie weigert cycli, dubbele inkomende verbindingen, meerdere
  verbindingen per poort, onbereikbare kaarten en een tweede startpunt bij
  een gebeurtenis.

## [1.146.0-beta.2] — 2026-12-11

### Opgelost

- Een back-up van de `feat/full-power-blocks`-branch bevat
  `optimizer.prefer_full_power` en `optimizer.full_power_penalty_eur_kwh`.
  Die velden lieten de app bij het starten crashen met een
  `ValidationError`. Ze worden nu bij het laden genegeerd, zodat een restore
  niet in een crashloop eindigt. De waarden blijven in `config.json` staan
  totdat er wordt opgeslagen.
- De configuratietabel in `docs/CONFIGURATION.md` liep door een tussenliggende
  alinea heen; de tabel en de HA App-uitleg staan nu op de juiste plek.

## [1.146.0-beta.1] — 2026-12-11

### Toegevoegd

- **Taken**: door de gebruiker programmeerbare regels op een aparte
  `beta/tasks`-branch, achter `features.tasks`. Twee soorten: een **beleid**
  dat geldt zolang de voorwaarden kloppen en een **gebeurtenis** die één keer
  vuurt. Kaarten in de kolommen Als/En/Dan, een kaartcatalogus uit de
  plugin-capabilities, sjablonen, een testknop en uitleg per voorwaarde.
- Planner-randvoorwaarden uit taken: `ev_battery_support` (geen accu naar de
  auto), `battery_grid_charge` (alleen beperken), `battery_max_charge_price`
  en `battery_reserve_until` (SOC-vloer tot een tijdstip). De MILP en de
  heuristische fallback respecteren ze allebei.
- `ControlSource.TASK` met autoriteit 60 voor eenmalige taakacties.
- REST-API voor taken: lijst, catalogus, sjablonen, aanmaken, wijzigen,
  verwijderen, valideren, testen, trace, feature aan/uit en meldingen.
- Nieuwe tab **Taken** met kolommen-editor, kaartkiezer, statuspaneel,
  meldingen en sjablonen.
- Aparte beta-add-on **KD Energy Control Tasks (Beta)** met slug
  `kd_energy_control_tasks_beta`, eigen staging-script en
  `docker-compose.tasks-beta.yml`. Draait naast productie met eigen data.
- Documentatie: `docs/TASKS.md`, `docs/adr/ADR-004-tasks.md`, README,
  configuratie- en API-documentatie.

### Gewijzigd

- `OptimizationParams` heeft nieuwe velden voor de EV-accusteun en de
  SOC-vloer met behoud van bestaande standaardwaarden.
- De takenlaag staat standaard uit; zonder `features.tasks` verandert het
  bestaande gedrag niet.

### Veiligheid

- Taken kunnen de veiligheidslaag, DLB, zekering-, SOC-grenzen en `safe_mode`
  niet uitschakelen; waarden worden geklemd en kaarten zijn capability-gated.
- Onbekende data blokkeert een actie. Een taak die vijf keer faalt, wordt
  tijdens de looptijd gestopt met een waarschuwing.
- Een beleid vervalt automatisch; er blijft geen taaktoestand achter na een
  herstart.

## [1.145.8] — 2026-12-11

### Toegevoegd

- Nieuwe optimizeroptie `prefer_full_power`: EV en netgeladen batterij worden
  bij voorkeur in volledige vermogensblokken in de goedkoopste kwartieren
  geladen. Deelbelasting wordt met `full_power_penalty_eur_kwh` ontmoedigd;
  harde zekering-, SOC- en minimumstroomgrenzen blijven leidend.
- Instelbaar in de UI onder Planning.

## [1.145.7] — 2026-12-11

### Toegevoegd

- De EV-controller vraagt nu actief de gewenste 1/3-fase-modus aan:
  `fast` en `smart` op de geconfigureerde fasen, `pv`/`min_pv` op basis van
  beschikbaar PV-overschot. Een fasewissel zet de stroom kort naar 0, schakelt
  de laadpaal en hervat daarna de sessie volgens de actieve modus.

## [1.145.6] — 2026-12-11

### Opgelost

- In `fast` blijft de maximale laadstroom ook beschikbaar wanneer de laadpaal
  nog op autorisatie wacht. Autorisatie en start blijven bij de auto/Tibber;
  HEMS start geen sessie.

## [1.145.5] — 2026-12-11

### Herschreven

- De EV-laag is herschreven naar één expliciete state machine met de
  toestanden `disconnected`, `auth_required`, `ready`, `charging`, `paused`
  en `fault`.
- `pv` en `min_pv` starten en stoppen zelf op PV-overschot; `smart` start en
  stopt op planner-laadblokken; `fast` maakt altijd maximaal vermogen
  beschikbaar en laat start/stop aan Tibber en de auto.
- Tijdens een EV-sessie schakelt de batterij naar Remote Mode en volgt exact
  het planner-target. De local CT-loop wordt tijdelijk uitgeschakeld, zodat de
  accu niet automatisch voor de EV ontlaadt. Een plan-Hold blijft Hold.
- In `pv`-modus gaat PV-overschot eerst naar de EV in plaats van de accu.
- Na de EV-sessie schakelt HEMS direct terug naar CT-loop/plan.
- De accu-ondersteuningsknop is alleen nog in `fast` beschikbaar.
- Automatische fasewissel tijdens laden is verwijderd.

### Verwijderd

- De oude prijs-/EV-Hold-policy, `auto_phases`, `flat_price_span_eur_kwh`,
  `hold_release_s`, `ev_power_stop_w` en `battery_discharge_floor_pct` zijn
  verwijderd. Oude configuraties worden bij het laden opgeschoond.
- De losse `EvLoadpointPolicy` is vervangen door `EvChargeController`; de
  prijs-Hold-module is verwijderd.

## [1.145.4] — 2026-12-11

### Opgelost

- Een nette HEMS-herstart of update stopt een lopende `fast`-laadsessie niet
  meer met 0 A. De sessie wordt op de minimumstroom gehouden en na de herstart
  weer begrensd opgepakt; HEMS start zelf geen nieuwe sessie.
- Na een herstart wordt een verouderde eerste CT-meting niet meer gebruikt voor
  een valse DLB/overbelastingingreep. De veiligheidslaag wacht op de eerste
  verse meting.
- Tests toegevoegd voor beide herstartpaden.

## [1.145.3] — 2026-12-11

### Opgelost

- Deye Remote Mode werd onterecht losgelaten bij kleine afwijkingen tussen
  setpoint en gemeten batterijvermogen. De effectiviteitscontrole gebruikt nu
  een proportionele tolerantie met een ondergrens van 60 W.
- De waarschuwing "Batterij niet in plan" blijft niet meer hangen nadat de
  batterij weer bestuurbaar is; daardoor gaat `/api/health` niet onterecht op
  degraded.
- De veiligheidslaag stopte in `fast`-modus de EV alsnog op basis van een leeg
  plannerplan. Fast en PV-modi worden nu door de loadpointcontroller bestuurd;
  alleen `smart` gebruikt het plan als stopconditie.
- Een gestopte EV wordt niet meer automatisch herstart door de veiligheidslaag.
- Na een EV-ingreep wacht de veiligheidslaag altijd op meetfeedback, ook bij
  een verouderde CT-meting, zodat niet elke seconde een nieuw stroomtarget
  wordt gestuurd.

### Verwijderd

- `external`/Extern slim is verwijderd. Tibber start en stopt de sessie zelf;
  HEMS begrenst alleen de laadstroom en bewaakt de zekering. Bestaande
  configuraties met `mode: external` worden bij het laden naar `fast`
  gemigreerd.

## [1.145.2] — 2026-12-10

### Opgelost

- `/api/v1/status` gaf een 500 wanneer live meetwaarden computed velden
  bevatten. De response gebruikt nu een expliciet top-level model met flexibele
  geneste statusobjecten.

## [1.145.1] — 2026-12-10

### Opgelost

- De veiligheidslaag herstart de EV niet meer elke seconde wanneer een externe
  slimme planner (zoals Tibber) het laden bewust op 0 A houdt. Een zachte
  herstart gebeurt alleen nog na een echte DLB-ingreep.

## [1.145.0] — 2026-12-10

### Toegevoegd

- control-plane met intenties, autoriteit, per-apparaat lock,
  commandolevenscyclus, observed-feedback en persistent auditlog.
- meetcontract met bron- en ontvangsttijd, kwaliteit en sequence.
- Deye-CT-brontijd en data-health-gate.
- device registry, plugin-actiecontracten en conformanceharness.
- planvalidatie tegen devicecontracten.
- API v1 met typed response-modellen en Python/JS-clients.
- Systeem-pagina met adapter- en meetgezondheid, control-plane, audit,
  diagnostics, volledige SQLite-back-up en gestagede restore.
- shadow mode voor de control-plane.
- configuratiemigraties voor onder meer OCPP.

### Verwijderd

- OCPP-adapter en -plugin zijn voorlopig verwijderd; RAEDIAN en Alfen blijven
  de EV-route.
- Meerdere gelijktijdige EV-laadpunten worden voorlopig geweigerd; één actief
  laadpunt en één actieve auto worden ondersteund.

### Veiligheid

- meerdere live testvensters op Deye, RAEDIAN en DLB uitgevoerd;
- safety/authority en observed-feedback gevalideerd;
- volledige productieconfiguratie en database vóór uitrol geback-upt.


### Verwijderd

- OCPP 1.6J-adapter en -plugin zijn voorlopig uit de codebase verwijderd.
  RAEDIAN en Alfen blijven de ondersteunde EV-laadpalen. OCPP komt later terug
  als aparte, geteste 2.0.1-implementatie.

## [1.144.0] — 2026-12-10

### Toegevoegd

- **Individuele apparaten in de historische energiegrafiek** op de Kosten-tab.
- Apparaatkeuze met kleurchips; meerdere apparaten kunnen tegelijk worden
  getoond.
- De reeks komt uit de bestaande per-apparaat-toerekening van het grootboek.
- De tooltip toont de geselecteerde apparaatvermogens naast net, batterij, EV,
  zon, prijs en SoC.

## [1.143.0] — 2026-12-10

### Toegevoegd

- **Historische energiegrafiek op de Kosten-tab** met net, batterij, EV,
  zon, prijs en batterij-SoC.
- De grafiek volgt de periodekeuze Dag/Week/Maand/Jaar en downsamplet
  automatisch: kwartieren, uren, 6-uursblokken of dagen.
- Nieuwe read-only endpoint `/api/ledger/energy`.
- Tooltip, zoom/pan en een “nu”-markering op de historische reeks.

## [1.142.1] — 2026-12-10

### Verbeterd

- De vijf prijsniveaus in de kwartierprijzengrafiek worden nu over de
  volledige prijsreeks bepaald. Inzoomen verandert de kleuren en niveau-indeling
  daardoor niet meer.

## [1.142.0] — 2026-12-10

### Vernieuwd

- **Kwartierprijzen-grafiek** opnieuw opgebouwd met dezelfde vijf
  prijsniveaus als de EV-prijsmodus: zeer goedkoop, goedkoop, normaal, duur
  en zeer duur.
- Prijsniveaus zijn ook als zachte horizontale banden zichtbaar; negatieve
  prijzen blijven paars en terugvalprijzen grijs.
- Huidige kwartier krijgt een “nu”-markering; de grafiek toont het laagste en
  hoogste kwartier in de subtitel.
- Tooltip toont prijsniveau, inkoop/verkoop, plan en batterijactie.
- Compacte planningsstrip boven de grafiek: blauw = laden, amber = ontladen.

## [1.141.0] — 2026-12-10

### Toegevoegd

- **DLB-bevestigingstijd**: bij een kleine overbelasting wacht de
  veiligheidslus standaard 5 seconden voordat hij terugregelt.
- **DLB-noodgrens**: boven de ingestelde extra stroom (standaard 5 A) grijpt
  DLB direct in, zonder wachttijd.
- **DLB-maximale wachttijd**: na 30 seconden gaat de EV alsnog naar 0 A.
- Een verouderde CT-meting schakelt de wachttijd uit; DLB wacht nooit
  eindeloos op oude data.
- De drie waarden zijn instelbaar onder **Instellingen → Algemeen & net**.

## [1.140.0] — 2026-12-10

### Toegevoegd

- **Max-power arbitrage** als achtste strategie: de MILP kiest zelf de
  laad- en ontlaadblokken, maar een actief blok gebruikt altijd het volledige
  batterijvermogen. Geen gedeeltelijke uitsmering meer.
- De strategie is beschikbaar in de strategiekeuze, instellingen en
  presetvergelijking.
- De bestaande perfect-foresight-backtest en `/api/plan/presets` nemen de
  nieuwe strategie automatisch mee, zodat kosten en gedrag eerlijk vergeleken
  kunnen worden.
- Let op: dit is een **experimentele** strategie. Bij een kleine prijsspread
  kan hij duurder uitvallen dan kostenminimalisatie.

## [1.139.1] — 2026-12-10

### Opgelost

- Na een DLB-ingreep reset de Extern-slim-vrijgave, zodat een gestopte
  laadsessie weer zacht kan herstarten.
- De veiligheidslus start een EV die na DLB op 0 A staat eerst op de
  minimumstroom; niet direct op het oude maximum.
- Dit werkt ook zonder van laadmodus te wisselen; de eerdere reset gebeurde
  alleen bij een modewissel.

## [1.139.0] — 2026-12-10

### Gewijzigd

- **Meetfeedback-settletijd voor DLB**: na een EV-commando wacht de
  veiligheidslus standaard 5 seconden op nieuwe CT-/EV-data voordat hij
  opnieuw een target berekent. Zo worden geen meerdere verlagingen op
  dezelfde oude meting gestapeld.
- **Extern slim negeert plan-EV**: in deze modus mag alleen DLB of de harde
  zekeringgrens de EV begrenzen; “plan vraagt geen EV-lading” geldt niet meer.
- **Externe vrijgave wacht op herstel**: vol vermogen wordt pas vrijgegeven
  als DLB niet actief is en er minstens 2 A fasehoofdruimte is.
- **Batterij-eerst-cap blijft actief** zolang die geldt, zodat Extern slim niet
  elke 5 seconden tussen begrenzen en vol vermogen pendelt.
- Deye-pollinterval is configureerbaar op 2 seconden; de Waveshare RS485-
  gateway hoeft daarvoor niet van modus te veranderen.

## [1.138.0] — 2026-12-10

### Toegevoegd

- **Extern slim herstelt nu 3-fase laden** wanneer de fasezekeringen daar
  ruimte voor hebben. HEMS telt de huidige EV-bijdrage per fase eraf en
  controleert of het externe maximum (16 A) op alle drie de fasen past.
  Is er geen ruimte, dan blijft de lader op de huidige fase staan en houdt de
  veiligheidslus de regie.

## [1.137.3] — 2026-12-10

### Opgelost

- **Null-waarden van de warmtepomp** (`setpoint_c`, `buffer_setpoint_c`,
  `dhw_setpoint_c`, `sg_ready_state`) laten de veiligheids- en grootboeklus
  niet meer crashen. Een ontbrekende meting valt terug op veilige standaard-
  waarden.
- Hierdoor kon de dead-man onbedoeld afgaan en werd de EV veilig op 0 A
  gehouden terwijl de auto wel aangesloten was.

## [1.137.2] — 2026-12-09

### Gewijzigd

- **Lokale self-consumption** wordt alleen gebruikt wanneer de planner
  expliciet self-consumption kiest, of bij de `max_self_consumption`-strategie
  in een rustig kwartier. Een normale planner-Hold (`reason=idle`) blijft een
  expliciete 0 W-Hold en gaat niet naar de lokale CT-loop.

## [1.137.1] — 2026-12-09

### Opgelost

- Een nieuw plan overschrijft nu geforceerd een achtergebleven
  safety-/DLB-setpoint. Na een korte netondersteuning door de batterij kan de
  batterij niet meer onbedoeld in ontladen blijven hangen terwijl het plan
  Hold voorschrijft.
- Na het herstellen van DLB wordt het actuele plan direct opnieuw toegepast.

## [1.137.0] — 2026-12-09

### Opgelost

- Een ontbrekende sectiesluiting zorgde ervoor dat de pagina’s **Kosten**,
  **Laden & declaratie**, **Warmtepomp** en **Instellingen** na de
  planningspagina niet meer werden weergegeven. De HTML-structuur is hersteld.

### Toegevoegd

- KPI-strip op de laadpagina met recente sessies, sessie-energie, netto kosten,
  laadvergoeding en de actuele sessie.
- Live-statusstrook op de warmtepomp-pagina met bedrijf, aanvoer/retour,
  buitentemperatuur, compressor en CV-flow.
- Zoom/pan in de kosten- en warmtepompgrafiek.

## [1.136.0] — 2026-12-09

### Toegevoegd

- **Overzicht in één oogopslag** met verwachte dagkosten, import/opbrengst,
  volgende actie, EV-status en batterijstatus.
- **Inzoomen en pannen in de grafieken**: muiswiel, +/−/reset-knoppen,
  slepen en dubbelklikken om te resetten. Werkt ook op de grafiek van de
  dagplanning.
- Mobiele KPI-indeling voor het overzicht.

## [1.135.0] — 2026-12-09

### Toegevoegd

- Historische batterij-SoC in de daggrafiek en kwartiertabel.
- Nieuw read-only endpoint `/api/battery/history` met gedownsamplede
  `asset_samples` (tijd, SoC en vermogen).
- De dagtijdlijn combineert nu werkelijke SoC-samples uit het grootboek met
  de geplande SoC voor de toekomst.

## [1.134.4] — 2026-12-09

### Toegevoegd

- Het huidige kwartier in de kwartiertabel wordt duidelijk gemarkeerd met
  een “nu”-badge en achtergrond.
- Bij het openen van de planning wordt de tabel automatisch zo gescrold dat
  het huidige kwartier in het midden staat. Daarna kan de gebruiker vrij naar
  boven en beneden scrollen zonder dat de positie wordt gereset.

## [1.134.3] — 2026-12-09

### Opgelost

- De lokale CT-modus werd onterecht gekozen bij een gepland batterijontlaad­
  vermogen zonder netimport/export. Daardoor werd een geplande ontlading naar
  de lokale regeling vrijgegeven in plaats van als setpoint uitgevoerd.
- Een geplande batterijontlading blijft nu leidend; lokale eigen verbruikmodus
  geldt alleen als er geen geplande laad- of ontlaadactie is.

## [1.134.2] — 2026-12-09

### Opgelost

- Deye Remote Mode wordt niet meer als mislukt beschouwd wanneer de
  firmware de readback van register 1100 pas later of niet teruggeeft. Het
  setpoint wordt alsnog gestuurd; de effectiviteitscontrole bewaakt de
  werkelijke ontlaad-/laadreactie en schakelt bij uitblijven veilig terug.

## [1.134.1] — 2026-12-09

### Opgelost

- Een oude waarschuwing “Deye Remote Mode herstellen mislukt” verdwijnt nu
  zodra het herstellen alsnog lukt.
- Deye Remote Mode wordt bij een herstart met meerdere readbackpogingen
  gecontroleerd; een trage firmware-readback geeft niet direct een vals alarm.
- De netto dag-KPI is verduidelijkt als netto kosten met plancoverage.

## [1.134.0] — 2026-12-09

### Toegevoegd

- **Nieuwe dagplannings-UI** voor desktop en mobiel:
  - “Nu”-kaart met actuele en volgende batterij/net/EV-actie;
  - volledige dag van 00:00–24:00, met werkelijke data tot nu en het plan
    daarna;
  - verwachte import, export, netto resultaat, accucycli en eind-SoC over de
    hele dag;
  - huidige kwartier gemarkeerd in de grafiek en tabel;
  - “Waarom deze keuze?”-uitleg;
  - compacte strategiekeuze in een dropdown;
  - plannergezondheid, presets en handmatige override onder een ingeklapte
    analysedelen.

### Gewijzigd

- De planningpagina toont niet meer de volledige technische horizon als
  uitgangspunt, maar de actieve kalenderdag.
- Statische assets gebruiken een nieuwe cacheversie.

## [1.133.0] — 2026-12-09

### Opgelost

- **EV-Hold release werkt nu direct**: zodra de prijs-Hold wegvalt, past HEMS
  het batterijplan onmiddellijk opnieuw toe. Voorheen werd alleen de
  kwartierdispatcher gereset en kon de batterij tot de volgende MPC-run op
  Hold blijven staan.
- **Prijsclassificatie bij een dagrange van nul**: geen deling door nul meer
  wanneer de dagprijzen allemaal gelijk zijn.

## [1.132.0] — 2026-12-09

### Opgelost

- **Deye Remote Mode herstel na een update/herstart**: de omvormer schakelt
  bij een herstart terug naar zijn lokale CT-regeling. De Deye-controller
  controleert nu na het armeren de Remote Mode-readback en herstelt Remote Mode
  direct na het aanmaken van de controller.
- Als herstel mislukt, verschijnt een expliciete waarschuwing in plaats van
  stilzwijgend lokaal te blijven regelen.

## [1.131.0] — 2026-12-09

### Opgelost

- **Eenheidfout in het dynamische batterijdoel**: vensterenergie werd in Wh
  berekend maar als kWh gebruikt. Daardoor werd het doel bijna altijd op 90%
  gezet en moest de accu vlak voor dure momenten nog bijladen.
- Het dynamische doel forceert nu geen kleine top-up meer wanneer de accu al
  boven het berekende doel zit.

### Toegevoegd

- Regressietest voor het dynamische doel bij een hoge bestaande SoC.

## [1.130.0] — 2026-12-09

### Toegevoegd

- **Sessiesamenvoeging**: korte laadpauzes en korte herstarts worden aan
  dezelfde EV-sessie gekoppeld. De grens is instelbaar met
  `ev.session_merge_gap_s` (standaard 600 seconden).
- Bij een nieuwe sessie worden oudere actieve sessies van dezelfde lader
  afgesloten, zodat er geen stapel actieve sessies meer ontstaat.
- UI-veld voor de samenvoegtijd.

## [1.129.0] — 2026-12-09

### Toegevoegd

- **Energieprioriteit** geldt nu naast PV en zekeringbewaking ook voor netladen
  en voor Extern slim.
- In Extern slim kan `battery_first` optioneel de EV tijdelijk begrenzen via
  `ev.external_allow_ev_limit`; standaard uit om Tibber-sessies niet te
  verstoren.
- EV-minimum-SoC, een dreigende EV-deadline en Grid Rewards/Hold overrulen de
  gekozen prioriteit.
- Uitleg van de actieve prioriteit op de laadpagina.

### Gewijzigd

- De prioriteitenpagina beschrijft nu de volledige scope en de optionele
  EV-begrenzing in Extern slim.

## [1.128.0] — 2026-12-09

### Verwijderd

- De volledige toekomstige EV-laadsessie in het laadplan.
- De geschatte EV-laadvensters en verwachte laadkosten in de UI.
- De EV-reservering in de MPC voor **Extern slim**. Tibber stuurt de EV;
  HEMS gebruikt alleen werkelijke EV- en fasegegevens.
- De oude EV-laadt-niet-vrijgave en bijbehorende instellingen.

### Gewijzigd

- Het EV-laadplanpaneel is verwijderd. De pagina toont alleen nog werkelijke
  sessies, kosten en de prijs-/Hold-status.
- In Extern slim toont de status dat Tibber leidt en HEMS de batterij en
  zekering bewaakt.

## [1.127.1] — 2026-12-09

### Gewijzigd

- Het prijsmoduspaneel toont nu expliciet **“Prijsniveau: …”** in plaats van
  alleen de losse classificatie.
- Neutrale prijsniveaus krijgen een neutrale badge; alleen duur/zeer duur
  krijgen een waarschuwingskleur.
- Bij een EV die niet laadt toont het paneel **“Geen actieve EV-lading”** in
  plaats van de misleidende tekst “Volgt planner”.

## [1.127.0] — 2026-12-09

### Toegevoegd

- **Prijsmodus-paneel** op de pagina Laden & declaratie: toont het actuele
  prijsniveau, de dagrange, het EV-vermogen, of de batterij op Hold staat en of
  HEMS een vermoedelijke Grid Rewards-sessie ziet.
- Instellingen voor de eenvoudige prijs-/EV-Hold-policy in de UI.

### Verwijderd

- Oude Hold-berekening op basis van het gemiddelde van de goedkoopste
  laadsessie tot vertrek.
- Oude Hold-instellingen uit de UI. De bijbehorende configuratievelden blijven
  alleen bestaan voor backward compatibility.

### Gewijzigd

- Repository-URL's en installatiedocumentatie wijzen naar de publieke
  `boronz/KD-Energy-Control`-repo.

## [1.126.0] — 2026-12-09

### Toegevoegd

- **Eenvoudige prijs-/EV-Hold-policy** met 20/40/60/80-percentielen op de
  dagrange, vlakke-dagdetectie, 45-seconden-hysterese en fallback-Hold bij
  ontbrekende prijsdata.
- **Grid Rewards-heuristiek**: EV-laden buiten de goedkope zone wordt als
  vermoedelijke Grid Rewards behandeld; de batterij gaat op 0 W Hold.
- **Handmatige EV-boost**: standaard batterij Hold; nieuwe knop
  **Accu gebruiken voor deze sessie** laat de accu de EV tijdelijk ondersteunen.
- Prijs-Hold-instellingen in de EV-configuratie.

## [1.125.0] — 2026-12-09

### Toegevoegd

- **Fasebewuste batterij-hoofdruimteregeling**: de planner blijft EV-vermogen
  reserveren voor de toekomst, maar in het huidige kwartier gebruikt de
  runtime de werkelijke fasecurrenten en EV-stroom. Batterijlaadvermogen wordt
  begrensd door de echte resterende ruimte en mag ongebruikte EV-reservering
  benutten.
- Als de EV opschaalt en een fase dreigt te overbelasten, wordt eerst de
  batterijlaadstroom verlaagd; de EV wordt pas daarna door DLB teruggeschroefd.

## [1.124.0] — 2026-12-09

### Toegevoegd

- **EV-laadt-niet-vrijgave**: als Extern slim EV-laadvermogen verwacht maar de
  auto aantoonbaar 0 A blijft trekken, mag de batterij het gereserveerde
  zekeringvermogen na een instelbare tijd tijdelijk gebruiken. Zodra de EV
  echt laadt, grijpt de veiligheidslus of een nieuwe planning in.
- UI-instellingen voor vrijgave aan/uit en de wachttijd.

## [1.123.0] — 2026-12-09

### Gewijzigd

- HEMS stuurt de EV-laadstroom nooit meer tussen 0 en de ingestelde
  minimumstroom. Bij start gaat hij eerst naar de minimumstroom en pas daarna
  naar het hogere setpoint; waarden boven maximum worden begrensd.
- Tijdens een actieve DLB stuurt de EV-regelaar geen extra 0 A-opdracht meer;
  de veiligheidslus is dan leidend.
- Een onnodige 0 A-opdracht wordt overgeslagen als de auto al 0 A trekt.

## [1.122.0] — 2026-12-08

### Gewijzigd

- **DLB stapsgewijs naar 0 A**: bij overbelasting gaat de EV eerst terug naar de
  minimumlaadstroom (6 A). Pas als de zekering na de grace-tijd nog steeds
  overbelast is, gaat de EV naar 0 A. Dit voorkomt dat een net beginnende
  laadsessie direct wordt afgebroken.
- HEMS stuurt geen onnodige 0 A-opdracht meer wanneer de auto al 0 A trekt.

## [1.121.1] — 2026-12-08

### Opgelost

- De HA-ingress werd onbedoeld geblokkeerd door de nieuwe directe-API-guard,
  waardoor het dashboard geen gegevens meer kon laden. De guard blokkeert nu
  alleen de gepubliceerde directe poort (Host met `:8098`); de HA-ingress
  blijft werken.

## [1.121.0] — 2026-12-08

### Gewijzigd

- De Hold-drempel gebruikt niet meer het dagminimum, maar het **gemiddelde
  van de goedkoopste laadsessie tot de vertrektijd** van de auto. Tibber plant
  immers vóór vertrek voldoende energie in de goedkoopste kwartieren.
- Zonder vertrektijd of zonder benodigde laadenergie wordt geen Hold toegepast.
- De Hold-drempel blijft instelbaar als percentage boven dat gemiddelde.

## [1.120.0] — 2026-12-08

### Toegevoegd

- De HA-add-on publiceert de interne webpoort **8099/tcp** op hostpoort **8098** voor directe API-toegang.
- Nieuwe add-onoptie **`direct_api`** (standaard `false`). Directe requests
  worden geweigerd tenzij `direct_api` aan staat én een beheerderstoken is
  ingesteld. HA-ingress, localhost en de Supervisor-netwerken blijven werken.
- Documentatie voor tijdelijke directe API-toegang zonder SSH.

### Beveiliging

- Een gespoofte `X-Ingress-Path`-header vanaf een LAN-adres omzeilt de
  directe-API-beveiliging niet.

## [1.119.0] — 2026-12-08

### Toegevoegd

- **Batterij-Hold bij Extern slim laden**: wanneer de EV boven de minimum-SoC
  laadt in een kwartier dat meer dan een instelbaar percentage boven het
  dagminimum ligt, houdt de batterij zich op 0 W tot de EV stopt. Dit voorkomt
  dat de batterij de externe netbalancering/grid rewards tegenwerkt.
- **Expliciete Hold-modus** voor batterijen, los van release/standby:
  - Deye/Solis krijgen een 0 W-setpoint in remote mode;
  - Marstek gaat naar passieve 0 W (idle) in plaats van Auto/CT;
  - batterijgroepen sturen Hold naar elke unit.
- UI-instellingen voor Hold aan/uit en de prijsdrempel.

### Gewijzigd

- De veiligheidslus en DLB mogen Hold altijd overrulen.

## [1.118.0] — 2026-12-08

### Toegevoegd

- **Minimale EV-SoC per auto** (`minimum_soc_pct`). Wanneer de auto bij
  aansluiten onder deze grens zit, plant de planner direct laden op vol
  vermogen tot de minimale SoC, ongeacht de prijs. Dit volgt het gedrag van
  Tibber/externe slimladers en maakt de EV-belasting voorspelbaar voor de
  batterij- en zekeringplanning.
- Het EV-doel blijft daarna gewoon het normale doel-SoC; de minimumlading wordt
  als vaste last in de eerste geschikte kwartieren meegenomen.
- UI-veld **Minimale SoC (%)** in de auto-wizard en op de autokaart.

## [1.117.0] — 2026-12-08

### Gewijzigd

- Een **onhaalbare harde EV-deadline** maakt de MILP niet meer infeasible.
  De planner verlaagt het EV-doel naar zacht, meldt hoeveel energie maximaal
  beschikbaar is en lost daarna gewoon een haalbaar plan op.
- De veiligheidsheuristiek blijft als fallback bestaan voor andere
  onhaalbare harde constraints.

## [1.116.0] — 2026-12-08

### Gewijzigd

- **Extern slim** geeft bij activeren eenmalig vol EV-vermogen vrij. Zo blijft
  een eerdere HEMS-stroomlimiet de externe planner (Tibber) niet blokkeren.
  Daarna stuurt HEMS geen laadstroom meer; alleen de veiligheidslus mag nog
  ingrijpen.
- De EV-status toont expliciet of vol vermogen is vrijgegeven.

## [1.115.0] — 2026-12-07

### Toegevoegd

- **Optionele forecastlaag** met Open-Meteo, zonder API-key:
  - PV-forecast uit global tilted irradiance met systeemverlies en
    temperatuurcorrectie;
  - temperatuurforecast voor de warmtepomp;
  - uurwaarden worden lineair naar kwartieren geïnterpoleerd.
- **Locatie uit Home Assistant**: als `site.latitude`/`site.longitude` leeg zijn,
  haalt de runtime de locatie uit `GET /api/config` van de gedeelde
  HA-verbinding.
- **Cache en fallback**: laatste succesvolle forecast blijft geldig, met een
  waarschuwing bij een providerfout of stale data. Zonder forecast blijft de
  planner werken.
- **Forecaststatus** via `GET /api/forecast` en `GET /api/dev/forecast`,
  inclusief locatie, bron, leeftijd, waarschuwingen en PV-MAE/bias.
- **UI**: forecastinstellingen voor provider, locatie, PV-systeem,
  temperatuurcorrectie en status.

### Gewijzigd

- De planner gebruikt de forecast-PV voor volgende kwartieren; zonder
  bruikbare PV-forecast valt hij terug op het geleerde PV-profiel of 0 W.
- De warmtepomp gebruikt de voorspelde buitentemperatuur voor de eerste stap.

## [1.114.0] — 2026-12-07

### Toegevoegd

- **Zeven presets**: kosten, eigen zon, zelfvoorzienend, piek, comfort,
  back-up en accu sparen. Ze gebruiken dezelfde MILP-kern met een ander
  profiel.
- **Zelfvoorzienend** met een importboete; **back-up** met een reservevloer en
  geen batterij-export; **accu sparen** met vijfvoudige degradatiekosten.
- **Presetvergelijking**: `/api/plan/presets?days=1` draait alle presets op
  dezelfde historie en de UI toont een vergelijkingstabel.

### Gewijzigd

- De strategiekeuze in de UI en de API-labels zijn uitgebreid naar zeven
  presets.

## [1.113.0] — 2026-12-07

### Toegevoegd

- **Plannergezondheid in de UI**: modelstatus, confidence, baseload-MAE,
  plancoverage en kostenverschil op de Planning-pagina.
- **Model-API**: `GET /api/model-health` en `POST /api/model/rollback`.
- **Rollbackknop** in de plannergezondheid; alleen zichtbaar/actief voor
  beheerders en wanneer er een vorige modelversie is.

### Gewijzigd

- De planning-UI laadt na elk plan ook de modelgezondheid en evaluatie.

## [1.112.0] — 2026-12-07

### Toegevoegd

- **Plan-versus-werkelijkheid evaluatie**: vergelijkt per kwartier de geplande
  en werkelijke import, export, batterijstromen en kosten. Inclusief coverage,
  MAE per stroom en een kostenverschil.
- **API**: `/api/plan/evaluation` en `/api/dev/evaluation` voor het laatste
  opgeslagen plan.
- **Tests** voor volledige en gedeeltelijke evaluatie.

## [1.111.0] — 2026-12-07

### Toegevoegd

- **RAEDIAN-fasedetectie**: bij een 1-fase aansluiting bepaalt de plugin tijdens
  het laden automatisch op welke fase (L1/L2/L3) de stroom loopt en geeft die
  aan de planner door. De waarschuwing "fase van enkelfase-EV onbekend"
  verdwijnt daardoor na de eerste laadsessie, zonder handmatige configuratie.
- Een handmatige `ev.phase` blijft mogelijk en heeft voorrang op de
  automatische detectie.

## [1.110.0] — 2026-12-07

### Toegevoegd

- **Aansluitfase voor een enkelfase-laadpunt** (`ev.phase`): kies L1, L2, L3
  of onbekend. Hiermee kan de per-fase zekeringbewaking de EV op de juiste fase
  meenemen en verdwijnt de waarschuwing "fase van enkelfase-EV onbekend".
- Het veld staat onder **Instellingen → Laadpaal → Aansluitfase (bij 1-fase)**.

## [1.109.0] — 2026-12-07

### Gewijzigd

- **Deye/Solis 3-fase setup**: de wizard vraagt geen fasekeuze meer voor een
  3-fase omvormer. In plaats daarvan toont hij "3-fase (symmetrisch)"; bij
  Solis gebeurt dat zodra de preview een 3-fase model herkent.
- De fasekeuze voor Marstek blijft beschikbaar en heeft nu een duidelijke
  "Onbekend / niet gekozen"-optie; voor een 1-fase Solis heet het veld
  "Fase (alleen 1-fase)".

## [1.108.0] — 2026-12-07

### Toegevoegd

- **PV-profiel per woning**: het thuismodel leert nu ook een mediaan-PV-profiel
  per weekdag/weekend en kwartier, met dekking, MAE en piek. Met
  `optimizer.use_learned_pv_profile` kan dit optioneel als basis voor
  toekomstige kwartieren worden gebruikt; standaard uit.
- **EV-patronen per woning**: mediaan van sessie-energie, aankomsttijd en
  vertrektijd, plus betrouwbaarheid op basis van het aantal sessies.
- **Belastingcorrectie in de UI**: `tariffs.tax_correction` is nu in te stellen
  onder **Saldering en arbitrage**, met de opties geen, leverancier of onbekend.

### Gewijzigd

- **Fiscale guard is datumafhankelijk**: tijdens de salderingsperiode in 2026
  blijft batterij-export toegestaan. Pas na 2026 schakelt de planner
  batterij-export uit bij netladen zonder leverancierscorrectie.
- De drie configuraties zijn expliciet ondersteund: geen netladen, netladen
  zonder batterij-export, en netladen met batterij-export via
  `tax_correction = "supplier"`.

### Toegevoegd aan tests

- PV-profiel- en EV-patroontraining.
- Guard actief zonder saldering en inactief tijdens saldering.

## [1.107.0] — 2026-12-07

### Toegevoegd

- **HA App-optie `dev_api`** om de tijdelijke read-only dev-API met
  OpenAPI-specificatie veilig in te schakelen. De optie staat standaard uit en
  vereist een ingesteld `admin_password`; de App mapt dit naar `HEMS_DEV_API`
  en `HEMS_AUTH_TOKEN`.

### Gewijzigd

- De HA App-opties worden bij het starten doorgegeven aan `Settings.dev_api`.

## [1.106.0] — 2026-12-07

### Toegevoegd

- Dev-API-endpoints `/api/dev/samples` en `/api/dev/ev-sessions` om ruwe
  batterij-/thermiekinvoer en EV-sessies te exporteren. Deze data is nodig om
  de per-woning modellen voor batterij, thermiek en EV te kalibreren.

## [1.105.0] — 2026-12-07

### Toegevoegd

- **Per-woning baseloadmodel**: de planner leert uit het grootboek een
  mediaanprofiel per weekdag/weekend en kwartier (192 bins), met coverage,
  confidence, validatie-MAE en de status `insufficient`, `preliminary` of
  `ready`.
- Het model wordt versieerd opgeslagen in de `settings`-tabel; de vorige
  versie blijft bewaard voor rollback. Zonder voldoende data valt de planner
  terug op het vaste huishoudprofiel of de bestaande 14-daagse meting.
- De dev-API toont het actieve model in `/api/dev/snapshot`.

### Gewijzigd

- De planner ververst het per-woning model maximaal eens per 24 uur; een
  trainingsfout laat de planner veilig terugvallen.

### Toegevoegd aan tests

- Training, persistentie, rollback, onvoldoende data en runtimegebruik van het
  per-woning model.

## [1.104.0] — 2026-12-07

### Gewijzigd

- **Per-fase zekeringbewaking** in het MILP: een bekende enkelfase-batterij,
  -EV of -warmtepomp wordt op de juiste fase opgeteld, zodat het plan één fase
  niet kan overbelasten terwijl het totaal binnen de hoofdzekering blijft.
  Onbekende enkelfase-EV-fases slaan de per-fase optimalisatie veilig over met
  een waarschuwing.
- Fase-informatie wordt vanuit de assets naar `BatteryState`, `EvState` en
  `ThermalState` doorgegeven.

### Toegevoegd

- Tests voor een enkelfase-batterij op één fase en voor de
  onbekende-fasefallback.

## [1.103.0] — 2026-12-07

### Gewijzigd

- **Dynamische exportondergrens**: de wettelijke minimumvergoeding van 50% van
  het kale leveringstarief geldt nu ook voor dynamische contracten. Bij
  negatieve marktprijzen blijft het teken ongewijzigd.
- **Belastingcorrectie-guard**: zonder `tariffs.tax_correction = "supplier"`
  schakelt de planner batterij-export uit zodra netladen aanstaat. Zo wordt
  net→batterij→net zonder correctie voorkomen; het plan bevat een waarschuwing.

### Toegevoegd

- Tests voor de dynamische exportondergrens en voor de
  belastingcorrectie-guard.

## [1.102.0] — 2026-12-07

### Gewijzigd

- **Batterijmodel**: optionele aparte laad- en ontlaadrendementen. Zonder
  aparte waarden blijft `sqrt(efficiency)` gelden.
- **Terminalewaarde**: de optimizer kan energie die aan het einde van de horizon
  in de accu zit een waarde geven, zodat de accu niet onnodig leegloopt.
  Standaard leidt hij die waarde af uit de laatste vier kwartierprijzen; via
  `battery.terminal_value_eur_kwh` is dit overschrijfbaar of uit te zetten.
- Backtest en batterijaggregatie geven de nieuwe batterijparameters door.
- **HA App-manifest**: `ha-app/config.yaml` staat nu op dezelfde versie als de
  root-release, zodat de Supervisor een update kan aanbieden. Een test bewaakt
  deze consistentie.

### Toegevoegd

- Tests voor terminalewaarde en voor de SOC-trajectorie met gescheiden
  laad-/ontlaadrendementen.

## [1.101.0] — 2026-12-07

### Gewijzigd

- **Plannerinvoer**: het eerste kwartier gebruikt nu de gemeten PV en baseload.
  Voor volgende kwartieren gebruikt de planner een gemiddeld gemeten
  baseloadprofiel uit de laatste 14 dagen; zonder historie valt hij terug op het
  vaste profiel. PV blijft voorlopig 0 W zonder forecast.
- **Solver-time-out**: als HiGHS binnen de tijdslimiet een haalbare oplossing
  heeft, gebruikt de planner die incumbent met een expliciete waarschuwing in
  plaats van direct naar de heuristiek te vallen.

### Toegevoegd

- Tests voor actuele plannerinvoer, historisch baseloadprofiel, fallback zonder
  historie en time-out met/zonder haalbare incumbent.

## [1.100.0] — 2026-12-07

### Toegevoegd

- **Tijdelijke read-only dev-API** met OpenAPI-specificatie op
  `/api/dev/openapi.json`, alleen actief met `HEMS_DEV_API=1` én een
  beheerderstoken. De API is bedoeld voor data-inspectie tijdens de bouw en is
  standaard uit. Zie `docs/DEV_API.md`.
- **ADR-002 Adaptieve planner**: ontwerp voor een universele planner met
  per-woning kalibratie, een optionele forecastlaag met fallback, presets voor
  kosten/eigen zon/zelfvoorzienend/piek/comfort/back-up en een gefaseerde
  implementatie. Zie `docs/adr/ADR-007-adaptive-planner.md`.
- **Forecastbeleid** in `AGENTS.md`: voorspellingen zijn een optionele laag,
  mogen de runtime nooit blokkeren en moeten altijd een fallback hebben.

### Gewijzigd

- De API-documentatie noemt geen niet-bestaande `/api/forecast`-endpoint meer.
- README en architectuurdocumentatie verwijzen naar het nieuwe plannerontwerp
  en de tijdelijke dev-API.

## [1.99.2] — 2026-12-07

### Gewijzigd

- **Extern slim** rekent in de planning met het volledige EV-laadvermogen in
  plaats van een lager, regelbaar vermogen. Dit sluit aan op Tibber en
  vergelijkbare externe slimladers.
- Tijdens een aangesloten externe EV-sessie herberekent de planner de
  schatting binnen circa 60 seconden, zodat een externe start/stop of
  SOC-wijziging snel wordt meegenomen.

## [1.99.1] — 2026-12-07

### Toegevoegd

- **Laadvergoeding tijdelijk uitzetten/inschakelen** zonder de tarieven te
  wissen.
- **ERE-koppeling tijdelijk uitzetten/inschakelen** zonder de Joulo-token te
  wissen. In uitgezette toestand worden geen ERE-API-calls gedaan.

## [1.99.0] — 2026-12-07

### Toegevoegd

- **Laadvergoeding verwijderen** via de declaratie-instellingen. De vergoeding
  wordt uitgeschakeld en de tariefvelden worden gewist; bestaande sessies en
  rapporten blijven bewaard.
- **ERE-koppeling verwijderen** via de declaratie-instellingen. De Joulo-token
  wordt gewist en de koppeling wordt losgekoppeld.

## [1.98.2] — 2026-12-07

### Gewijzigd

- Het **laadplan** toont nu de volledige resterende EV-sessie in plaats van
  alleen het eerstvolgende aaneengesloten laadblok: alle toekomstige
  EV-kwartieren, totale energie, kosten, opbrengst en het laatste tijdstip.
- In **Extern slim** staat expliciet dat dit een schatting is en dat Tibber of
  de externe lader de uitvoering bepaalt.

## [1.98.0] — 2026-12-07

### Toegevoegd

- **EV-laadmodus `external` / “Extern slim”** voor extern beheerde slimme laders zoals Tibber.
  De planner modelleert nog steeds het EV-verbruik, de goedkoopste
  laadmomenten en de kosten, maar de HEMS stuurt geen laadstroom. De
  veiligheidslus/DLB mag wel ingrijpen.
- De Laadpaal-pagina heeft de knop **Extern slim** naast **Slim**.

## [1.97.0] — 2026-12-07

### Gewijzigd

- **Dynamisch laaddoel opnieuw opgebouwd**: vensterkeuze op vermeden kosten,
  haalbaarheidscheck vóór de solve, harde SOC-doelconditie in de MILP en
  automatische verlaging met reden als het doel niet haalbaar is.
- De UI toont het gevraagde en het eventueel verlaagde doel, inclusief de reden.
- **AGENTS.md**: de actuele planstatus en versie mogen automatisch worden
  bijgewerkt; wijzigingen aan de spelregels blijven goedkeuring vereisen.

## [1.96.5] — 2026-12-07

### Gewijzigd

- **AGENTS.md mag niet meer autonoom worden aangepast.** Een agent moet een
  concrete wijziging voorstellen en expliciet wachten op goedkeuring van de
  gebruiker. Zonder goedkeuring blijft het bestand ongewijzigd.

## [1.96.4] — 2026-12-07

### Documentatie

- **AGENTS.md** toegevoegd met veiligheidsregels, architectuur, pluginregels,
  de actuele planstatus en een verplicht updateproces voor AI-agents.
- Een test bewaakt dat de versie in AGENTS.md gelijk blijft aan de applicatie.

## [1.96.3] — 2026-12-07

### Gewijzigd

- De gecombineerde vermogensgrafiek gebruikt een vaste symmetrische
  vermogensas van **−17 tot +17 kW**. Alleen als een werkelijke waarde boven
  17 kW komt, schaalt de as verder mee.
- De prijsas start altijd op **0 ct** en heeft standaard een maximum van
  **50 ct**. Komt de duurste prijs boven 50 ct, dan schaalt het maximum mee.

## [1.96.2] — 2026-12-07

### Opgelost

- De MQTT-status- en testfuncties waren per ongeluk mee verwijderd met de oude
  forecastcode. Daardoor stopte de webinterface met een JavaScript-fout en
  bleef het dashboard op “Verbinden…” staan. Beide functies zijn hersteld.

## [1.96.1] — 2026-12-07

### Verwijderd

- **PV-, weer- en temperatuurvoorspellingen** zijn uit de runtime en uit de
  instellingen gehaald. De voorspelling-tab is nu een lege plaatshouder met
  uitleg.
- Geen Open-Meteo-, Forecast.Solar- of Solcast-aanroepen meer.
- Geen modelkwaliteit- of warmtepompforecast meer in de interface.
- De planner gebruikt voorlopig **0 W PV** en een vast baseloadprofiel.

De forecastingmodules, providerintegraties, tests en de bijbehorende
PVLib/scikit-learn-dependencies zijn verwijderd.

## [1.95.1] — 2026-12-06

### Opgelost

- **Weheat is weer zichtbaar als merk** in de warmtepompwizard. Nieuwe
  Weheat-installaties gebruiken achter de schermen de universele
  `homeassistant`-adapter en slaan de HA-credentials gedeeld op.
- Verduidelijkt dat Weheat zonder Home Assistant niet kan worden toegevoegd;
  SG-Ready of Modbus blijft het alternatief.

## [1.95.0] — 2026-12-06

### Toegevoegd

- **Meerdere Home Assistant-assets aan één adapter toevoegen** via
  **Apparaat toevoegen** op de universele HA-adapterkaart.
- **Automatische migratie** van `ha_bridge`, `weheat` en `ha_entity` naar de
  universele `homeassistant`-adapter. Bestaande assets en entitymappings
  blijven behouden; oude plugincategorieën worden niet meer als nieuwe
  koppeling aangeboden.
- De universele wizard ondersteunt slimme stekkers, warmtepompen, EV-laders
  en energiemeters.

### Nog niet af

- De automatische mapping is nog niet voor elk HA-apparaat perfect; afwijkende
  velden moeten via de configuratie worden aangepast.
- De oude pluginmodules blijven als compatibiliteitscode aanwezig.

## [1.94.0] — 2026-12-06

### Toegevoegd

- **Universele Home Assistant-adapter**: één HA-verbinding kan meerdere
  assets lezen, elk met een eigen entitymapping en services.
- Ondersteuning voor slimme stekkers, warmtepompen, EV-laders,
  energiemeters, PV en batterijen.
- De adapter leest alle benodigde HA-staten in één `/api/states`-call.

### Nog niet af

- De wizard voegt nog één asset per keer toe. Meerdere assets aan dezelfde
  adapter koppelen, oude `ha_bridge`/`weheat`/`ha_entity`-adapters migreren en
  de dubbele setupvelden verwijderen is fase 3.

## [1.93.0] — 2026-12-06

### Toegevoegd

- **Gedeelde Home Assistant-credentials** (`home_assistant.url`, `token`,
  `verify_tls`) voor auto-SoC, Weheat en de entiteitpicker. Bestaande
  adaptercredentials worden bij het laden gemigreerd en in de wizard
  vooringevuld.

### Opgelost

- **Geen PV-forecastaanroep zonder PV-dak.** Als alle dakprofielen ontbreken,
  worden providers zoals Solcast niet meer aangeroepen. Dat voorkomt
  nutteloze 429-fouten na het verwijderen van daken.

## [1.92.1] — 2026-12-06

### Verbeterd

- De Home Assistant-entiteitpicker hergebruikt de bestaande HA-URL en het
  token van de HA-bridge of Weheat-koppeling, bijvoorbeeld voor de auto-SoC.
  Je hoeft die gegevens niet opnieuw in te voeren.

## [1.92.0] — 2026-12-06

### Toegevoegd

- **Home Assistant-entiteitpicker** voor slimme stekkers: kies een bestaand
  HA-apparaat en map vermogen, energie en schakelaar.
- Ondersteuning voor `SET_ON_OFF` op HA-bridge-assets van het type
  `smart_plug`, inclusief `switch`/`light`/`fan`/`input_boolean`.
- Nieuwe documentatie in [docs/HA_ENTITY.md](docs/HA_ENTITY.md).

## [1.91.1] — 2026-12-06

### Documentatie

- README herschreven voor 1.91: Solis, Zigbee2MQTT, MQTT-export, meerdere
  PV-daken, sessiedetail en de actuele installatie- en configuratieopties.
- Status en beperkingen expliciet gemaakt, inclusief de nog niet op echte
  hardware geteste onderdelen.

## [1.91.0] — 2026-12-06

### Toegevoegd

- **Zigbee2MQTT-plugin** voor slimme stekkers, schakelaars en energiemeters.
- Leest `state`, `power`, `energy`, `voltage` en `current` uit
  `zigbee2mqtt/<friendly_name>`.
- Schakelen via `set_on_off` met bevestiging op het state-topic.
- Overzichtspaneel **Slimme stekkers en schakelaars** met state, vermogen,
  energie en aan/uit-knoppen.
- Kosten via het bestaande grootboek en de kwartierallocatie.

## [1.90.0] — 2026-12-06

### Toegevoegd

- **MQTT-export met Home Assistant Discovery** voor EV-laadpalen:
  vermogen, totale en dagelijkse energie, sessie-energie, sessiekosten, SOC,
  laadstatus en beschikbaarheid.
- Nieuwe instellingenpagina **Home Assistant** met broker, TLS, topics,
  publicatie-interval en een verbindingstest.
- De totale EV-energie komt uit het grootboek en is geschikt voor het
  Home Assistant Energy Dashboard.

## [1.89.0] — 2026-12-06

### Toegevoegd

- **Solis-plugin** voor S5- en S6-hybride omvormers, 1- en 3-fase, vanaf 2020.
- **Modbus TCP** via de S2-WL-ST WiFi/LAN-stick en **RS485** (9600 8N1)
  via een gateway.
- Read-only standaard; **Remote Dispatch** pas na detectie van
  `34502 = 0xAA55` en expliciete opt-in.
- Moderne besturing via 44100/44105 met failsafe, heartbeat, readback en
  nette release; oude S5-RC alleen als expliciet experimenteel profiel.
- Meetwaarden voor PV, batterij, net, temperatuur, SoC en energietellers.
- Setupwizard, preview, diagnose en een testdocument in
  [docs/SOLIS.md](docs/SOLIS.md).

### Opmerking

De plugin is nog niet op echte Solis-hardware getest. De preview en
read-only modus zijn veilig; Remote Mode staat standaard uit tot een tester
de 500 W-test en de failsafe-test heeft doorlopen.

## [1.88.0] — 2026-12-06

### Opnieuw ontworpen

- **Sessiedetail**: compacte samenvatting, vermogen/SoC-grafiek, een
  fase-tabel met alleen start/pauze/vermogenswijzigingen/gaten en daaronder
  ingeklapte ruwe metingen.
- De detailweergave klapt over de volle breedte open zodra een sessie wordt
  gekozen.

## [1.87.0] — 2026-12-06

### Toegevoegd

- **Voertuig en auto-SoC in laadsessies.** Nieuwe sessies krijgen de naam van
  de actieve auto en de live SoC bij elke meting; de detailtabel toont daardoor
  de SoC per kwartier in plaats van alleen streepjes.

### Gewijzigd

- De sessie-KPI’s staan in een eigen paneel en lege sessies worden niet meer
  getoond of meegeteld.

## [1.86.0] — 2026-12-06

### Gewijzigd

- **Laadsessie-KPI's gebundeld** in een eigen paneel “Huidige en laatste
  sessie”, zodat de Laden-pagina een rustiger en logischer verticale opbouw
  heeft.
- **Lege laadsessies worden niet meer getoond of meegeteld**: sessies met
  vrijwel 0 kWh worden uit de lijst, totalen en declaraties gefilterd.

## [1.85.1] — 2026-12-06

### Gewijzigd

- **Modelkwaliteit** in de voorspellingsinstellingen heet nu expliciet
  **baseload van de woning**; het is niet alleen de warmtepomp.
- **Verwachte warmtepomp-elektriciteit** is verplaatst naar de Warmtepomp-tab
  (kaart “Vandaag”), waar hij inhoudelijk hoort.

## [1.85.0] — 2026-12-06

### Opgelost

- **Solcast 429 Too Many Requests** door every MPC-run opnieuw op te vragen.
  Solcast-resultaten worden nu **6 uur per site gecacht**; bij een 429 wordt de
  site een uur overgeslagen en waar mogelijk de cache gebruikt.
- Foutmeldingen van Solcast bevatten geen API-key meer; er wordt alleen nog
  `HTTP 429` of het fouttype gemeld.
- Bij een mislukte Solcast-site valt de voorspelling terug op het fysieke
  PVLib-model in plaats van stil 0 W te gebruiken.

## [1.84.0] — 2026-12-06

### Toegevoegd

- **Solcast-site-id per PV-dak.** Meerdere daken kunnen nu elk hun eigen
  Solcast-site gebruiken; de afzonderlijke siteforecasts worden opgeteld.
  De Solcast-API-sleutel blijft globaal.

## [1.83.1] — 2026-12-06

### Opgelost

- In de PV-wizard worden bij bron **Solcast** de niet-relevante dak- en
  locatievelden verborgen. Solcast gebruikt alleen de API-sleutel en site-id.

## [1.83.0] — 2026-12-06

### Gewijzigd

- **Dynamische saldering staat nu standaard aan** voor nieuwe configuraties.
  Bestaande configuraties kunnen de optie nog uitzetten.
- De actuele-prijskaart zegt nu expliciet **“saldering niet actief voor
  dynamisch contract”** wanneer alleen de algemene salderingsschakelaar aan
  staat. Zo is het verschil tussen terugleveren en salderen direct zichtbaar.

## [1.82.1] — 2026-12-06

### Opgelost

- Een configuratie met **alleen weer** (zonder PV-dak) blijft nu echt leeg;
  de oude scalaire PV-velden worden alleen nog gemigreerd wanneer de
  `arrays`-sleutel volledig ontbreekt.

## [1.82.0] — 2026-12-06

### Opnieuw ontworpen

- **Voorspellingspagina begint leeg** zolang er geen PV-dak is geconfigureerd.
- **PV- of weerwizard** in dezelfde stijl als de apparaatwizard:
  type → bron → gegevens → controleren/opslaan.
- Meerdere daken blijven mogelijk via dezelfde wizard; bestaande daken kunnen
  worden gewijzigd of verwijderd.
- De losse bron-, locatie- en Solcast-velden zijn uit de hoofdweergave gehaald;
  ze zitten nu in de wizard. De modelkwaliteit verschijnt pas als er een
  PV-installatie is geconfigureerd.

## [1.81.0] — 2026-12-06

### Gewijzigd

- **Salderingsopties staan nu in Contract & tarief**, niet alleen in de
  setup-wizard. Je kunt de jaarlijkse saldering, dynamische saldering en
  wettelijke terugleververgoeding later aanpassen.
- De uitleg maakt duidelijk dat dynamische saldering per kwartier wordt
  benaderd en dat de optimizer laadrendement en degradatiekosten meeweegt.
  Voor 2026 kan hiermee een goedkope inkoop/duurdere teruglevering als
  arbitrage worden gepland.

## [1.80.0] — 2026-12-06

### Opnieuw gebouwd

- **Voorspellingspagina met PV-installaties**: elk dak of elke dakrichting
  krijgt een eigen kaart met naam, kWp, helling, oriëntatie en systeemverlies.
  Dakken kunnen via een wizard worden toegevoegd, gewijzigd en verwijderd.
- De PVLib-voorspelling telt de aparte daken op; bij een provider die maar één
  siteforecast levert, wordt een waarschuwing getoond.
- **Modelkwaliteit** toont de gemiddelde afwijking, volledigheid, gaten,
  verdachte pieken en een dagelijkse vergelijking tussen werkelijk en verwacht.
- **Historische buitentemperatuur** uit de warmtepomp wordt als feature
  gebruikt; voor alleen-lezen pompen is er een aparte warmtepompforecast.

## [1.79.0] — 2026-12-06

### Toegevoegd

- **Historische buitentemperatuur in de baseload-training**: de warmtepomp-
  buitenmeting wordt per kwartier opgeslagen en als feature gebruikt in plaats
  van een vaste 12 °C.
- **Aparte warmtepompforecast** voor alleen-lezen warmtepompen, met een eigen
  reeks en een samenvatting in de Voorspelling-tab.
- **Modelkwaliteit** in de Voorspelling-tab: gemiddelde afwijking, volledigheid,
  gaten, verdachte baseloadpieken en een dagelijkse vergelijking tussen
  werkelijk en verwacht verbruik.

## [1.78.0] — 2026-12-06

### Opgelost

- **De onderste “Configuratie opslaan”-knop werkte niet op veel tabbladen.**
  De browser blokkeerde het submit-event door verborgen invoervelden; de
  formuliervalidatie staat nu uit en beide opslaanknoppen gebruiken dezelfde
  opslaglogica.

### Toegevoegd

- **Prioriteiten-tab** in de instellingen. De energieprioriteit (EV eerst /
  Accu eerst) is verplaatst van Laadpaal naar deze tab en geldt voor
  PV-overschot en zekeringbewaking.

## [1.77.0] — 2026-12-06

### Gewijzigd

- **De veiligheidsmarge is nu overal `grid.safety_margin_a`.** De dubbele
  `safety.fuse_margin_a` is verwijderd; oude configuraties worden gemigreerd.
- **De voorspellende zekeringbewaking respecteert de energieprioriteit.** Staat
  de EV bovenaan, dan wordt de batterijlaadstroom verlaagd; staat de accu
  bovenaan, dan wordt de EV teruggeschroefd.
- **DLB-herstel is gecontroleerd:** na een ingreep blijft de EV 30 seconden
  verlaagd voordat hij weer mag opschalen. Dit voorkomt pendelen tussen
  volladen, uitschakelen en opnieuw inschakelen.

## [1.76.0] — 2026-12-06

### Opgelost

- **De veiligheidsmarge in de instellingen werd genegeerd.** De veiligheidslus
  gebruikte `safety.fuse_margin_a` in plaats van `grid.safety_margin_a`; bij
  een ingestelde marge van 0 bleef de grens dus 24 A. Nu is één marge leidend
  en geldt bij 25 A en marge 0 ook echt 25 A.
- **EV en batterij konden samen de zekering overschrijden voordat de DLB
  reageerde.** De EV-stroom wordt nu vóór het batterijladen begrensd op basis
  van het geplande batterijvermogen, verwacht huisverbruik en PV. Zo wordt de
  EV al teruggeschroefd voordat de batterij op vol vermogen begint.

## [1.75.0] — 2026-12-05

### Toegevoegd

- **Verwachte PV-opbrengst** als aparte lijn in het kleine en volledige
  vermogensplan, met eigen legenda-item en kleur. De waarde komt uit
  `pv_w` van het plan; bij geen PV-configuratie is de lijn vlak op 0.
- De **zon**-legenda is ook in de volledige grafiek zichtbaar.

## [1.74.1] — 2026-12-05

### Opgelost

- **De knop "Accu/omvormer toevoegen" op de batterijpagina toonde alleen
  hybride omvormers** (Deye). De pagina filtert nu op zowel `battery` als
  `hybrid_inverter`, zodat ook thuisbatterijen zoals Marstek in de wizard
  verschijnen.

## [1.74.0] — 2026-12-05

### Gewijzigd

- **Per-fase zero-export is nu opt-in** (`battery.zero_export_per_phase`,
  standaard `false`). Zero-export regelt standaard op het totale netvermogen;
  tussen fasen salderen blijft mogelijk. De veiligheidslus blijft per fase
  bewaken.
- Het faseplafond in de setpointverdeler gebruikt nu dezelfde
  veiligheidsmarge als de DLB (`fuse_a − safety.fuse_margin_a`), zodat planner
  en veiligheidslaag niet met verschillende zekeringwaarden rekenen.

## [1.73.0] — 2026-12-05

### Toegevoegd

- **Marstek Venus-plugin** voor de lokale Open API (UDP) en Modbus TCP/RTU.
  Leest SOC, vermogen, capaciteit, temperatuur en energietellers en kan de accu
  via Passive/forced mode aansturen. De Venus E 3.0 is het referentiemodel; de
  plugin heeft defaults voor de hele Venus-familie.
- **Meerdere batterijen** als één batterijgroep: `battery.asset_ids`,
  geaggregeerde `BatteryState`, setpointverdeling over de units en een
  dead-man die alle units release't.
- **Fase per batterij** (`AssetConfig.phase`): de veiligheidslus en de
  zero-export grijpen per fase in; een enkelfase-unit op L1 wordt niet langer
  als drie fasen behandeld.
- **Netregelingkeuze** `battery.grid_control`: `hems` (standaard),
  `marstek_ct` of `hybrid`, met `on_control_loss` voor de veilige terugval.
- Marstek-velden in de setupwizard: fase, batterijspecificaties, besturing en
  netregeling.

### Gewijzigd

- De veiligheidslus rekent batterijcorrecties per unit en per fase in plaats
  van met één batterij en `phases × 230 V`.
- De zero-exportregelaar kan bij meerdere units per fase bijsturen.
- De dead-man stuurt alle batterij-assets in de groep naar 0 W.

## [1.54.2] — 2026-12-03

### Gewijzigd

- De duur van de **12 kW-test** is instelbaar van 5 seconden tot 5 minuten
  (standaard 30 s), via het veld **12 kW duur (s)** in de Deye-diagnostiek.

## [1.73.0] — 2026-12-05

### Opgelost

- Het dynamische laaddoel werd bij **Maximale zelfconsumptie** automatisch
  ingeschakeld, ook wanneer de instelling uit stond. Het is nu volledig
  afhankelijk van **Dynamisch laaddoel → Inschakelen**.
- Een verlopen laaddoel (eindtijd al voorbij) wordt niet meer in de
  planningsstatus getoond.

## [1.72.0] — 2026-12-05

### Gewijzigd

- **Prijs- en vermogensgrafieken tonen nu de volledige geldige horizon** in
  plaats van de eerste 96 kwartieren. Ze lopen door tot de laatste echte
  marktprijs; alleen een fallbackgat vóór die laatste prijs blijft zichtbaar.
- Het kleine vermogensplan toont de volledige planhorizon in plaats van alleen
  de eerste 24 uur.

## [1.71.0] — 2026-12-05

### Verwijderd

- **`optimizer.horizon_h` is volledig verwijderd** uit het instellingenscherm,
  het configuratiemodel en de documentatie. De planner plant tot de laatst
  bekende marktprijs met een interne veiligheidslimiet van 48 uur.
- Oude configuraties met `horizon_h` blijven gewoon laden; de waarde wordt bij
  het laden genegeerd en bij de volgende opslag verwijderd.

## [1.70.0] — 2026-12-05

### Gewijzigd

- **De planningshorizon stopt nu bij de laatst bekende marktprijs** in plaats
  van altijd de ingestelde horizon vol te plannen met terugvalprijzen. Vóór de
  publicatie plant hij tot middernacht; zodra de prijzen van morgen bekend
  zijn, schuift de horizon automatisch door. De ingestelde horizon blijft het
  maximum.

## [1.69.0] — 2026-12-05

### Toegevoegd

- **Handmatige batterijmodi** op de planningspagina: **Auto**, **Laden (max.)**
  en **Ontladen (max.)**. Ze overrulen tijdelijk de planner, gebruiken het
  maximale laad-/ontlaadvermogen en stoppen automatisch op max.-SOC of
  reserve-SOC. Alleen beheerders kunnen ze inschakelen; de veiligheidslaag
  blijft actief. Na een herstart staat de modus weer op Auto.

## [1.68.0] — 2026-12-05

### Gewijzigd

- Het dynamische laaddoel krijgt nu een minimale **laadtijd van één uur**
  vóór de start van het dure venster. Een venster dat over één of twee
  kwartieren begint wordt niet meer als doel gekozen.
- De waarde van het laaddoel is verhoogd van 0,02 naar 0,10 €/kWh, zodat de
  accu binnen de goedkope kwartieren daadwerkelijk wordt gevuld in plaats van
  op een lage SOC te blijven. De prijsgrens tegen duur laden blijft actief.

## [1.67.0] — 2026-12-05

### Opgelost

- **Het dynamische laaddoel koos een duur venster dat al bijna begon.** Daardoor
  werd een onhaalbaar doel opgelegd en laadde de accu maar heel kort. De planner
  kiest nu alleen een doelvenster waarvoor vóór de start voldoende kwartieren
  beschikbaar zijn om de accu op het doel te laden. Bestaat zo'n venster niet,
  dan wordt geen onhaalbaar doel opgelegd.

## [1.66.1] — 2026-12-05

### Opgelost

- **`renderBatteryStatus is not defined`** na het hernoemen van de
  plannerstatusfunctie.
- De plannerstatus toont nu **lokaal eigen verbruik · CT-loop** wanneer de
  Deye in lokale zero-exportmodus staat, in plaats van ten onrechte “hold”.

## [1.66.0] — 2026-12-05

### Gewijzigd

- De Systeemstatus toont nu de **planner-modi** in plaats van de losse
  batterijregel en het batterijplan: **Planner batterij**, **Planner EV** en
  **Planner warmtepomp**, met het geplande vermogen en de planreden. De
  batterijregeling blijft zichtbaar voor de controllerstatus.

## [1.65.0] — 2026-12-05

### Opgelost

- **Day-aheadprijzen werden na de publicatie niet opnieuw opgehaald.** De
  prijzen werden alleen bij de start geladen. De MPC-lus ververst nu elke
  5 minuten zolang er terugvalprijzen zijn (anders volgens het normale
  optimizerinterval), zodat nieuwe prijzen tussen 13:00 en 15:00 snel
  beschikbaar komen.
- **Terugvalprijzen zijn nu grijs** in de kwartierprijsgrafiek, met een
  legenda-item en tooltip. Ze zien er niet meer uit als geldige goedkope of
  dure marktprijzen.

## [1.64.0] — 2026-12-05

### Toegevoegd

- **Lezers- en beheerdersrol.** Zonder beheerderslogin is de app volledig
  leesbaar: dashboard, planning, kosten, laadsessies en warmtepomp. De
  instellingen-tab is verborgen en alle schrijfacties (configuratie, plannen,
  EV-aansturing, batterij, diagnosetests) worden door de API met `403`
  geweigerd.
- **Beheerderslogin** via de knop **Beheerder** in de topbalk. De beheerderscode
  komt uit `HEMS_AUTH_TOKEN` (Docker) of de nieuwe HA-optie `admin_password`.
- De HA-App heeft weer `panel_admin: false`, zodat gewone HA-gebruikers de data
  kunnen lezen; zij kunnen niets wijzigen. Home Assistant-Ingress geeft geen
  gebruikersidentiteit door, daarom is de beheerdersrol een aparte code.

## [1.63.0] — 2026-12-05

### Gewijzigd

- De Home Assistant App is nu **alleen zichtbaar voor HA-beheerders**
  (`panel_admin: true`). Gewone HA-gebruikers kunnen de app niet openen en dus
  geen instellingen wijzigen.
- De losse toegangscode blijft alleen bestaan voor standalone/Docker. Voor de
  HA-App is geen apart account nodig; Home Assistant regelt de toegang.

## [1.62.0] — 2026-12-04

### Opnieuw gebouwd

- **Kosten-tab** met periodekeuze **Dag / Week / Maand / Jaar**, vooruit/terug
  navigeren, datumpicker en vergelijking met de vorige periode.
- Nieuwe KPI's voor netto totaal, energie, vaste kosten, eigen zon en verschil
  met de vorige periode.
- Kostenverloop met klikbare balken, metric-keuze (netto/import/export),
  vergelijkingslijn en hover-details.
- Verdeling per apparaat, inzichten (duurste/goedkoopste periode, grootste
  kostenpost) en een sorteerbare periodetabel met doorklik naar dagdetail.
- Dagdetail met duurste kwartieren en toerekening per apparaat.
- Benchmark en tariefopbouw verplaatst naar **Analyse**.
- Nieuwe API's `GET /api/ledger/overview` en `GET /api/ledger/day`.

## [1.61.0] — 2026-12-04

### Verwijderd

- De tijdelijke **Sessies samenvoegen**-knop, het bijbehorende API-endpoint,
  de merge-module en de test zijn na de eenmalige opschoning weer verwijderd.

## [1.60.0] — 2026-12-04

### Tijdelijk toegevoegd

- **Sessies samenvoegen** op de laadsessiepagina: voegt gefragmenteerde
  sessies van dezelfde lader samen wanneer ze maximaal 10 minuten uit elkaar
  liggen en de meterstand doorloopt. Dit is een eenmalige opschoonactie; de
  knop, het endpoint en de merge-module worden na gebruik weer verwijderd.

## [1.59.0] — 2026-12-04

### Opgelost

- **RAEDIAN-laadsessies splitsten bij elke afwijkende statuscode.** Alleen
  status `0x00` (idle/losgekoppeld) beëindigt nu de sessie; pauze-, afgerond- en
  onbekende statussen houden dezelfde sessie open. Een sessie wordt dus pas
  afgerond wanneer de lader echt losgekoppeld is.

## [1.58.0] — 2026-12-04

### Gewijzigd

- **Warmtepomp-dagkWh** worden nog steeds uit de vermogensentiteit berekend.
  Daarnaast gebruikt de API nu de cumulatieve `electricity_used`-entiteit als
  controle: de dagwaarde is het verschil tussen de laatste stand en de stand om
  lokale middernacht. De Weheat-teller hoeft dus **niet** gereset te worden.
  Bij een teller-reset of onmogelijke waarde valt de app terug op de
  vermogensreeks.

## [1.57.0] — 2026-12-04

### Opgelost

- **Warmtepomp-dagkosten en -kWh konden onmogelijk hoog uitvallen** (bijv.
  honderden euro's en 1300 kWh op één dag). De API controleert nu of het
  dagverbruik boven het fysieke maximum van de pomp ligt; zo ja, dan worden
  kWh en kosten opnieuw berekend uit de gemeten vermogensreeks en de
  kwartierprijzen. Ook de dag-COP gebruikt nu alleen de metingen van vandaag.

## [1.56.0] — 2026-12-04

### Opgelost

- **Dynamisch laaddoel laadde tegen vrijwel elke prijs.** De target-penalty was
  0,50 €/kWh en domineerde daarmee de echte energieprijs en het
  rendementsverlies; daardoor kon de accu vlak vóór een duur kwartier nog tegen
  90-100 ct worden volgeladen. De penalty is nu een zachte 0,02 €/kWh.
- **Targetladen is begrensd tot de goedkoopste kwartieren** die nodig zijn om
  het doel te halen, rekening houdend met laadvermogen en kwartierduur. Zijn er
  onvoldoende goedkope kwartieren, dan blijft het doel onvervuld en wordt het
  verbruik in de dure periode geaccepteerd in plaats van duur ingekocht.

## [1.55.0] — 2026-12-04

### Gewijzigd

- **Home Assistant-configuratie opgeruimd**: alleen `log_level` en
  `safe_mode` blijven over. Alle energie-instellingen horen in de app-wizard;
  de oude HA-opties werden na de eerste installatie toch genegeerd.
- **Veilige modus** (`safe_mode`): de app leest en plant wel, maar blokkeert
  alle schrijfcommando's — batterij, EV, warmtepomp, Remote Mode,
  diagnosetests en noodfallbacks. De status verschijnt als **veilige modus ·
  alleen lezen** in de Systeemstatus.

## [1.54.1] — 2026-12-03

### Opgelost

- De knop **Test 12 kW (30 s)** in de Deye-diagnostiek was niet aan de
  click-handler gekoppeld en deed daarom niets.

## [1.54.0] — 2026-12-03

### Verwijderd

- De tijdelijke **testzekering/Testgrens**-functie is verwijderd; de fysieke
  zekering en veiligheidslaag blijven zoals ze waren.

### Toegevoegd

- **Test 12 kW (30 s)** in de Deye-diagnostiek. De omvormer laadt 30 seconden
  met het aangevraagde vermogen (tot 12 kW, begrensd door het Deye-maximum en
  de SOC-grenzen), ook wanneer Remote Mode/batterijbesturing actief is. Daarna
  wordt het setpoint weer op 0 gezet; de veiligheidslaag blijft actief.

## [1.52.1] — 2026-12-03

### Toegevoegd

- **Acknowledge-knop (×) bij planwaarschuwingen** op de planningspagina.
  Weggeklikte planmeldingen blijven verborgen zolang dezelfde melding
  terugkomt; verdwijnt de melding, dan wordt de onthouding gewist.

## [1.52.0] — 2026-12-03

### Gewijzigd

- **Dynamisch-laaddoelwaarschuwingen staan niet meer in de systeembanner.**
  Ze horen bij het plan en verschijnen nu in een apart waarschuwingsblok op de
  planningspagina. Zo blijven operationele storingen in de banner staan.
- **Weggeklikte systeemwaarschuwingen blijven weg** na een herlaadbeurt of
  update zolang dezelfde waarschuwing actief is; verdwijnt hij, dan wordt de
  onthouding gewist. Nieuwe waarschuwingen verschijnen weer.

## [1.51.2] — 2026-12-03

### Toegevoegd

- **Hover-tooltips op de planningsgrafieken** met tijd, inkoop-/verkoopprijs,
  net, batterij, EV, warmtepomp, zon, baseload, SOC en planreden. Zo kun je de
  exacte waarden van elk kwartier lezen zonder de tabel te openen.

## [1.51.1] — 2026-12-03

### Gewijzigd

- De verwachte **batterij-SoC** is nu ook zichtbaar in het kleine
  vermogensplan (paarse lijn) en beide grafieken tonen de begin- en eind-SoC
  als label. De legenda vermeldt SoC expliciet.

## [1.51.0] — 2026-12-03

### Toegevoegd

- **Stroomprijs in de planningsgrafieken**: een gestippelde prijslijn met
  rechteras in ct/kWh, plus legenda-item. Zo kun je in één oogopslag zien of
  laden, ontladen en export op de juiste prijsmomenten vallen.

## [1.50.1] — 2026-12-03

### Gewijzigd

- De generieke zero-exportregelaar is een **aparte module** en draait alleen
  als hij is ingeschakeld én de batterij geen lokale CT-lus gebruikt. Staat hij
  uit of gebruikt de omvormer zijn eigen zero-export, dan is er geen
  achtergrondtaak en geen rekenwerk. Bij het live wijzigen van de instelling
  start/stopt de taak automatisch.

## [1.50.0] — 2026-12-03

### Toegevoegd

- **Generieke battery-zero-exportregeling** (`battery.zero_export_enabled`)
  voor batterijen zonder eigen CT/zero-exportlus. De regelaar leest de
  P1-meter, corrigeert het batterijsetpoint met een dode band en gain, en is
  alleen actief in kwartieren zonder geplande export of netlading. SOC- en
  vermogensgrenzen blijven leidend; Deye met lokale self-consumption slaat de
  generieke regelaar over.

## [1.49.0] — 2026-12-03

### Gewijzigd

- **Maximale zelfconsumptie exporteert de batterij niet meer.** De strategie had
  alleen een exportboete; bij hoge prijzen kon de accu alsnog verkopen. Nu geldt
  een harde grens: alleen PV-overschot mag naar het net, de accu niet. PV-over-
  schot kan dus nog steeds worden teruggeleverd.
- **Maximale zelfconsumptie gebruikt automatisch het dynamische laaddoel** om
  vóór een dure periode in de goedkoopste uren bij te laden. Dat gebeurt alleen
  als netladen is toegestaan en de fiscale bevestiging aan staat; met een
  maximale laadprijs kun je duur netladen begrenzen.

## [1.48.0] — 2026-12-03

### Opgelost

- **Een degraded Deye-controller werd niet opnieuw opgebouwd.** Alleen een
  ontbrekende controller werd hersteld; een controller in `degraded`/`offline`
  bleef staan tot een handmatige herstart. Zolang de controller niet
  beschikbaar is, wordt de identiteit opnieuw gelezen en wordt de controller
  vers aangemaakt.

### Toegevoegd

- **Batterijregeling** in de Systeemstatus: `besturing uit`, `niet gereed` met
  reden, `degraded` met fout, of `gereed`. Zo zie je meteen of de batterij
  überhaupt aangestuurd kan worden.

## [1.47.0] — 2026-12-03

### Toegevoegd

- **Batterijstatus en batterijplan** in de Systeemstatus op het dashboard:
  werkelijke laad-/ontlaadstand met SOC, en wat de planner voor het huidige
  kwartier stuurt. Bij meer dan 200 W verschil staat er **wijkt af**, anders
  **komt overeen**. Zo zie je direct of de omvormer het plan volgt.

## [1.46.4] — 2026-12-03

### Opgelost

- **Na een update bleef de Deye-besturing soms weg tot een handmatige
  herstart.** De identiteit werd 60 seconden gecacht; als de eerste meting na
  de update nog geen gesloten netrelais zag, werd de controller niet aangemaakt
  en pas na de cacheperiode opnieuw geprobeerd. Zolang de controller ontbreekt,
  wordt de identiteit nu bij elke poll opnieuw gelezen, zodat Remote Mode
  meteen aansluit zodra de omvormer klaar is.

## [1.46.3] — 2026-12-03

### Gewijzigd

- Dezelfde gegroepeerde opbouw als Thuisbatterij nu ook voor **Woning en net**,
  **Laadpaal**, **Optimizer** en **Voorspelling**: kop met uitleg, apparaatkaarten
  bovenaan waar van toepassing, daarna groepen met korte toelichting.
- Warmtepomp en PV hebben nu dezelfde kopstijl.

## [1.46.2] — 2026-12-03

### Gewijzigd

- **Thuisbatterij-instellingen gegroepeerd**: eerst de apparaatkoppeling, daarna
  **Batterijgedrag**, **Terugleveren en netladen** en **Dynamisch laaddoel**.
- Het dynamische laaddoel klapt pas open als het is ingeschakeld; de velden
  voor venster, marge, maximumprijs en EV zijn anders verborgen.
- Kortere, duidelijkere labels en extra uitleg over reserve-SOC, netladen en
  terugleveren.

## [1.46.1] — 2026-12-03

### Gewijzigd

- De instellingentab **EV-laden** heet nu **Laadpaal**.

## [1.46.0] — 2026-12-03

### Gewijzigd

- **Apparaten toevoegen per tab** in plaats van via een aparte
  Apparaten & adapters-ingang: netmeter/slimme stekkers onder Algemeen,
  accu/omvormer onder Batterij, laadpaal onder EV-laden, warmtepomp onder
  Warmtepomp en PV-omvormers zonder accu onder de nieuwe tab **PV**.
- Elke tab gebruikt dezelfde “huidige setup”-kaart en wizard als Contract &
  tarief: de categoriestap vervalt en de wizard opent direct bij merk/verbinding.
- **Apparaten & adapters** staat niet meer in het menu; handmatige adapters en
  ruwe diagnostiek zijn bereikbaar via **Geavanceerd** onder Algemeen.
- PV met een accu hoort onder **Batterij**; dat staat ook als uitleg in de PV-tab.

## [1.45.1] — 2026-12-03

### Opgelost

- **Een plan zonder batterij werd niet automatisch herzien.** Als de eerste
  optimalisatie draaide voordat Deye `SET_POWER` beschikbaar was, bleef dat plan
  tot de volgende 15-minutenrun staan. De runtime onthoudt nu dat de batterij
  ontbrak en probeert binnen 60 seconden opnieuw zodra de besturing beschikbaar
  is.

## [1.45.0] — 2026-12-03

### Toegevoegd

- **Automatische 1/3-fasewissel** (`ev.auto_phases`) voor PV, PV+min en Snel.
  De lader kiest 3 fase zodra het PV-overschot de 3-fase minimumstroom haalt en
  valt daaronder terug op 1 fase, zodat ook bij weinig zon geladen kan worden.
  Slim blijft de handmatige/fallback-fase gebruiken omdat het plan met vaste
  fase rekent.

### Gewijzigd

- De DLB-graceperiode is verhoogd van 3 naar **8 seconden**: de lader krijgt
  langer de tijd om een stroomverlaging te volgen voordat de batterijlaadstroom
  wordt verlaagd.

## [1.44.0] — 2026-12-03

### Toegevoegd

- **DLB-terugkoppeling op de EV-lader.** De veiligheidslaag controleert na een
  EV-verlaging of de lader daadwerkelijk volgt. Volgt hij niet binnen
  `safety.ev_throttle_grace_s` (standaard 3 s), dan wordt eerst de
  **batterijlaadstroom** verlaagd; pas daarna worden niet-kritieke lasten
  afgeschakeld en als laatste redmiddel de batterij ontladen. Zo blijft de
  hoofdzekering beschermd zonder dat de batterij onnodig wordt leeggetrokken.

## [1.43.3] — 2026-12-03

### Opgelost

- **Na een update/start kon de batterij buiten de planning vallen.** De eerste
  optimalisatie wachtte alleen op een online batterij, niet op een beschikbare
  `SET_POWER`-besturing (Deye Remote Mode). De planner maakte dan een plan
  zonder batterij; de omvormer ging lokaal self-consumen. De start wacht nu op
  de besturing en een plan zonder batterij wordt binnen 60 seconden opnieuw
  geprobeerd. Ook verschijnt een waarschuwing als de batterij om deze reden
  niet in het plan zit.

## [1.43.2] — 2026-12-03

### Gewijzigd

- De auto-wizard maakt onderscheid tussen **Doel-SoC fallback** (stap 1) en de
  optionele **Target-SoC-sensor** (stap 2). Een verse HA-target overschrijft de
  fallback; ontbreekt of veroudert de sensor, dan blijft de fallback gelden.

## [1.43.1] — 2026-12-03

### Gewijzigd

- De HA-entiteiten in de auto-wizard zijn nu **dropdowns** in plaats van
  tekstvelden. De lijst wordt gevoed door de HA-bridge (82 entiteiten in de
  praktijk) en is per veld gefilterd: `%`/battery voor SoC en target, `km`/
  distance voor range, binary sensors voor de stekker. Een bestaande of
  afwijkende entiteit blijft als “Huidig”-optie selecteerbaar.

## [1.43.0] — 2026-12-03

### Toegevoegd

- **Auto-profielen onder Instellingen → Auto's**, met een wizard voor naam,
  capaciteit, doel-SoC, HA-entiteiten (SoC/range/target/stekker) en een
  weekschema per dag. Werkdagen en weekend zijn met één knop te vullen.
- **Actieve auto** in de EV-tab; bij een geconfigureerde stekker-entiteit wordt
  de auto automatisch actief zodra hij aangesloten is.
- **Laadplan op het Laden-dashboard**: laadvenster, verwachte kosten, verwachte
  opbrengst (E-Flux + ERE-schatting) en het tijdstip waarop het laden klaar is.
- **Direct laden/stop**-knop: schakelt tijdelijk naar `fast` en terug naar de
  vorige modus.

### Gewijzigd

- Auto-specifieke velden zijn uit **EV-laden** verplaatst naar **Auto's**; de
  bestaande losse velden migreren automatisch naar één profiel.

## [1.42.0] — 2026-12-03

### Gewijzigd

- **HA-App-opties gelden alleen nog bij de allereerste installatie.** Daarna is
  `/data/config.json` (de webinterface) leidend. Een update of herstart
  overschrijft de gekozen strategie, `battery_allow_grid_charge`,
  batterijcapaciteit, EV-target en andere UI-instellingen niet meer. Dit
  voorkomt dat een update de planner weer in een andere modus zet of netladen
  uitschakelt.
- De oude marker `options.applied.json` is niet meer nodig.

### Opgelost

- **Planning leek niet optimaal na een update** doordat App-optiedefaults
  (zoals `battery_allow_grid_charge=false`) de UI-instellingen overschreven.
  Re-enable netladen eenmalig in de webinterface; volgende updates laten het
  staan.

## [1.41.1] — 2026-12-03

### Toegevoegd

- **Actieradius en target-SoC uit Home Assistant.** Naast de SoC-entiteit kun
  je nu een range-entiteit (km) en een target-SoC-entiteit (%) opgeven. De
  actieradius verschijnt op de EV-kaart; de target-SoC uit HA wordt gebruikt
  voor het laaddoel en het stoppen bij doel-SoC. Ontbrekende of ongeldige
  optionele entiteiten laten de SoC-lezing intact.

### Gewijzigd

- Versie 1.41.1.

## [1.41.0] — 2026-12-03

### Opgelost

- **Na een update bleef de gekozen strategie niet actief / de planner startte
  niet direct.** De HA-App-optie `strategy` werd bij een herstart opnieuw
  toegepast en overschreef de in de UI gekozen strategie. Strategie is nu
  volledig UI-beheerd en geen App-optie meer.
- **De eerste planning wacht nu op de adapters.** Bij het starten wacht de
  runtime maximaal 30 seconden op de eerste meter- en batterijmeting; mislukt
  de eerste optimalisatie, dan volgt binnen 60 seconden een nieuwe poging in
  plaats van pas na 15 minuten.

### Toegevoegd

- **Auto-SoC via de Home Assistant-bridge** (`ev.soc_source =
  "home_assistant"`). Je kiest een HA-entiteit (bijvoorbeeld de Tibber-auto-
  SoC); de waarde wordt elke 5 minuten gelezen en als vers beschouwd zolang
  `soc_max_age_s` niet is overschreden. De planner en de laadmodi gebruiken de
  SoC voor doel-SoC/vertrek; bij een verouderde waarde stoppen ze niet blind.
- De Laden-tab toont de SoC-bron, laatste update en een verouderd/ foutmelding.

## [1.40.3] — 2026-12-03

### Toegevoegd

- **Herbereken**-knop in het sessiedetail. Bestaande sessies die vóór de
  MID-fix zijn afgerond, kunnen zo alsnog de E-Flux-vergoeding krijgen.

## [1.40.2] — 2026-12-03

### Opgelost

- **RAEDIAN-sessies kregen geen E-Flux-vergoeding.** Het energieregister
  `0x801E` werd als gewone meter gemarkeerd, waardoor de MID-vereiste de
  vergoeding op nul zette. De RAEDIAN-adapter markeert dit register nu als
  MID-meter (`raedian_mid`), standaard aan en uitschakelbaar in de
  adapterconfiguratie (`mid_meter`).

## [1.40.1] — 2026-12-03

### Opgelost

- **Actieve sessies tonen nu ook hun kosten en vergoeding.** De kostprijs van
  een actieve sessie wordt elke minuut bijgewerkt (zonder de sessie af te
  ronden), zodat de Laden-tab tijdens het laden al kosten, E-Flux en netto
  laat zien.

## [1.40.0] — 2026-12-03

### Opgelost

- **Actieve laadsessies van de RAEDIAN-laadpaal werden niet gezien.** De
  RAEDIAN-adapter leest Modbus en verstuurde geen OCPP-sessie-events. Hij maakt
  nu zelf een sessie aan bij aansluiten, werkt de MeterValues bij en rondt de
  sessie af bij loskoppelen of adapterstop. Daardoor verschijnen actieve en
  afgeronde sessies in het grootboek en in de Laden-tab.

### Toegevoegd

- **Geschatte ERE-opbrengst per sessie** op basis van het Joulo-jaartotaal
  (ERE-credits per kWh en verwachte opbrengst per kWh). De schatting staat in
  de kolom **ERE***, in het sessiedetail en in het recente totaal; ERE blijft
  een jaarlijkse, portfoliobrede verrekening en is geen exacte sessieboeking.

### Gewijzigd

- Versie 1.40.0.

## [1.39.1] — 2026-12-03

### Gewijzigd

- **Laden-tabblad** toont nu de actuele/laatste sessie met kosten, E-Flux-
  laadvergoeding en netto resultaat, een sessietabel en een ERE-jaaroverzicht
  (uitbetaald, verwacht, nog te verkopen en marktprijs).
- De handmatige **declaratiegenerator** (werkgever, maandperiode, CSV/PDF) is
  uit het tabblad verwijderd; de vergoeding en ERE worden automatisch
  bijgehouden. De configuratie blijft onder **Instellingen → Laadvergoeding &
  ERE**.
- Versie 1.39.1.

## [1.39.0] — 2026-12-03

### Toegevoegd

- **Vijf EV-laadmodi** (`ev.mode`): `off`, `pv`, `min_pv`, `fast` en `smart`.
  `pv`, `min_pv` en `fast` worden door een realtime loadpointcontroller
  aangestuurd (standaard elke 5 s), met start/stop-hysterese, een begrensde
  stroomramp en bewaking van de hoofdzekering en DLB.
- **PV + min**: minimumlaadstroom uit het net plus al het PV-overschot.
- **PV-prioriteit** (`ev.pv_priority`): EV eerst of thuisaccu eerst.
- **Laden-tabblad** met modeschakelaar, actuele laadstroom/vermogen/SoC en de
  reden waarom er wel of niet geladen wordt.
- API `PUT /api/ev/mode`; de modus wordt direct toegepast en bij `smart` start
  een nieuwe planning.

### Gewijzigd

- De optimizer plant de EV alleen nog in de modus `smart`; in de andere modi
  stuurt de loadpointcontroller.
- Versie 1.39.0.

## [1.38.1] — 2026-12-03

### Opgelost

- **Dure periode (uur)** accepteerde geen 3 uur doordat het invoerveld een
  stap van 0,5 vanaf 0,25 gebruikte (geldig: 2,75 en 3,25). De stap is nu 0,25,
  zodat elk kwartier als vensterduur werkt.

## [1.38.0] — 2026-12-03

### Toegevoegd

- **Dynamisch laaddoel** (`battery.dynamic_target`): de optimizer berekent elke
  run een zacht SOC-doel voor de duurste aaneengesloten periode van
  `target_window_h` uur (standaard 4). Het doel dekt de verwachte baseload, de
  bestuurbare warmtepomp en optioneel de EV (`target_include_ev`, standaard
  uit), minus de verwachte PV, plus de veiligheidsmarge `target_margin_pct`
  (standaard 15%).
- Netladen voor het doel is alleen toegestaan onder
  `max_charge_price_eur_kwh` (0 = geen grens) en uiteraard alleen met
  `allow_grid_charge` en de fiscale bevestiging.
- **Planning → Dynamisch laaddoel** toont het berekende percentage, kWh en
  starttijd; bij een tekort verschijnt een waarschuwing in het plan.
- `battery_target` in `/api/status` met doel, venster, verwachte load/PV,
  warmtepomp- en EV-aandeel en het tekort.

### Gewijzigd

- Versie 1.38.0.

## [1.37.1] — 2026-12-03

### Opgelost

- **Kwartierdispatcher werd door de command-gate tegengehouden.** Een MPC-run
  vlak vóór de kwartiergrens stuurde nog een opdracht voor het aflopende
  kwartier; de nieuwe kwartieropdracht viel binnen de dertigseconden-throttle
  en werd geweigerd, waarna de batterij op hold bleef. De dispatcher forceert de
  gate nu op de kwartiergrens, en de MPC-run slaat opdrachten over die binnen
  30 seconden verlopen.

## [1.37.0] — 2026-12-03

### Opgelost

- **Batterij bleef enkele minuten op hold na een kwartiergrens.** De laatste
  opdracht liep tot het einde van het kwartier; de volgende MPC-run startte
  door drift pas enkele minuten later. Een kwartierdispatcher past nu op elke
  kwartiergrens het plan voor dat kwartier toe, zonder op de MPC-run te
  wachten. De batterij schakelt daardoor direct om (bijv. 1 kW → 10,5 kW).

### Toegevoegd

- **Read-only werkmodusdiagnostiek voor Deye**: registers 141 (energy
  management), 142 (limit control), 145 (solar sell) en 146 (TOU) worden
  uitgelezen en getoond in **Ruwe data → work_mode**, inclusief het label
  `sell` / `zero export to load` / `zero export to CT`. De plugin schrijft deze
  registers nooit.

## [1.36.0] — 2026-12-03

### Toegevoegd

- **`battery.local_self_consumption`**: in kwartieren waarin de planner niet
  laadt, exporteert, curt of de EV laadt, laat de Deye-adapter Remote Mode los.
  De omvormer volgt dan met zijn lokale zero-export/self-consumptionregeling het
  werkelijke huisverbruik in plaats van het voorspelde wattage. Laad- en
  exportvensters blijven door de planner bepaald.
- **Recency-weging in de baseload-forecast**: de training en het terugvalprofiel
  wegen recente kwartieren zwaarder (halfwaardetijd 10 dagen). Zo volgt de
  voorspelling gedragswijzigingen sneller; de data komt uit de bestaande
  grootboekintervallen.

### Gewijzigd

- Versie 1.36.0.

## [1.35.0] — 2026-12-03

### Toegevoegd

- **`battery.allow_export`** (standaard `true`). Staat dit uit, dan mag de accu
  alleen eigen verbruik dekken; uitsluitend PV-overschot gaat naar het net. De
  optimizer kiest nog steeds het gunstigste kwartier om te ontladen, maar kan
  geen accu-energie verkopen. Instelbaar via **Thuisbatterij → Batterij mag
  terugleveren**.

### Gewijzigd

- De planning kan hiermee geen 10,5 kW-exportmomenten meer plannen puur om de
  accu leeg te verkopen; die energie blijft beschikbaar voor eigen verbruik.
- Versie 1.35.0.

## [1.34.2] — 2026-12-03

### Gewijzigd

- **Deye Remote Mode-cleanup bij start** is nu een eenmalige diagnostische
  melding (zichtbaar in **Ruwe data → startup_notice** en in het log) in plaats
  van een blijvende adapterwaarschuwing. De automatische reset naar de lokale
  regeling blijft ongewijzigd; alleen de melding blijft niet meer als banner
  hangen tot de gebruiker hem wegklikt.

## [1.34.1] — 2026-12-03

### Opgelost

- **Dry-run ging niet uit**: `optimizer.dry_run` stond twee keer in het
  instellingenformulier (Woning en netaansluiting én Optimizer). Het tweede,
  verborgen veld bleef aangevinkt en overschreef bij opslaan de wijziging,
  waarna de UI de oude waarde weer toonde. Er is nu één veld; dubbele
  configuratievelden worden genegeerd met een consolewaarschuwing.
- Test toegevoegd die controleert dat `dry_run=false` via `PUT /api/config`
  bewaard blijft.

## [1.34.0] — 2026-12-03

### Toegevoegd

- **Netladen via de optimizer voor Deye.** Als in de batterijconfiguratie
  zowel `allow_grid_charge` als `grid_charge_tax_ack` aan staan, plant de
  optimizer laden tijdens goedkope uren en geeft de Deye-adapter die
  toestemming per `SET_POWER` mee. De controller schakelt dan de zero-export-
  laadlimiter uit; SOC- en maximumlaadgrenzen blijven actief.
- De Deye-setup overschrijft de globale netlaadvlaggen niet meer.
- De omvormer moet zelf netladen toestaan (register 130) en een voldoende
  netlaadstroom (128) hebben; de plugin wijzigt die registers niet.

### Opgelost

- De productiecontroller kon netladen niet uitvoeren doordat de laadlimiter
  elke laadopdracht bij netimport terugregelde naar 0.

## [1.33.9] — 2026-12-03

### Opgelost

- Na het wisselen van strategie werd het bestaande plan niet opnieuw
  berekend. Daardoor bleef het plan van de vorige strategie staan; bij
  terugwisselen leek het alsof de oorspronkelijke strategie geen export meer
  plande. De UI start nu direct een nieuwe optimalisatie en laadt daarna het
  nieuwe plan.

## [1.33.8] — 2026-12-03

### Gewijzigd

- Batterijvensters in de kwartierprijzengrafiek gebruiken nu blauw (laden) en
  oranje (ontladen) in plaats van groen/rood. Daardoor zijn ze niet meer te
  verwarren met de groene/rode prijsstaven (goedkoop/duur).

## [1.33.7] — 2026-12-03

### Gewijzigd

- De kwartierprijzengrafiek toont geplande laad-/ontlaadvensters nu ook als
  groene/rode achtergrondbanden, zodat ze ook zonder de batterijlijn opvallen.
- Als het plan geen batterijacties bevat, meldt de grafiek expliciet
  "geen batterijactie in plan". Dat maakt zichtbaar wanneer de batterij niet
  in de optimalisatie zit (bijvoorbeeld doordat Batterijbesturing uit staat).

## [1.33.6] — 2026-12-03

### Toegevoegd

- De kwartierprijzengrafiek markeert nu geplande batterij-acties: een groene
  rand betekent laden, een rode rand ontladen. De tooltip toont het geplande
  batterijvermogen en de SOC. Zo is in één oogopslag te zien wanneer de
  optimizer een laad- of ontlaadvenster plant.

## [1.33.5] — 2026-12-03

### Opgelost

- **Salderen op dynamische contracten was niet te activeren via de UI.** De
  instelling `tariffs.saldering_applies_dynamic` bestond wel, maar was niet
  zichtbaar. Er is nu een checkbox in de tariefinstellingen.
- De actuele-prijskaart toont bij saldering nu **salderen** in plaats van
  **terugleveren**, met de toelichting dat dit tot het jaarnetverbruik geldt.
  Het overschot valt onder de terugleververgoeding.

## [1.33.4] — 2026-12-03

### Opgelost

- De watchdogtest via de UI werd door de API-validatie geweigerd met
  "Input should be greater than or equal to 50", omdat de knop `power_w=0`
  meestuurt. `DeyeTestRequest` staat nu `power_w=0` toe; de watchdogtest
  gebruikt dat veld niet.

## [1.33.3] — 2026-12-03

### Opgelost

- De Deye-trapstest is begrensd op maximaal 3 stappen met 5 s settle en 10 s
  meetvenster per stap, zodat de test binnen de HA-proxytijd blijft. De
  afzonderlijke hold-/laad-/ontlaadtests kunnen wel langere vensters gebruiken.

## [1.33.2] — 2026-12-03

### Gewijzigd

- Deye-tests meten nu met een **settletijd** en een **meetvenster** in plaats
  van één meting direct na het setpoint. Het resultaat bevat gemiddelde,
  minimum, maximum en het aantal samples. Dit maakt de invloed van de
  Deye-ramp en zero-export/load-following zichtbaar.
- Nieuwe invoervelden **Settletijd (s)** en **Meetvenster (s)** in de
  Deye-diagnostiek; het testvermogen is instelbaar tot 3000 W.
- De trapstest doet per stap settle + gemiddelde meting en rapportteert
  dezelfde statistieken.
- De Deye-tests staan SOC **10-95%** toe in plaats van 15-85%, zodat ook
  testen rond 90% SOC mogelijk zijn.
- API: `settle_s` toegevoegd aan `POST /api/diagnostics/{adapter_id}/deye-test`.

## [1.33.1] — 2026-12-03

### Toegevoegd

- Deye-diagnostiek uitgebreid met:
  - **Test watchdog** — activeert Remote Mode met een korte watchdog, stopt de
    heartbeat en controleert dat 1100 na afloop automatisch 0 wordt;
  - **Traptest laden** en **Traptest ontladen** — drie oplopende stappen met
    hold ertussen, met per stap target/applied/measured;
  - invoervelden voor **testvermogen** en **duur per stap**.
- API-acties uitgebreid met `watchdog`, `ramp_charge` en `ramp_discharge`.

## [1.33.0] — 2026-12-03

### Toegevoegd

- **Apparaatnamen in de wizard**: de stap **Controleren** toont per asset dat
  wordt aangemaakt een naamveld. Dezelfde velden verschijnen bij **Bewerken →
  Controleren**, zodat een bestaand apparaat later hernoemd kan worden.
- `POST /api/setup/assets` levert de voorgestelde assets (id, naam, type) zodat
  de wizard de velden kan tonen vóór het apparaat bestaat.
- `setup/complete` past de ingevulde namen nu toe (ook bij een afwijkende
  asset-id, zoals `heat_pump_2`).

### Gewijzigd

- Versie 1.33.0.

## [1.32.0] — 2026-12-03

### Toegevoegd

- **Merk Weheat in de wizard**: de plugin `weheat` verschijnt onder
  **Warmtepomp → Weheat**, slaat de modelstap over en vraagt direct de
  Home Assistant-URL en een token.
- **Filter op de Weheat-integratie**: de wizard toont alleen apparaten met
  integratiedomein `weheat` uit de HA-registry; andere integraties worden
  verborgen.
- **Automatische mapping** van de Weheat-entiteiten (translation_key, daarna
  entity-ID/naam) naar het warmtepompvocabulaire.

### Gewijzigd

- De generieke Home Assistant Bridge blijft bestaan voor andere integraties,
  maar staat niet meer onder Warmtepomp.
- Versie 1.32.0.

## [1.31.2] — 2026-12-03

### Opgelost

- **HA-bridge op poort 80**: een URL zonder poort kreeg altijd 8123. De bridge
  probeert nu beide standaardpoorten (8123 en 80) en respecteert een expliciet
  schema of poort. `http://10.0.10.10` betekent poort 80;
  `10.0.10.10` probeert eerst 8123 en daarna 80.

## [1.31.1] — 2026-12-03

### Opgelost

- **HA-bridge-preview kreeg een leeg token**: de API overschreef het token uit
  de wizardopties met het lege top-level `token`-veld. Daardoor bleef
  "Integraties ophalen" melden dat URL en token ontbraken.
- **URL zonder schema/poort**: `10.0.10.10` wordt nu `http://10.0.10.10:8123`
  (http zonder poort krijgt de HA-standaard 8123; https blijft ongemoeid).
  De genormaliseerde URL wordt ook als adapteroptie opgeslagen.

## [1.31.0] — 2026-12-03

### Verwijderd

- **Directe Weheat-plugin** inclusief OAuth-login, client-check, probe en het
  bijbehorende plan. Weheat heeft de gedeelde API-client gesloten en geeft geen
  selfservice-clients uit; de officiële route loopt via Home Assistant.

### Toegevoegd

- **Home Assistant-discovery in de bridge**: de wizard vraagt alleen de HA-URL
  en een token, toont daarna de integraties/apparaten (bijvoorbeeld Weheat) en
  mapt de entiteiten automatisch. Mapping gebeurt eerst op de stabiele
  `translation_key`, daarna op entity-ID of naam, zodat hernoemde entiteiten
  blijven werken.
- **Volledige warmtepompdata via HA**: vermogen in/uit, COP (actueel en
  seizoen), water-, lucht-, kamer- en tapwatertemperaturen, setpoints,
  compressor, flows en energietotalen in het warmtepomppaneel en het grootboek.
- **Efficiënter pollen**: bij veel entiteiten haalt de bridge alle staten in één
  `GET /api/states` op in plaats van per entiteit.

### Gewijzigd

- `manifest.setup` is nu generiek voor plugins met eigen setupvelden; de
  host/poort-eis vervalt voor die plugins.
- Versie 1.31.0.

## [1.30.3] — 2026-12-03

### Toegevoegd

- **Client vooraf controleren**: `POST /api/setup/auth/check` en de knop
  **Client controleren** in de wizard. Zonder inloggen is nu te zien of Weheat
  de client-ID/secret accepteert (`invalid_grant`) of niet (`invalid_client`),
  en of de grant is toegestaan (`unauthorized_client`).

### Documentatie

- Vastgelegd dat Weheat geen selfservice/Open API heeft: een eigen client van
  Weheat support is nodig voordat een nieuwe integratie met de API mag praten.

## [1.30.2] — 2026-12-03

### Opgelost

- De setupwizard toonde bij Weheat toch **IP-adres en poort** in plaats van de
  OAuth-velden: de nieuwe modus `oauth` werd niet als accountpad herkend. Elke
  cloudplugin (`connection = "cloud"`) gebruikt nu altijd het accountpad.
- De instellingenkaart van Weheat toont **client ID** in plaats van het
  vervallen accountveld.

## [1.30.1] — 2026-12-03

### Opgelost

- **Weheat-login werkte niet**: Weheat heeft de gedeelde client
  `WeheatCommunityAPI` gesloten, waardoor het token-endpoint `invalid_client`
  teruggaf. De plugin gebruikt nu uitsluitend de officiële third-party-route
  met een eigen client van Weheat support.

### Gewijzigd

- **OAuth in plaats van wachtwoord**: de gebruiker logt in op de Weheat-pagina
  zelf. Voorkeur is de apparaatcode (werkt achter HA Ingress, geen
  redirect-URI); anders autorisatiecode met PKCE in een popup en een geplakte
  terugkeer-URL. Het Weheat-wachtwoord komt niet meer in de app.
- Nieuwe endpoints `POST /api/setup/auth/start`, `/complete` en `/poll`; het
  plugincontract kreeg `auth_start`, `auth_complete` en `auth_poll`.
- De wizard vraagt om **client ID + client secret** van Weheat support in plaats
  van e-mail en wachtwoord; het secret wordt alleen in het tokenbestand
  (mode `0600`) bewaard.
- `scripts/weheat_probe.py` verwijderd; die werkte alleen met de gesloten
  gedeelde client.

## [1.30.0] — 2026-12-03

### Toegevoegd

- **Weheat-warmtepomp-plugin** (alleen lezen): Blackbird P80/P60, Sparrow P60,
  Flint P40 en toekomstige modellen via de Weheat-cloud-API. Vermogen, COP
  (actueel en seizoen), temperaturen, flows, compressorpercentage,
  bedrijfsstatus en energietotalen; `heat_pump_kwh` en kosten in het grootboek.
- **Warmtepomppaneel** met KPI's, temperaturen, dag- en seizoenscijfers en een
  24-uursgrafiek; de kaart op het overzicht toont nu ook COP.
- **Generieke accountwizard**: cloudplugins beschrijven hun velden, loginactie
  en apparaatkeuze in `manifest.setup`; de frontend rendert die zonder
  plugin-specifieke branch. `manifest.connection` bepaalt of een host nodig is.
- **Gedeelde bouwstenen** in `hems/plugins/_common/` (COP, flow, statuslabels,
  tokenbestand met mode `0600`). De registry slaat `_`-mappen over.
- `GET /api/heatpump` voor het paneel: actuele staat, dag- en seizoenscijfers en
  een 24-uursreeks.
- Tests voor parsing, model-agnostische degradatie, tokenverversing, 401-retry,
  429, setup zonder host, geheimstriping en de warmtepomp-API.

### Gewijzigd

- `ThermalState` wordt gevuld zodra een `HEAT_PUMP`-asset bestaat, ook als
  `heat_pump.enabled` uit staat. Meten staat daarmee los van besturen.
- De optimizer plant een warmtepomp alleen nog als het asset `SET_ON_OFF` heeft;
  de dead-man stuurt alleen `SG_READY` bij een passende capability.
- Een alleen-lezen warmtepomp telt mee in de baseload-forecast, zodat de MPC
  niet plant alsof ze niets verbruikt.
- Weheat-accountgegevens komen uitsluitend uit de wizard; het wachtwoord wordt
  nooit opgeslagen, tokens staan in `data/weheat-<adapter>.json`.

## [1.29.9] — 2026-12-02

### Gewijzigd

- `Allow_Remote` (register 228) is definitief alleen diagnostisch. De plugin
  blokkeert Remote Mode er niet meer op, toont geen waarschuwing meer in de
  preview en de knop **Allow_Remote aanzetten** is uit de UI verwijderd.
  De testmethoden forceren 228 niet meer.
- De API-actie `allow_remote` en de probe-optie `--set-allow-remote` blijven
  beschikbaar voor firmware waar 228 wél nodig is, maar zijn niet meer nodig
  voor normaal gebruik.

## [1.29.8] — 2026-12-02

### Opgelost

- Deye: wanneer register 24 twee batterij-ingangen meldt maar er maar één
  accu hangt, zijn `battery2_soc` en `battery2_voltage` nul. De adapter middelde
  die nul toch mee, waardoor de dashboard-SOC werd gehalveerd (65% werd 32%).
  De tweede accu wordt nu alleen meegeteld als er een geldige spanning of SOC
  is.

## [1.29.7] — 2026-12-02

### Opgelost

- Deye-laadtest: vóór 1109 wordt nu de SOC-grens (1110) op de maximale SOC
  gezet. Sommige firmware bewaart de laatst gezette grens; stond die nog op de
  reserve-SOC van een eerdere ontlaadtest, dan weigerde de omvormer te laden.
- De losse laadtest vraagt 600 W en 15 s en omzeilt de zero-export-laadlimiter,
  zodat de test niet vastloopt op de conservatieve 300 W-startstap.
- Het testresultaat toont nu ook `grid_charge_current` (128),
  `max_charge_current` (108) en `charge_current_limit` (212). Is 128 nul, dan
  meldt de test dat netladen daardoor niet kan.

## [1.29.6] — 2026-12-02

### Toegevoegd

- Deye-diagnostiek heeft nu losse knoppen **Test hold**, **Test laden** en
  **Test ontladen** in plaats van één gecombineerde test. Elke test duurt
  ongeveer 10 seconden, doet automatisch hold/release en toont het gemeten
  batterijvermogen, PV, netvermogen en `grid_charge_enable`.
- API: `action` ondersteunt naast `allow_remote` en `cycle` nu ook `hold`,
  `charge` en `discharge`.

## [1.29.5] — 2026-12-02

### Opgelost

- Deye Remote Mode: de arm-sequentie schrijft nu eerst 1100 en daarna
  opnieuw 1101/1104/1105/1109. Sommige firmware negeert 1104/1105/1109
  zolang 1100 nog 0 is; daardoor kon de batterij naar lokale regeling
  terugvallen ondanks een geslaagde `SET_POWER`.
- De Deye-test leest na elke stap de registers direct uit in plaats van de
  poll-cache, zodat de gemeten laad-/ontlaadwaarde bij de stap hoort.
- Deye gebruikt nu `1105=2` (pure vermogenssturing) voor laden en ontladen in
  plaats van `1105=5` (power+SOC). De SOC-bewaking gebeurt in software; op de
  geteste firmware bleek mode 5 laadopdrachten niet betrouwbaar toe te passen.
- `Allow_Remote` (228) is niet langer een harde blokkade. De plugin probeert
  1100 altijd en laat de effectiviteitsmonitor het resultaat bewaken.
- De Deye-diagnostiek leest nu ook `130` (netladen aan/uit) en `128`
  (netlaadstroom). De test meldt wanneer een laadtest niet kan omdat er geen
  PV-overschot is en netladen uit staat.

## [1.29.4] — 2026-12-02

### Toegevoegd

- Deye-diagnostiek heeft nu twee knoppen:
  - **Allow_Remote aanzetten** leest register 228, zet bits 14-15 op `11`,
    behoudt de lagere bits en leest terug.
  - **Test laden/ontladen** doet een korte hold/laad/ontlaadtest (300 W,
    8 s per stap) met automatische release en toont het resultaat als JSON.
- API: `POST /api/diagnostics/{adapter_id}/deye-test` met
  `action: allow_remote|cycle`.
- De test gebruikt een tijdelijke controller en vereist dat
  `control_enabled` uit staat. De test mag 1100 proberen ook als 228 (nog) op
  `10` staat; de productiebesturing blijft intussen geblokkeerd.

## [1.29.3] — 2026-12-02

### Opgelost

- Deye: de temperatuurregisters 540 (DC-transformator/omvormer) en 586
  (batterij) gebruiken een offset van 1000. De plugin decodeert nu
  `(raw / 10) - 100`, zodat 1250 als 25,0 °C en 1190 als 19,0 °C verschijnt in
  plaats van 125 °C en 119 °C.

### Toegevoegd

- Deye-probe: `--set-allow-remote` zet register 228 bits 14-15 gecontroleerd op
  `11` en leest terug; `--cycle` doet een laad- en ontlaadtest achter elkaar.
  Met `--force` kan een test zonder de 228-controle worden gedaan.

## [1.29.2] — 2026-12-02

### Opgelost

- Deye: `Allow_Remote` (register 228) is nu een voorwaarde, geen harde
  blokkade wanneer het register niet leesbaar is. Is 228 leesbaar en staat het
  op `10`, dan weigert de plugin nog steeds. Is 228 niet leesbaar, dan probeert
  de plugin `1100` alsnog en bewaakt de effectiviteitsmonitor het resultaat.
  Hiermee werkt Remote Mode ook op firmware/gateways waar 228 niet uitleesbaar
  is. `1100` blijft de daadwerkelijke Remote-Mode-activatie.

## [1.29.1] — 2026-12-02

### Opgelost

- Deye: gateways die elk 16-bit register byte-swappen (device type `0x0005`
  in plaats van `0x0500`) worden automatisch gedetecteerd en gecorrigeerd.
  De plugin controleert het nominale vermogen voordat zij de transportlaag
  omzet; wijkt alleen het device type af, dan wordt alleen de familie hersteld.
  Hierdoor wordt de SUN-12K-SG05LP3 ook via zo'n gateway als 3-fase LV
  herkend.

## [1.29.0] — 2026-12-02

### Toegevoegd

- Deye-plugin voor 3-fase LV- en HV-hybride omvormers. De plugin leest de
  identiteit uit registers 000-059 (device type, protocolversie, serienummer,
  firmware, rated power, MPPT/fases, batterij-ingangen en generatie) en kiest
  automatisch het familieprofiel. Eén plugin dekt daarmee meerdere modellen en
  firmwareversies.
- Byte-swap-detectie: gateways die elk 16-bit register byte-swappen (device type
  `0x0005` in plaats van `0x0500`) worden automatisch gecorrigeerd.
- Beide transporten: Modbus TCP (RS485-gateway, 502) en Solarman V5 (dongle,
  8899).
- Setupwizardvelden voor batterijcapaciteit, max. laad-/ontlaadvermogen,
  SOC-grenzen, reserve-SOC, Deye-CT als netmeter en optionele
  batterijbesturing.
- Read-only diagnostiek met registerblokken via
  `POST /api/diagnostics/{adapter_id}/registers`.
- Remote-Mode-controller (opt-in) met watchdog, heartbeat, write-whitelist,
  SOC-/vermogensclamps, zero-export-laadlimiter en effectiviteitsmonitor.
- Generieke capability-gating in de runtime: de optimizer plant alleen
  batterij/EV/warmtepomp/PV-curtailment als de adapter dat nu echt kan.
- Een offline batterij wordt niet meer in de optimalisatie gebruikt.

### Belangrijk

- Deye-besturing staat standaard uit. Zet `Allow_Remote` (register 228, bits
  14-15) in het omvormermenu aan voordat je `control_enabled` inschakelt.
- De plugin schrijft geen TOU- of configuratieregisters en doet in deze versie
  geen netladen.
- Voor de bekabelde Modbus TCP-route moet de WiFi-dongle verwijderd worden.
  Bij Solarman V5 is de dongle de transportlaag; zet dan de cloud uit.
- De Deye-CT mag alleen als netmeter worden gebruikt als hij op de hoofdvoeding
  zit; anders blijft de P1 de netmeter.

## [1.28.0] — 2026-12-02

### Verwijderd (breaking)

- De volledige Deye-integratie is verwijderd: plugin, modelprofielen,
  Solarman/Modbus-transports, de CT-netmeter-rol, de Deye-velden in de
  setupwizard, de Deye-limieten in de veiligheidslaag en de Deye-tests. Sinds
  1.27.0 was de plugin al read-only; nu is ook de leesintegratie weg.
- API: `POST /api/diagnostics/{adapter_id}/registers` en de Deye-specifieke
  setupvelden (`logger_serial`, `profile`, `ct_as_grid_meter`, `inverter_*`)
  bestaan niet meer.
- Dependency `pysolarmanv5` verwijderd.

### Verplaatst

- Het project staat vanaf nu op `https://github.com/KDCapital/KD-Energy-Control`.
  De oude repository blijft voorlopig bestaan, maar nieuwe installaties en
  updates gebruiken de nieuwe URL.

### Belangrijk

- Een bestaande `config.json` met een adapter van het type `deye` start niet
  meer: de registry slaat onbekende plugintypes over met een waarschuwing.
  Verwijder zulke adapters en hun assets via **Instellingen → Apparaten &
  adapters**.
- De verwijderde bestanden staan als backup in `_Removed/`, inclusief README en
  de volledige diff. De git-historie bevat ze ook.

## [1.27.0] — 2026-12-01

### Verwijderd

- Alle Deye-aansturing is verwijderd:
  - Remote Mode;
  - native batterijmodi;
  - TOU-schrijfacties;
  - mode-test-API's en testknoppen;
  - optimizer-koppeling naar Deye-modi.
- De Deye-plugin en het profiel zijn weer **read-only**.

### Behouden

- pluginstructuur, modelprofielen, transports en adaptercontract;
- volledige metingen van PV, net, load, batterij en temperatuur;
- registerblok uitlezen in de diagnostiek.

Een nieuwe communicatielaag tussen planner en plugin wordt apart opgebouwd.

## [1.26.1] — 2026-12-01

### Opgelost

- TOU-ontlading gebruikt nu `142 = 2` (Zero Export to CT) en de actieve
  TOU-slotflag `172 = 34` (Sell). Met `142 = 0` negeert de Deye de
  TOU-ontlaadprogramma’s.
- Hold probeert register `166` niet meer te wijzigen. De Deye accepteert die
  SOC-waarde niet; hold gebruikt `109 = 0`, TOU-power 0 en de actieve slotflag.
- De mode-test geeft nu readbacks van `109`, `127`, `128`, `130`, `142`,
  `146`, `154`, `166` en `172`.
- Na een test wordt 6 seconden gewacht voordat self-consumption wordt gemeten.

## [1.26.0] — 2026-12-01

### Gewijzigd

- Deye-batterijsturing heeft nu exact zes modi:
  - `self_consumption`
  - `hold`
  - `max_charge`
  - `charge`
  - `max_discharge`
  - `discharge`
- De modi gebruiken het actieve TOU-tijdslot en laten de overige vijf zoveel
  mogelijk staan.
- `charge`/`max_charge` schrijven `108`, `128`, `127`, `130` en de actieve
  TOU-slot-power/SOC/charge-enable.
- `discharge`/`max_discharge` schrijven `109`, `142=0`, de actieve
  TOU-slot-power en floor-SOC.
- De optimizer kiest automatisch tussen de zes modi op basis van plan,
  EV-vloer en batterijreserve.
- De losse testknoppen in de diagnostiek gebruiken de nieuwe modi en geven per
  test JSON met gemeten batterijvermogen.

## [1.25.6] — 2026-12-01

### Gewijzigd

- De charge-test laat de bestaande TOU-power (`154–159`) nu ongemoeid. Alleen
  `146 = 0` schakelt TOU tijdens laden uit.
- De test wacht nu op het gevraagde vermogen in plaats van op het eerste
  positieve/negatieve meetpunt. Daardoor wordt hij niet meer voortijdig
  hersteld voordat de Deye kan doorrampen.
- Na de test gaat de Deye nog steeds naar self-consumption; daarbij worden
  TOU-power en TOU-enable bewust op 0 gezet om oude 11 kW-vensters te neutraliseren.

## [1.25.5] — 2026-12-01

### Opgelost

- `charge_to_soc` zet nu `172 = 1` (grid charge enable voor TOU-slot 1).
  Je oude waarde `172 = 2` schakelde alleen generator-laden in, waardoor
  netladen niet startte.
- De charge- en TOU-tests controleren nu ook of het gemeten vermogen
  minimaal 50% van het gevraagde vermogen haalt. Een TOU-test van 2 kW
  slaagt dus niet meer bij −721 W.
- Na een test wordt `172` teruggezet naar de snapshotwaarde.

## [1.25.4] — 2026-12-01

### Opgelost

- Modustests wachten nu echt op het batterijvermogen in plaats van één meting
  na 8 seconden. De Deye heeft enkele seconden nodig voordat een mode zichtbaar
  wordt.
- `hold_discharge` wacht tot ontladen stopt; charge/TOU wachten op het
  verwachte teken van het batterijvermogen.
- Na elke test gaat de Deye expliciet naar **self-consumption**:
  `142=2`, `141=1`, `145=1`, `130=0`, `146=0`, TOU-power 0 en `109=max`.
- `normal` betekent nu echt self-consumption; de oude snapshot wordt alleen
  via **Herstel** of bij stoppen teruggezet.

## [1.25.3] — 2026-12-01

### Opgelost

- Deye TOU-tijden worden op 5 minuten afgerond. De inverter slaat `1757`
  bijvoorbeeld op als `1755`; de readback faalt daardoor niet meer.
- `hold_discharge` zet nu ook de TOU-ontlaadpower (`154–159`) op 0. De
  bestaande TOU-windows met 11 kW forceerden anders ontlading ondanks
  `109 = 0`.
- `charge_to_soc` zet TOU-ontlading uit en zero't `154–159` voordat grid-laden
  wordt gestart.
- De losse modustests controleren nu het werkelijke batterijvermogen en
  readback per modus.

## [1.25.2] — 2026-12-01

### Gewijzigd

- De volledige sweep-knop is vervangen door losse testknoppen:
  - **Test normaal**
  - **Test hold**
  - **Test laden**
  - **Test TOU-ontladen**
  - **Herstel**
- Elke test heeft een instelbare duur en vermogen en geeft één JSON-resultaat.
- De test herstelt automatisch na afloop.
- Nieuwe API: `POST /api/diagnostics/{adapter_id}/mode-test`.

## [1.25.1] — 2026-12-01

### Opgelost

- De volledige Deye-sweep gebruikt nu de juiste controllervelden
  `test_progress` en `test_result`. De UI bleef eerder op “starten” staan
  omdat zij nog naar `full_test_*` zocht.
- De voortgangsfase wordt nu correct getoond tijdens snapshot, normal,
  hold, charge, TOU en restore.

## [1.25.0] — 2026-12-01

### Herbouwd

- Deye-plugin opgesplitst in een schone **adapter** en **batterijcontroller**.
- Alle Remote-Mode-code is verwijderd. Er blijft één native controller over:
  - `normal`
  - `hold_discharge`
  - `charge_to_soc`
  - `tou_discharge`
- Eén gedeelde Modbus-lock voorkomt races tussen pollen en schrijven.
- Snapshot/restore omvat nu ook work mode en het volledige TOU-blok.
- Profiel staat op read/write; schrijven blijft per adapter opt-in.
- Eén **Volledige Deye-sweep** test profiel, verbinding, snapshot, normal,
  hold, charge, TOU en herstel.
- Oude Remote-Mode-API's en testknoppen zijn verwijderd.

### Belangrijk

- Geen externe watchdog.
- TOU/work-mode blijft coarse en moet op hardware worden gevalideerd.
## [1.24.2] — 2026-12-01

### Opgelost

- De volledige Deye-sweep wordt nu via `/diagnostics/{id}` gevolgd in plaats
  van `/native-status`; daardoor verdwijnt het valse “duurt te lang” nadat de
  test al klaar is.
- De sweep publiceert nu een voortgangsfase: `snapshot`, `normal`,
  `hold_discharge`, `charge`, `tou_discharge`, `restore`, `done`.
- De UI toont de actieve fase tijdens het wachten.

## [1.24.1] — 2026-12-01

### Toegevoegd

- Eén knop **Volledige Deye-sweep** in de diagnostiek.
- De sweep test achtereenvolgens:
  - profiel read/write;
  - verbinding en snapshot;
  - normal;
  - hold_discharge;
  - charge_to_soc;
  - TOU-ontlading;
  - herstel van alle registers.
- Het resultaat is één JSON-object met per test `ok`, readbackwaarden en
  gemeten batterijvermogen.

## [1.24.0] — 2026-12-01

### Toegevoegd

- Deye TOU-ontlading in kostenminimalisatie:
  - work mode `142 = 0` (Selling First / Export First);
  - TOU-venster met `148/149`, power `154` en floor-SoC `166`;
  - max. ontlaadstroom blijft via `109` begrensd;
  - na het venster worden work mode en TOU-snapshot hersteld.
- De optimizer kiest bij export-discharge in kostenminimalisatie voor deze
  TOU-modus in plaats van Remote Mode.
- Deye-profiel staat nu op `read_only: false`; schrijven blijft per adapter
  opt-in via **Profiel read/write · native batterijsturing**.
- Remote-Mode-ontlaadtest is uit de UI verwijderd; gebruik de TOU-regeling.

### Belangrijk

- TOU schrijft naar flash: alleen bij een gewijzigd venster.
- Zonder externe watchdog kan een crash tijdens een exportvenster de work mode
  en TOU actief laten.
- TOU-vensters moeten op echte hardware worden gevalideerd.
## [1.23.1] — 2026-12-01

### Opgelost

- De Remote-Mode-activatie wacht nu op de Deye in plaats van direct
  `1100` terug te lezen. Een readback van `0` is niet meer fataal; het
  werkelijke batterijvermogen bepaalt of de ontlaadtest slaagt.
- De ontlaadtest probeert het setpoint ook als `1100` kortstondig `0`
  teruggeeft.

## [1.23.0] — 2026-12-01

### Gewijzigd (breaking)

- **Laadvergoeding en ERE zijn nu volledig gescheiden.**
  - Nieuwe configuratiesectie `compensation` met `enabled`, `mode`,
    `rate_eur_kwh`, `dynamic_surcharge_eur_kwh`, `dynamic_surcharge_pct`,
    `dynamic_interval`, `backup_rate_eur_kwh` en `require_mid_meter`.
  - `ere` bevat alleen nog de Joulo-koppeling (`provider`, `api_token`,
    `base_url`, `price_url`, `refresh_interval_s`).
  - Bestaande configuratie wordt bij het laden automatisch gemigreerd; oude
    `ere.*`-velden (inclusief `dynamic_vat_pct`) verhuizen naar
    `compensation.*`.
- Grootboek en database: `ev_sessions.ere_eur` wordt `compensation_eur` en
  `ere_credits` wordt `compensation_credits`. Bestaande SQLite- en
  PostgreSQL-data wordt bij het openen omgedoopt; waarden en rijen blijven
  behouden.
- API: `POST /api/ere/compensation` is nu `POST /api/compensation/preview`.
  De declaratieparameter `apply_ere` is `apply_compensation`; sessies en
  declaraties leveren `compensation_eur` in plaats van `ere_eur`.
- UI: de laadvergoeding staat nu vóór de ERE-koppeling en heeft eigen labels.
  De declaratie toont **Laadvergoeding** in plaats van ERE.
- Home Assistant App-opties `ere_rate` en `ere_enabled` heten nu
  `compensation_rate` en `compensation_enabled`.

### Belangrijk

- Dit is een breaking change voor externe API-consumenten en voor
  `config.json`-velden. De app migreert bestaande configuratie en databases
  automatisch; maak voor de zekerheid een back-up van `config.json` en de
  database.
- De ERE-koppeling met Joulo leest alleen positie, openstaande verkopen en
  marktprijs. Zij beïnvloedt de laadvergoeding niet meer.

## [1.22.3] — 2026-12-01

### Opgelost

- De ontlaadtest gebruikt nu de bewezen Deye Remote-Mode-volgorde:
  `1105 = 2`, `1101 = 3600`, `1100` vroeg in de reeks en daarna `1109`.
  De vorige volgorde (`1105 = 5`, `1110 = 0`) activeerde de ontlading niet.
- `1109` wordt bij het herstellen via een korte wiggle (`1 → 0`) vrijgegeven.
- De test controleert na enkele seconden het werkelijke batterijvermogen en
  rapporteert nu **pass/fail** in plaats van alleen “test gestart”.
- De UI pollt de teststatus en toont het eindresultaat.

## [1.22.2] — 2026-12-01

### Gewijzigd

- Het ERE-vergoedingsveld **Btw op vergoeding (%)** heet nu
  **Toeslagpercentage (%)**. De berekening blijft
  `(marktprijs + vaste toeslag) × (1 + toeslagpercentage)`.
- Het configuratieveld `ere.dynamic_vat_pct` is hernoemd naar
  `ere.dynamic_surcharge_pct`. Een bestaande opgeslagen waarde wordt bij het
  laden automatisch omgezet.
- Het standaardpercentage is nu `0` in plaats van `21`, zodat een nieuwe
  installatie zonder toeslagpercentage start.
- De preview-API `POST /api/ere/compensation` geeft `surcharge_pct` terug in
  plaats van `vat_pct`.

## [1.22.1] — 2026-12-01

### Toegevoegd

- Twee Deye-testknoppen in de diagnostiek:
  - **Test laden 1 min** met de maximale ingestelde grid-laadstroom.
  - **Test ontladen 1 min** met de maximale ingestelde ontlaadstroom.
- De ontlaadtest gebruikt Deye Remote Mode met register `1109`
  (0,1%-eenheden van het nominale vermogen); daarna wordt de native snapshot
  hersteld.
- Nieuw endpoint `POST /api/diagnostics/{adapter_id}/native-test`.

### Opmerking

- De test duurt standaard 60 seconden en herstelt daarna automatisch.
- Zonder externe watchdog blijft een harde crash tijdens de test een risico.

## [1.22.0] — 2026-12-01

### Toegevoegd

- Deye native batterijsturing met drie modi:
  - `normal`
  - `hold_discharge`
  - `charge_to_soc`
- De optimizer kiest voor een Deye-batterij nu een native modus in plaats van
  een niet-ondersteund exact vermogen.
- EV-instelling **Batterij-ontlaadvloer voor EV (%)**: de EV mag de batterij
  gebruiken tot deze SOC; daaronder wordt ontladen geblokkeerd.
- Snapshot/restore van Deye-registers `109`, `127`, `128`, `130` en `146`.
- Diagnostiek-API en UI voor native modus, status en herstel.
- Native sturing is per Deye-adapter opt-in en standaard uit.

### Belangrijk

- Er is nog **geen externe watchdog**. Bij een harde crash kan de laatste
  native modus actief blijven. Schakel dit daarom alleen in als je dat risico
  bewust accepteert.
- De Deye-plugin blijft zonder native opt-in volledig read-only.

## [1.21.3] — 2026-11-29

### Toegevoegd

- In de laadvergoedingswizard staat nu een **actuele vergoeding** per kWh.
- De preview gebruikt de marktprijs van het huidige uur of kwartier en werkt
  direct met nog niet opgeslagen invullingen.
- Toont bij dynamisch: marktprijs, toeslag, btw-factor en of het back-uptarief
  actief is.
- Nieuw endpoint `POST /api/ere/compensation`.

## [1.21.2] — 2026-11-29

### Gewijzigd

- ERE-koppeling en laadvergoeding zijn nu twee aparte setups:
  - **ERE via Joulo**: Verbinden → Toegang → Status.
  - **Laadvergoeding**: Model → Controleren.
- Beide hebben een eigen **Huidige setup**-kaart en **Wijzig**-knop.
- De ERE-samenvatting toont geen vergoedingsvelden meer; de vergoeding heeft
  een eigen samenvatting.

## [1.21.1] — 2026-11-29

### Gewijzigd

- De toegangscode-optie is uit de Home Assistant App verwijderd en de App leest
  `auth_token` niet meer uit de App-opties. Een oude optiewaarde veroorzaakt
  daardoor geen loginprompt meer. `HEMS_AUTH_TOKEN` blijft optioneel beschikbaar
  voor Docker.
- E-Flux-vergoeding heeft nu een expliciete marktprijsinterval-keuze
  (**per uur** of **per kwartier**).
- De ERE-uitleg maakt duidelijk dat de marktprijs exclusief btw/opslag is, waar
  de vaste toeslag en btw voor dienen, en wanneer het back-uptarief wordt
  gebruikt.

## [1.21.0] — 2026-11-29

### Toegevoegd

- **Vergoedingen & ERE** vervangt de oude ERE/declaratie-ingang.
- E-Flux-vergoedingsmodel:
  - vast tarief per kWh;
  - dynamisch: (uurmarktprijs + vaste toeslag) × (1 + btw);
  - vast back-uptarief bij ontbrekende of nul marktprijs;
  - negatieve marktprijs = €0 energiedeel, toeslag en btw blijven gelden.
- Vergoeding wordt per EV-sessie tijdsgewogen berekend en als ERE-credit
  opgeslagen.
- Wizardstap **Vergoeding** toegevoegd; de samenvatting toont het gekozen model.

## [1.20.8] — 2026-11-29

### Gewijzigd

- Na een geslaagde Joulo-koppeling toont de ERE-pagina nu dezelfde
  **Huidige setup**-kaart als de contractwizard.
- De wizard wordt ingeklapt zodra een token is opgeslagen; **Wijzig setup**
  opent hem weer.
- De samenvatting toont de automatische koppeling en het automatische boekjaar.

## [1.20.7] — 2026-11-29

### Opgelost

- **Test & ververs** slaat nu eerst de configuratie op, zodat een nieuw
  ingevulde Joulo-token direct wordt gebruikt. Voorheen werd de oude,
  opgeslagen token getest.
- **Opslaan** blijft alleen opslaan; **Test & ververs** doet opslaan +
  ophalen in één actie.

## [1.20.6] — 2026-11-29

### Opgelost

- **Test & ververs** verstuurt nu een POST naar `/api/ere/refresh`; de knop
  gaf eerder “Method Not Allowed”.
- De ERE-status toont ook geblokkeerde ERE en de reden.
- De Joulo-koppeling is end-to-end getest met de echte API: positie, energie
  en config-tokenredactie werken.

## [1.20.5] — 2026-11-29

### Gewijzigd

- De aparte **Test Joulo**-knop is samengevoegd met **ERE verversen** tot
  **Test & ververs**. Eén actie controleert de token en haalt direct de
  ERE-positie, energie en marktprijs op.
- Het overbodige `/api/ere/test`-endpoint is verwijderd.

## [1.20.4] — 2026-11-29

### Gewijzigd

- Het ERE-boekjaar wordt automatisch bepaald op het huidige kalenderjaar.
  Het handmatige boekjaarveld is uit de wizard verwijderd.
- Bestaande boekjaarwaarden worden bij opslaan op `null` gezet.

## [1.20.3] — 2026-11-29

### Opgelost

- De Joulo-client gebruikte de basis-URL met een absolute pad; daardoor werd
  `/functions/v1/api` weggekapt en gingen requests naar de verkeerde URL.
  De volledige API-URL wordt nu correct opgebouwd.
- ERE is altijd ingeschakeld; de verplichte checkbox is verwijderd. Bestaande
  configuraties worden bij opslaan automatisch op `enabled = true` gezet.
- `Bearer `-tokens en `jpt_`-tokens werken beide.

## [1.20.2] — 2026-11-29

### Opgelost

- Joulo-tokens worden genormaliseerd: zowel `jpt_...` als
  `Bearer jpt_...` werkt. Voorheen werd `Bearer` dubbel toegevoegd.
- De ERE-status haalt nu ook de Joulo-energietotalen op (MID-kWh, totaal-kWh
  en ERE-credits).

## [1.20.1] — 2026-11-29

### Gewijzigd

- De ERE-pagina is omgebouwd naar dezelfde wizardstijl als de contractwizard:
  **Verbinden → Toegang → Status**.
- De handmatige ERE-tariefinvoer en handmatige providerkeuze zijn uit de UI
  verwijderd. De bestaande `rate_eur_kwh` blijft alleen als compatibiliteitsveld
  bestaan en wordt bij opslaan op `0` gezet.
- De ERE-status toont nu of Joulo gekoppeld is en de ERE-wizard heeft een
  eigen opslaan/test/ververs-flow.

## [1.20.0] — 2026-11-29

### Toegevoegd

- **Joulo ERE-integratie**: persoonlijke API-token, ERE-position, marktprijs,
  token-test en verversen.
- Instellingenpagina **ERE en declaratie** met Joulo-token, API-URL,
  verversinterval en boekjaar.
- API: `/api/ere`, `/api/ere/refresh`, `/api/ere/test`, `/api/ere/price`.
- De Joulo-token wordt door de config-API geredigeerd; een lege token bij
  opslaan behoudt de bestaande token.

### Opmerking

- De ERE-data wordt op verzoek en met cache opgehaald; er is nog geen
  periodieke achtergrondtaak.
- Het ERE-tarief en de declaratieberekening blijven de bestaande lokale
  configuratie gebruiken.

## [1.19.4] — 2026-11-29

### Opgelost

- De Deye-preview in de setupwizard toont nu **alle** meetwaarden in plaats van
  alleen de eerste 12.
- Load L1/L2/L3-spanning, -vermogen en afgeleide -stroom zijn nu zichtbaar in
  het testvenster.

## [1.19.3] — 2026-11-29

### Toegevoegd

- Deye loadport-registers: loadvermogen L1/L2/L3 (`650–652`), loadspanning
  L1/L2/L3 (`644–646`) en afgeleide loadstromen per fase.
- `TODO/DEYE_PLUGIN.md` met alle resterende werkzaamheden voor de Deye-plugin.

### Opmerking

- De loadregisters moeten nog tegen het display worden gecontroleerd.
- Per-fase loadlimiet-handhaving volgt nadat de metingen zijn gevalideerd.

## [1.19.2] — 2026-11-28

### Toegevoegd

- Effectieve netlimiet als minimum van de netbeheerder-aansluiting en de
  inverter netingang.
- Per-fase handhaving in de veiligheidsregelaar gebruikt nu de effectieve
  limiet; de status toont `inverter_limit_a` en `effective_limit_a`.
- De planner gebruikt de inverter netingang als extra totale import/exportcap.

### Nog niet actief

- Loaduitgangslimiet: alleen configuratie, omdat per-fase loadmetingen nog
  ontbreken.
- AC-side regeling en batterijsuppletie blijven uitgeschakeld tot de
  regelaar en externe fallback zijn gebouwd.

## [1.19.1] — 2026-11-28

### Gewijzigd

- Deye-velden eenduidig hernoemd:
  - `inverter_grid_fuse_a`
  - `inverter_grid_limit_a`
  - `inverter_load_fuse_a`
  - `inverter_load_limit_a`
  - `inverter_load_phases`
- Dubbele `grid_phases` en `voltage_v` uit de Deye-opties verwijderd;
  netfasen/spanning blijven in de siteconfiguratie.
- Diagnostiek gebruikt nu `inverter_limits` in plaats van `site_limits`.
- Oude 1.19.0-optienamen worden nog gelezen voor bestaande configuraties.

## [1.19.0] — 2026-11-28

### Toegevoegd

- Deye-setupvelden voor **netzekering**, **netlimiet**, **loadzekering** en
  **loadlimiet** per fase, plus net-/loadfasen en fasespanning.
- De effectieve limieten mogen niet boven de bijbehorende zekering liggen.
- `site_limits` in de Deye-diagnostiek met per-fase vermogenslimieten.
- API-velden voor setup en update van deze waarden.

### Opmerking

- Dit is de configuratie- en planningsbasis. De AC-side regelaar en
  per-fase handhaving moeten nog worden gekoppeld en getest.

## [1.18.0] — 2026-11-28

### Verwijderd

- Alle tijdelijke Deye Remote-Mode-experimenten zijn uit de adapter, API en
  diagnostiek verwijderd: 60-secondentest, heartbeat, setpoint, mode 1/3/5,
  sweep, fallback, directe EMS-test en grid-side-test.
- De Deye-diagnostiek behoudt alleen **Ruwe data**, **registerblok uitlezen**
  en **Remote Mode uitschakelen**.

### Resultaat

- De werkende Remote-Mode-registers zijn gedocumenteerd in de gesprekshistorie:
  `1100`, `1101`, `1104=1`, `1105=5`, `1109`, `1110`, `130`, `172`.
- De native watchdog is tijdens actief laden niet betrouwbaar gebleken; een
  externe fallback blijft nodig.
- Volgende stap: TOU/ERE, in overleg met de gebruiker.

## [1.17.4] — 2026-11-28

### Opgelost

- De fallback-test zet nu **vóór** Remote Mode een tijdelijke `108 = 6 A`
  maximum laadstroom. Met `108 = 0` weigerde de inverter de charge-modus te
  activeren, waardoor de test nooit bij de watchdog kwam.
- De oorspronkelijke `108`-waarde wordt na de test hersteld.

## [1.17.3] — 2026-11-28

### Opgelost

- Deye-writes worden nu met korte tussenpozen verstuurd. De OpenEMS-praktijk
  laat zien dat Deye snelle opeenvolgende writes kan negeren; dit kan de
  watchdog-write hebben beïnvloed.
- De fallback-test wacht expliciet tussen `108`, `172` en de laatste
  `1101`-watchdogwrite.

## [1.17.2] — 2026-11-28

### Opgelost

- De fallback-test armeert de watchdog nu **na** de laatste charge-writes
  (`108`, `172`). Eerdere writes kunnen `1101` resetten, waardoor de watchdog
  niet aftelde tijdens actief laden.

## [1.17.1] — 2026-11-28

### Opgelost

- De fallback-test gebruikt nu dezelfde +2%-doel-SOC als de werkende sweep en
  probeert Remote Mode bij een mislukte eerste activatie nog één keer na een
  korte reset. De vorige test stopte vóór de eigenlijke watchdogtest.

## [1.17.0] — 2026-11-28

### Toegevoegd

- **Fallback-test**: start 300 W laden met `108 = 6 A` als harde stroomcap,
  stopt de heartbeat opzettelijk en wacht 65 seconden. Daarna worden `1100`,
  `172`, `130`, `108` en het batterijvermogen gecontroleerd en direct
  opgeruimd.
- API: `POST /api/diagnostics/{adapter_id}/remote-fallback-test`.

### Veiligheid

- De test detecteert een charge-lek (`172/130` blijven actief) en herstelt
  daarna alle waarden.
- De noodstop kan de fallback-test voortijdig stoppen en opruimen.

## [1.16.2] — 2026-11-28

### Opgelost

- Remote Mode wordt nu **eerst** uitgeschakeld en pas daarna worden
  `172`, `130`, `1108`, `1105`, `1110` en `1111` gereset. Tijdens mode 5 kon
  Deye de charge-enable anders opnieuw actief maken.
- Als `1100` niet direct nul wordt, blijven de herhaalpogingen behouden.

## [1.16.1] — 2026-11-28

### Opgelost

- De noodstop schakelt nu ook `172` (charge enable) uit. Zonder die write kon
  Remote Mode na een laadsessie actief blijven.
- De sweepstatus onderscheidt nu “laden waargenomen maar stoppen mislukt” van
  “geen laden waargenomen”.

## [1.16.0] — 2026-11-28

### Toegevoegd

- **Setpoint-sweep** in mode 5: 0, 300, 600, 1000 en 0 W, elk ongeveer
  10 seconden. Per segment worden samples, steady-state, minimum en maximum
  opgeslagen.
- API: `POST /api/diagnostics/{adapter_id}/remote-charge-sweep`.

### Veiligheid

- Alleen bij SOC 25–96%, target-SOC +2%.
- Na de sweep worden setpoint, target-SOC, charge-enable, mode, Remote Mode en
  watchdog hersteld.

## [1.15.2] — 2026-11-28

### Opgelost

- De noodstop zet nu ook `1110` (target-SOC) op 0. Een achtergebleven
  mode-5-target verhinderde het uitschakelen.
- De batterij-laadtest schrijft nu ook `172 = 3` (grid + PV charge enable).
  Dit is de laad-enable die in de directe EMS-route wordt gebruikt.
- De observatietijd is verlengd naar 15 seconden, omdat de batterij in de
  vorige test pas na afloop leek te laden.

## [1.15.1] — 2026-11-28

### Opgelost

- De noodstop zet nu ook `1111` op 0. Een achtergebleven grid-setpoint
  verhinderde het uitschakelen van Remote Mode na de grid-side-test.
- De grid-side-test is uit de UI/API verwijderd.
- **Batterij-laadtest mode 5** toegevoegd met een negatief `1109`-setpoint.
  Dit is de gedocumenteerde Power+SOC-methode; de signed encoding uit 1.15.0
  maakt dit nu voor het eerst echt testbaar.

## [1.15.0] — 2026-11-28

### Opgelost

- Deye signed registers worden nu als **unsigned two’s-complement** geschreven.
  De fout “value not allowable” kwam van de Python Modbus-library, die
  negatieve waarden vóór verzending weigerde. `-125` wordt nu `65411`
  (`0xFF83`), `-25` wordt `65511` (`0xFFE7`).
- Hierdoor kan Remote Mode met negatieve `1109`- en `1111`-setpoints eindelijk
  op de inverter worden getest.

## [1.14.1] — 2026-11-28

### Toegevoegd

- **Grid-side-test** met `1104 = 2`, `1106 = 0`, een negatief `1111`-setpoint
  (standaard ongeveer 1,5 kW import), `1115 = 999` en
  `166`/`172`/`130` voor laden. Remote Mode wordt na 10 seconden uitgeschakeld
  en alle waarden worden hersteld.
- API: `POST /api/diagnostics/{adapter_id}/grid-side-test`.

### Verwijderd

- De directe EMS-laadtest is uit de UI/API verwijderd; de grid-side-test is de
  volgende onderzoeksrichting.

## [1.14.0] — 2026-11-28

### Toegevoegd

- **Directe Deye-laadtest** met beperkte laadstroom via de EMS-registers:
  `108`, `128`, `130`, `141`, `142`, `166`, `172` en `178`. De test gebruikt
  6 A, een target-SOC van +2% en duurt 10 seconden.
- De noodstop stopt nu ook een actieve directe laadopdracht en herstelt de
  oorspronkelijke EMS-waarden.

### Verwijderd

- De oude Remote-Mode-experimenten voor setpoint, mode 1, mode 3, mode 5,
  SOC+stroom en Power+SOC zijn uit de diagnostiek en API verwijderd. Alleen de
  heartbeat-test, de directe laadtest en de noodstop blijven over.

## [1.13.6] — 2026-11-28

### Opgelost

- Mode 5 (Power+SOC) schrijft `1110` nu altijd expliciet, ook als de target-SOC
  al gelijk was. Zonder die write werd Remote Mode niet actief.
- De write-log toont de geforceerde target-SOC-write.

## [1.13.5] — 2026-11-28

### Toegevoegd

- **Power+SOC-test**: `1105 = 5`, `1110` op +2% SOC en een **positief**
  `1109`-setpoint van ongeveer 300 W. Dit test of mode 5 een positief setpoint
  als laadrichting gebruikt wanneer de doel-SOC boven de huidige SOC ligt.
- API: `POST /api/diagnostics/{adapter_id}/remote-power-soc-test`.

### Veiligheid

- Testduur 5 seconden, maximaal 300 W setpoint.
- Noodstop schakelt eerst grid charge, stroom, power en mode uit.

## [1.13.4] — 2026-11-28

### Veiligheid en werking

- SOC-mode laadt op vol vermogen (waargenomen 7–10,7 kW). De SOC-test combineert
  nu `1105 = 3` met een stroombegrenzing `1108 = 57` (5,7 A) om het laadvermogen
  te beperken.
- De noodstop schrijft nu eerst `130 = 0`, `1108 = 0`, `1109 = 0` en `1105 = 2`
  voordat Remote Mode wordt uitgeschakeld. Dit stopt een actieve laadopdracht
  direct.
- Instellingen worden pas na het uitschakelen van Remote Mode hersteld.

## [1.13.3] — 2026-11-28

### Toegevoegd

- **SOC-laadtest**: `1105 = 3` (battery-side SOC mode), `1110` op ongeveer
  2% boven de huidige SOC, `1109 = 0`. Hiermee kan Deye zelf naar de doel-SOC
  laden zonder een negatief `1109`-setpoint.
- API: `POST /api/diagnostics/{adapter_id}/remote-soc-charge-test`.

### Veiligheid

- Alleen bij SOC boven 25%, doel-SOC boven de huidige SOC.
- Na afloop worden `1105`, `1110`, `130`, Remote Mode en watchdog hersteld.

## [1.13.2] — 2026-11-28

### Opgelost

- De laadstroomtest schakelt nu tijdelijk **grid charge** (`130 = 1`) in.
  Zonder deze enable werd `1108 = 57` alleen als stroomlimiet gebruikt en bleef
  de batterij ontladen.
- `130` wordt vóór de overige waarden teruggezet, zodat laden direct stopt.
- De test rapporteert de oorspronkelijke en herstelde `130`-waarde.

## [1.13.1] — 2026-11-28

### Toegevoegd

- **Laadstroomtest in mode 1**: `1105 = 1`, `1108 = 57` (5,7 A),
  `1110 = 1000`, `1109 = 0`. Dit omzeilt het door de firmware geweigerde
  negatieve `1109`-setpoint.
- API: `POST /api/diagnostics/{adapter_id}/remote-current-charge-test`.

### Veiligheid

- Laadstroomtest alleen 0,1–10 A, 5–15 seconden, SOC tussen 25% en 98%.
- Na afloop worden `1105`, `1108`, `1110`, setpoint, Remote Mode en watchdog
  hersteld.

## [1.13.0] — 2026-11-28

### Toegevoegd

- **Deye laadtest in mode 5** (`Power + SOC`) via de diagnostiek. De test zet
  tijdelijk `1105 = 5`, `1110 = 1000` en `1109 = -25` (ongeveer 300 W laden)
  voor 10 seconden, meet het batterijvermogen en herstelt daarna de
  oorspronkelijke mode en target-SOC.
- API: `POST /api/diagnostics/{adapter_id}/remote-charge-test`.

### Veiligheid

- Laadtest alleen tussen 1 en 300 W, 5–15 seconden, SOC tussen 25% en 98%.
- Na afloop worden setpoint, target-SOC, batterijmode, Remote Mode en watchdog
  hersteld.

## [1.12.4] — 2026-11-28

### Opgelost

- De heartbeat- en setpointtests schreven ook registers die al de juiste
  waarde hadden. Vooral het opnieuw schrijven van `1105`/`1109` kon Remote Mode
  direct weer uitschakelen. Ongewijzigde registers worden nu overgeslagen,
  net als in de werkende 60-secondentest.
- De teststatus bevat nu de daadwerkelijk uitgevoerde writes.

## [1.12.3] — 2026-11-28

### Opgelost

- Bij het uitschakelen van Remote Mode wordt nu ook `1104` teruggezet naar
  `0`. Een achtergebleven `1104 = 1` verhinderde op deze firmware dat een
  nieuwe Remote-Mode-sessie werd geactiveerd.
- De noodstop reset daarmee `1100`, `1101`, `1104` en `1109`.

## [1.12.2] — 2026-11-28

### Opgelost

- Bij het uitschakelen van Remote Mode wordt nu ook de watchdogwaarde
  (`1101`) teruggezet naar `65535`. Een achtergebleven waarde zoals `60` kon
  verhinderen dat een volgende Remote-Mode-sessie werd geactiveerd.
- De noodstop controleert en reset daarmee de volledige Remote-Mode-status.

## [1.12.1] — 2026-11-28

### Opgelost

- Remote Mode wordt nu met herhalingen uitgeschakeld en na elke poging
  gecontroleerd. De vorige test rapporteerde `passed` voordat de uitschakeling
  was bevestigd.
- **Remote Mode uitschakelen**-knop toegevoegd als noodstop.
- Heartbeat- en setpointtests rapporteren nu `remote_disabled`, de
  foutmeldingen en de waarde van `1100` vóór en na het uitschakelen.
- De setpointtest controleert na afloop opnieuw of Remote Mode echt uit is.

## [1.12.0] — 2026-11-28

### Toegevoegd

- **Remote Mode-heartbeattest**: houdt Remote Mode 2 minuten actief met
  setpoint `0`, ververst de 60-secondenwatchdog elke 10 seconden en controleert
  dat Remote Mode actief blijft.
- **Remote Mode-setpointtest**: tijdelijke test van +300 W laden of −300 W
  ontladen gedurende 10 seconden, met batterijvermogen-samples en automatische
  uitschakeling.
- Deye-profielveld `rated_power_w` (12 kW voor het SG05LP3-profiel) voor de
  setpointberekening.
- Veiligheid: setpointtest alleen tussen 1 en 300 W, 5–15 seconden, SOC boven
  25%, en altijd setpoint 0 + Remote Mode uit na afloop.

## [1.11.2] — 2026-11-28

### Opgelost

- De Remote-Mode-test leest de registers na het schrijven opnieuw tot de
  nieuwe waarde zichtbaar is. Voorheen kon de status de oude waarden tonen
  terwijl Remote Mode al actief was.
- De teststatus toont nu ook de resterende watchdogtijd en rapporteert de
  watchdogwaarde in `final_registers`.

## [1.11.1] — 2026-11-28

### Opgelost

- De Deye Remote-Mode-test schrijft nu eerst met Modbus **FC16** en valt
  daarna terug op **FC6**. Sommige Deye-firmware weigert FC6 met een
  `AcknowledgeError`.
- Ongewijzigde Remote-Mode-registers worden overgeslagen.
- Foutmeldingen bevatten nu het registeradres en beide schrijfmethoden.

## [1.11.0] — 2026-11-28

### Toegevoegd

- **Deye Remote Mode watchdog-test** in de diagnostiek. De test schrijft
  tijdelijk Remote Mode in met setpoint `0` en een watchdog van 60 seconden,
  wacht daarna op de automatische uitschakeling en herstelt Remote Mode als dat
  nodig is. Er wordt geen batterijvermogen aangestuurd.
- API: `POST /api/diagnostics/{adapter_id}/remote-mode-test` en
  `GET /api/diagnostics/{adapter_id}/remote-mode-test`.

### Veiligheid

- De test weigert als Remote Mode al actief is.
- Bij fouten of het stoppen van de adapter wordt setpoint 0 en Remote Mode uit
  geschreven.
- De test kan alleen handmatig vanuit **Ruwe data** worden gestart, na
  bevestiging.

## [1.10.2] — 2026-11-28

### Opgelost

- De diagnostiekmodal ververste elke 3 seconden en reset daarbij het
  registeradres, het aantal en het resultaat. Automatisch verversen staat nu
  standaard uit en is handmatig in te schakelen.
- Registervelden en het uitgelezen blok blijven bewaard bij verversen.

## [1.10.1] — 2026-11-28

### Toegevoegd

- **Registerblok-uitlezing** in de Deye-diagnostiek. Met **Ruwe data** kan een
  bereik zoals `1100–1163` of `146–177` worden uitgelezen, inclusief decimale en
  hexadecimale waarden.
- `POST /api/diagnostics/{adapter_id}/registers` voor read-only diagnostiek.
- Hiermee kunnen Remote-Mode- en TOU-registers vóór implementatie worden
  gecontroleerd.

## [1.10.0] — 2026-11-28

### Toegevoegd

- **Alfen Eve-plugin** voor Modbus TCP, inclusief status, vermogen, energie,
  L1–L3-stromen/spanningen, laadstroom, aan/uit en 1P/3P-fasekeuze.
- Alfen heartbeat en dubbele Eve Double-ondersteuning via unit-ID 1/2.
- De lader verschijnt onder **EV-lader → Alfen Eve** in de generieke wizard.

### Opmerking

- Zaptec is nog niet toegevoegd. De EVCC Zaptec-koppeling gebruikt een
  cloud-OAuth-API met accountgegevens en is zonder hardwarevalidatie niet
  betrouwbaar te implementeren. Zaptec-laders die OCPP ondersteunen kunnen via
  de bestaande OCPP-adapter worden gekoppeld.

## [1.9.2] — 2026-11-28

### Opgelost

- De CT-melding werd ook bij niet-Deye-apparaten getoond. Voor RAEDIAN en
  andere plugins verschijnt nu geen “geen CT-registers”-melding meer.

## [1.9.1] — 2026-11-28

### Opgelost

- RAEDIAN ondersteunt nu **Modbus RTU over TCP**, naast Modbus TCP en seriële
  RS485. Dit is de “Netwerk + RS485 + RTU”-variant uit EVCC, voor een
  RS485-naar-Ethernet-adapter die geen Modbus TCP levert.
- De wizard toont drie transporten: Modbus TCP, Modbus RTU over TCP en Modbus
  RTU via USB/RS485.

## [1.9.0] — 2026-11-28

### Toegevoegd

- **RAEDIAN NEO/NEX EV-laderplugin** volgens het lokale Modbus-protocol dat evcc
  gebruikt.
- Transporten: Modbus TCP (poort 502) en RS485/USB (standaard 9600 8N1).
- Lezen van status, vermogen, geladen energie, L1–L3-stromen en spanningen.
- Schrijven van max. laadstroom, start/stop en 1P/3P-fasekeuze.
- De EV-lader verschijnt in de generieke wizard onder **EV-lader → RAEDIAN** en
  wordt als EV-asset aan de app toegevoegd.

## [1.8.0] — 2026-11-28

### Toegevoegd

- **Bewerken** per adapter: dezelfde wizard wordt vooraf ingevuld met de huidige
  host, poort, transport, unit ID, logger-serial, model/profiel, token/API-versie,
  CT-optie en actief-status.
- `PUT /api/setup/devices/{adapter_id}` werkt een bestaande adapter bij zonder
  een dubbele adapter of dubbele assets aan te maken.
- De CT-optie kan later weer worden uitgezet; de Deye-CT-gridasset wordt dan
  verwijderd en de P1 blijft als netmeter.
- Wijzigingen worden live herladen; geen herstart nodig.

### Nog niet

- De **werkmodus van de Deye-omvormer** is geen app-instelling en blijft
  read-only. Schrijven naar werkmodus/TOU wordt pas toegevoegd na validatie op
  echte hardware.

## [1.7.0] — 2026-11-28

### Toegevoegd

- **Ruwe-data-inspecteur** per adapter: knop **Ruwe data** op de adapterkaart.
- `GET /api/diagnostics` en `GET /api/diagnostics/{adapter_id}` met een veilige,
  geredigeerde technische momentopname.
- Deye toont registeradressen, ruwe registers, gedecodeerde waarden, transport en
  profiel; HomeWizard toont de ruwe meetpayload en API-versie.
- De inspecteur ververst automatisch elke 3 seconden en heeft een kopieerknop
  voor de volledige JSON.
- Tokens, wachtwoorden en API-keys worden nooit in diagnostiek getoond.

## [1.6.0] — 2026-11-28

### Toegevoegd

- **Deye externe-CT-netmeter**: in de Deye-wizard kan de gebruiker bevestigen dat
  de drie CT-klemmen direct na de hoofdzekeringen zijn geplaatst. De plugin leest
  dan het Deye-gridvermogen (totaal en L1/L2/L3) en levert een echte
  `MeterReading` met fasecurrenten.
- De Deye-CT krijgt voorrang boven de HomeWizard P1 en voedt de veiligheidslaag.
  De P1 blijft fallback als de CT tijdelijk wegvalt.
- De CT-poll gebruikt een korter interval en een kortere stale-time zodat de
  veiligheidslaag tijdig terugvalt op de P1.
- De wizard toont na de test of de CT-registers gevonden zijn.

### Gewijzigd

- Deye-profiel uitgebreid met grid L1/L2/L3-vermogen (622–624) en
  netspanningen (598–600).
- Adapterprioriteit: een adapter kan een netmeter met hogere prioriteit leveren.

## [1.5.1] — 2026-11-28

### Opgelost

- De device-wizard bleef op “Laden…” staan wanneer de browser nog een oude
  `app.js` uit de cache gebruikte. Statische assets krijgen nu een versie-URL en
  `Cache-Control: no-cache, must-revalidate`.
- Als `/api/setup/categories` toch mislukt, toont de wizard nu de foutmelding in
  plaats van eindeloos te laden.

## [1.5.0] — 2026-11-28

### Toegevoegd

- **Deye hybride-omvormerplugin** met profielgestuurde modelondersteuning.
  Eerste profiel: `SUN-12K-SG05LP3-EU-SM2`, read-only en experimenteel.
- Transporten voor **Solarman V5-dongle** (TCP 8899) en **Modbus TCP /
  RS485-gateway** (TCP 502).
- Deye maakt PV- en batterij-assets aan; de P1 blijft de netmeter.
- **Generieke device-setupwizard**: apparaattype → merk → model → verbinding →
  controleren → toevoegen.
- HomeWizard P1 en Deye gebruiken dezelfde wizardmetadata; nieuwe merken kunnen
  zonder UI-wijziging worden toegevoegd.
- Declaratieve Deye-profielen onder `hems/plugins/deye/profiles/`.

### Gewijzigd

- Het apparaatoverzicht heeft een primaire wizard; ruwe adapters staan onder
  **Geavanceerd**.
- Nieuwe dependency: `pysolarmanv5` voor de Solarman-dongle.

## [1.4.3] — 2026-11-28

### Opgelost

- Een oude adapterwaarschuwing zoals “nog geen HomeWizard-meting” bleef in de
  systeemstatus staan nadat de meter al wel data leverde. Adapterwaarschuwingen
  worden nu per meetcyclus vervangen en verdwijnen automatisch zodra de meting
  succesvol is.
- De dashboardbanner toont daardoor geen verouderde metingswaarschuwing meer.

## [1.4.2] — 2026-11-28

### Gewijzigd

- Adapters en apparaten worden nu **live herladen** na toevoegen, verwijderen of
  wijzigen. Een herstart van de App is niet meer nodig.
- Voor het herladen worden schrijfbare apparaten eerst in een veilige stand
  gezet; daarna worden oude adapters gestopt en nieuwe gestart.
- `restart_required` is na een normale configuratiewijziging `false`; de UI toont
  geen herstartbanner meer.
- De API past `PUT /api/config`, `POST /api/discovery/add`, `DELETE /api/adapters`
  en `DELETE /api/assets` direct toe.

## [1.4.1] — 2026-11-28

### Toegevoegd

- Handmatige v1-toevoeging: kies bij **Apparaat toevoegen** een IP-adres en
  **API v1**; er is geen token of mDNS-detectie nodig.
- v2-certificaatdetectie probeert nu ook de bekende HomeWizard-hostnamen met
  volledige CA-validatie als de eerste certificaatleesactie geen bruikbare naam
  oplevert.

### Gewijzigd

- De handleiding beschrijft zowel de v1- als v2-koppelroute.

## [1.4.0] — 2026-11-28

### Toegevoegd

- **HomeWizard API v1** als tijdelijke/testroute naast API v2. v1 werkt via
  HTTP zonder token en vereist dat **Lokale API** in de HomeWizard-app aan staat.
- Discovery luistert naar zowel `_hwenergy._tcp` (v1) als `_homewizard._tcp` (v2)
  en toont de API-versie op de apparaatkaart.
- v1-apparaten kunnen met één klik worden toegevoegd; v2 behoudt de token- en
  certificaatflow.

### Gewijzigd

- De adapterkeuze ondersteunt nu expliciet `api_version` (`1` of `2`).
- De v2-certificaathostnaam wordt nog steeds automatisch uit het certificaat
  gelezen; v1 slaat TLS volledig over.

## [1.3.3] — 2026-11-28

### Opgelost

- HomeWizard-certificaatvalidatie leest nu de **werkelijke CN/SAN uit het
  certificaat** en gebruikt die exacte hostnaam voor de gevalideerde verbinding.
  De plugin is daardoor niet meer afhankelijk van de productnaam `HWE-P1` of
  `p1dongle` en werkt ook na een firmwarewijziging van HomeWizard.
- De koppeling zonder mDNS-serial is nu ook certificaat-gevalideerd: eerst wordt
  alleen de certificaatnaam gelezen, daarna gaat de tokenaanvraag over een
  verbinding die met de HomeWizard-CA en de juiste hostnaam is gevalideerd.

## [1.3.2] — 2026-11-28

### Toegevoegd

- **Verwijderknop** per adapter en per apparaat in **Instellingen → Apparaten & adapters**.
  Verwijderen gebeurt met bevestiging; de configuratie wordt opgeslagen en de App
  vraagt om een herstart.
- `DELETE /api/adapters/{id}` en `DELETE /api/assets/{id}`.

### Gewijzigd

- De standaardconfiguratie bevat geen lege DSMR-, OCPP-, Modbus-, HA-bridge- of
  SG-Ready-placeholders meer. Alleen de HomeWizard P1-plugin wordt nu gebruikt.
- Bij een upgrade worden uitgeschakelde placeholder-adapters zonder assets
  automatisch opgeruimd. Een echt geconfigureerde adapter blijft staan.
- De simulator en alle bijbehorende demo-assets blijven test-only.

## [1.3.1] — 2026-11-28

### Opgelost

- HomeWizard P1 gebruikte de API-productnaam `HWE-P1` als TLS-hostnaam, terwijl
  het certificaat `appliance/p1dongle/<serial>` gebruikt. De plugin normaliseert
  nu altijd naar `p1dongle`, inclusief bestaande configuraties en de
  koppelingsflow. Dit verhelpt de fout `Hostname mismatch` / `CERTIFICATE_VERIFY_FAILED`
  bij het uitlezen van de P1-meter.

## [1.3.0] — 2026-11-28

### Gewijzigd

- De productieconfiguratie start **zonder simulatiedevices**: alleen een lege
  woning, prijsdashboard en de uitnodiging om de HomeWizard P1 te koppelen.
- De simulator is nu een **test-only plugin**. Hij blijft voor automated tests en
  lokale ontwikkeling bestaan, maar wordt niet meer in de standaardconfiguratie
  of discovery-UI gebruikt.
- Bij een upgrade worden een bestaande simulator-adapter en alle bijbehorende
  assets (demo-grid, PV, batterij, EV, warmtepomp) automatisch verwijderd. Echte
  adapters en assets blijven staan.
- Zonder apparaten staat de runtime in **dry-run** en toont het dashboard een
  duidelijke “nog geen apparaat gekoppeld”-status.
- De HA App-optie `demo` is verwijderd; prijsbron en apparaten worden via de UI
  ingesteld.

## [1.2.0] — 2026-11-28

### Toegevoegd

- **Modulair device-pluginframework** met `PluginManifest`, `DiscoveredDevice`,
  `PairingResult` en automatische discovery van pluginmappen. Er is geen centrale
  adaptermap meer.
- **HomeWizard P1-plugin** voor de lokale API v2: mDNS-detectie, handmatig IP,
  optionele `/24`-subnet-scan, eenmalige tokenkoppeling met de fysieke P1-knop,
  certificaatvalidatie via de gebundelde HomeWizard CA en 1s-polling.
- Discovery-API en UI onder **Apparaten & adapters → Apparaat toevoegen**, met
  expliciete bevestiging voordat een meter wordt toegevoegd.
- Achtergronddetectie bij het opstarten en iedere vijf minuten.
- `docs/PLUGINS.md` en plugin-specifieke README.

### Gewijzigd

- Alle bestaande adapters (simulator, DSMR P1, OCPP, Modbus, HA-bridge, SG-Ready)
  worden via dunne built-in plugins geregistreerd.
- Een nieuwe slimme meter neemt bij een demo-installatie de bestaande
  simulator-`grid`-asset over; de simulator blijft voor PV/accu/EV beschikbaar.
- Home Assistant App-opties bevatten geen contract- of tariefvelden meer; die
  lopen via de prijsbron-wizard.

### Beveiliging en betrouwbaarheid

- HomeWizard-tokens en -metingen blijven lokaal; er is geen cloudkoppeling.
- De P1-plugin is read-only en levert bij een verouderde meting geen
  `MeterReading`; de dead-man's switch blijft actief.
- API v1 van HomeWizard wordt niet ondersteund; alleen v2 (HTTPS + token).

## [1.1.0] — 2026-11-28

## [1.1.0] — 2026-11-28

### Toegevoegd

- Geleide **prijsbron-wizard** in Instellingen → Contract & tarief:
  prijsbron → leverancier → kwartier/uur → controle.
- Catalogue van 34 epexprijzen.nl-leveranciers met naam, product, standaardinterval,
  vastrecht en teruglevercomponent (gecontroleerd 2026-11-28). Alle waarden zijn in de
  reviewstap aanpasbaar.
- `setup_completed`-status: de optimizer wacht op een expliciete bron- en
  leverancierskeuze. Het dashboard toont een setupmelding en de wizard opent automatisch.
- **CHANGELOG.md** en versienummer 1.1.0.

### Gewijzigd

- epexprijzen.nl is de enige dynamische prijsbron; de all-in API-prijs wordt één op één
  gebruikt en voor weergave uitgesplitst.
- Handmatige tarieven zijn alleen beschikbaar voor een **vast** contract.
- Een oude EnergyZero/ENTSO-E-configuratie wordt gemigreerd maar blijft setup-plichtig;
  de gebruiker bevestigt de nieuwe bron in de wizard.
- De webinterface toont de bron, leverancier, het interval en de teruglevercomponent
  vóór opslaan.

### Verwijderd

- EnergyZero- en ENTSO-E-providers, bijbehorende configuratievelden, UI-opties en
  documentatie.
- Vrije contracttypekeuze in de wizard; het type volgt uit de bron en het interval.

## [1.0.2] — 2026-11-28

### Toegevoegd

- epexprijzen.nl open API als prijsbron (kwartier- en uurprijzen, per leverancier).
- `epexprijzen_provider`, configureerbare API-URL en all-in prijsverwerking zonder
  dubbele energiebelasting of leveranciersopslag.

### Opgelost

- Webinterfacepad bij een non-editable installatie (`/app/web`) en expliciete
  `HEMS_WEB_DIR` in de Docker-images.

## [1.0.1] — 2026-11-28

### Opgelost

- Webmap werd in de container in `site-packages/web` gezocht; nu worden bronmap,
  werkmap en `/app/web` geprobeerd.

## [1.0.0] — 2026-11-28

### Toegevoegd

- Eerste release: MPC/MILP-optimizer, Nederlandse tariefmotor, 1s-veiligheidslus,
  DSMR/OCPP/Modbus/HA-bridge-adapters, SQLite/PostgreSQL-grootboek, EV/MID/ERE-declaratie,
  FastAPI-API, webinterface, Docker-image en self-contained Home Assistant App.
