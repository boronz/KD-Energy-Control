# Deye hybride omvormers

Eén plugin voor de 3-fase LV- en HV-families. De plugin leest bij het starten de
identiteit uit de registers 000–059 en kiest daarna het juiste familieprofiel.
Daardoor is er geen aparte plugin of YAML per model nodig.

> **Status:** **werkend en live getest** op de referentie-opstelling. Niet elk
> model en niet elke firmware is gevalideerd. Besturing is opt-in en staat
> standaard uit.

## Aansluiten

| Transport | Gebruik |
|---|---|
| `modbus_tcp` | RS485-naar-TCP-gateway, poort 502. Aanbevolen productieroute. |
| `solarman_v5` | Solarman Wi-Fi/LAN-dongle, poort 8899. |

De wizard vraagt om:

- host, transport en poort;
- de Solarman-loggerserie (alleen bij Solarman V5);
- batterijcapaciteit, max. laad-/ontlaadvermogen en min./max./reserve-SOC;
- of de Deye-CT als netmeter wordt gebruikt;
- of batterijbesturing via Remote Mode aan staat (standaard uit).

De Deye-CT mag alleen als netmeter worden gebruikt als hij direct na de
hoofdzekering op L1/L2/L3 zit. Standaard blijft de P1 de netmeter.
De Deye-CT is fallback en controle wanneer de P1 ontbreekt of verouderd is.
Het Modbus TCP-transport herhaalt een mislukte leesactie één keer voordat de
adapter als offline wordt gemarkeerd; dit voorkomt dat een losse time-out de
batterijregeling onnodig laat wegvallen.

## Besturing

Batterijbesturing is opt-in en gebruikt Remote Mode (1100–1110), niet de
TOU-registers. De normale besturing schrijft uitsluitend 1100, 1101, 1104, 1105,
1109 en 1110 en zet de watchdog vóór het activeren. `Allow_Remote` (register 228, bits
14–15) wordt als diagnostische waarde gelezen, maar is geen harde blokkade: de
plugin probeert `1100` altijd en bewaakt met de effectiviteitsmonitor of de
batterij het setpoint volgt. `1100` blijft de daadwerkelijke
Remote-Mode-activatie; `228` is alleen de toestemmingsbit. De probe kan `228`
desgewenst expliciet zetten.

De standaardwerkmodus is zero export. De plugin laat 141/142/145/146 ongemoeid
en gebruikt standaard een gesloten laadlimiter op het gemeten netvermogen om
netladen te voorkomen. Netladen is opt-in: zet in de batterijconfiguratie zowel
`allow_grid_charge` als `grid_charge_tax_ack` aan. De optimizer plant dan
netladen en de controller schakelt voor die laadopdracht de zero-export-
laadlimiter uit. De omvormer moet zelf netladen toestaan (register 130) en een
voldoende netlaadstroom (128) hebben; de plugin schrijft die registers niet.

Bij een storing of procescrash valt de omvormer via de watchdog terug op zijn
lokale regeling. Na een herstart herstelt de controller Remote Mode en
controleert de readback; mislukt dat, dan verschijnt een expliciete waarschuwing.

## WiFi-logger

Voor de bekabelde Modbus TCP-route moet de WiFi-dongle verwijderd worden; de
dongle en de gateway kunnen anders om dezelfde RS485-bus of cloud concurreren.
Bij Solarman V5 is de dongle juist de transportlaag; zet dan de Solarman-cloud
uit, want de logger accepteert meestal maar één master.

## Diagnostiek

De adapterkaart toont het gedecodeerde profiel, de identiteit, de ruwe waarden en
de control-status. Met **Ruwe data** en
`POST /api/diagnostics/{adapter_id}/registers` kunnen registerblokken worden
uitgelezen. Er is geen schrijf-API voor ruwe registers.

De Deye-test in de diagnostiek ondersteunt:

- `allow_remote`, `cycle`, `hold`, `charge`, `charge_high`, `discharge`;
- `watchdog`, `ramp_charge`, `ramp_discharge`;
- `power_w` (0–12000), `duration_s` (2–300) en `settle_s` (0–30).

Tests vereisen `confirm: true` en tonen het resultaat als JSON. De UI toont
zeven testknoppen, waaronder de 12 kW-test met instelbare duur. De
probe- en acceptatieprocedure staat in
[REMOTE-MODE-PROBE.md](deye/REMOTE-MODE-PROBE.md).

## Grenzen en beperkingen

- Niet elk Deye-model/firmware is gevalideerd; de plugin doet een
  identiteitscheck en supportcheck.
- De plugin schrijft geen persistente TOU- of configuratieregisters.
- Netladen vereist zowel de configuratievlaggen als ondersteuning in de
  omvormer.
- `readback` is voor Deye daadwerkelijk geïmplementeerd.
- De exacte model- en firmwarematrix staat in de changelog en de probeverslagen;
  raadpleeg bij twijfel de diagnostiek vóór je besturing aanzet.
