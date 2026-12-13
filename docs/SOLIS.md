# Solis-omvormers

De Solis-plugin leest S5- en S6-hybride omvormers vanaf 2020 uit via
Modbus TCP of RS485. Remote Dispatch wordt alleen geactiveerd als de omvormer
register `34502` met `0xAA55` beantwoordt. Zonder die bevestiging blijft de
plugin read-only.

> **Status:** **niet op echte hardware gevalideerd.** De moderne Remote
> Dispatch is geïmplementeerd en met registertests gedekt. Legacy RC is
> **experimenteel**, schrijft naar oudere registers en is niet aanbevolen voor
> continue sturing. De firmware-eis hieronder is een advies, geen harde check in
> de plugin.

## Aansluiten

### WiFi/LAN-stick

- gebruik de **S2-WL-ST** logger met firmware **≥ 100101B4**;
- Modbus TCP, poort **502**, unit-id meestal **1**;
- de stick kan de SolisCloud-verbinding verliezen zolang een lokale
  Modbus-sessie openstaat;
- langdurige TCP-sessies kunnen door de stick worden gesloten.

### RS485

- **S5:** COM-poort (pinnen 3 en 4);
- **S6:** aparte RS485-poort;
- **9600 baud, 8 databits, 1 stopbit, geen pariteit**;
- gebruik bij voorkeur een RS485-naar-Ethernet-gateway voor continue sturing.

## Supportniveaus

| Situatie | Gedrag |
|---|---|
| Model bekend, `34502 = 0xAA55` | moderne Remote Dispatch |
| Model bekend, geen `0xAA55` | read-only; legacy RC alleen expliciet |
| Model onbekend, batterijregisters leesbaar | hybride read-only/Remote indien ondersteund |
| Grid-tied model | read-only; geen batterij-`SET_POWER` |

De moderne besturing gebruikt:

- `44100 = 1` (Remote Dispatch aan);
- `44101 = 5` (failsafe in minuten);
- `44105 = 2` (charge/discharge);
- `44106/44107` (signed power, **10 W-eenheden**);
- `44108` (grid-charge-bit).

De controller ververst binnen de failsafe, controleert de readback en schrijft
bij stoppen `44100 = 0`. Bij een verbindingsverlies valt de omvormer na de
failsafe terug op zijn lokale werking.

## Testen

1. Sluit alleen aan en laat de plugin **read-only** draaien.
2. Controleer model, firmware, fase en `34502` in de preview.
3. Vergelijk PV-, batterij- en netwaarden met de Solis-app.
4. Zet `control_enabled` pas daarna aan.
5. Test met een kleine setpointstap (bijvoorbeeld 500 W).
6. Test release, app-herstart en het lostrekken van de netwerkkabel.
7. Controleer of de omvormer na de failsafe terugkeert naar de eigen modus.

Deel bij een test graag:

- model en firmware;
- 1- of 3-fase;
- transport (stick of RS485);
- de preview/diagnostics;
- of `34502` `0xAA55` teruggeeft;
- het resultaat van de 500 W-test.

## Beperkingen

- De registerkaart is gebaseerd op de officiële Solis-documentatie en bekende
  S5/S6-profielen. Firmware kan afwijken.
- De plugin doet altijd een supportcheck en readback; zonder bevestiging wordt
  niet geschreven.
- Legacy RC is experimenteel en niet RAM-only gegarandeerd.
- Nog geen hardwarevalidatie in deze repository.
