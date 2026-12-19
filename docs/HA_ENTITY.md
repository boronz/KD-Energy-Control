# Home Assistant-entiteit als stekker

Met deze plugin kies je een bestaand Home Assistant-apparaat en mapt de
gewenste entiteiten. De HEMS leest via de HA REST-API en schakelt via
HA-services.

Sinds 1.170.0 biedt ook de universele `homeassistant`-adapter in de gewone
wizard keuzelijsten voor vermogen, energie en schakelaar. Bestaande adapters
met één asset kun je via **Wijzig setup** opnieuw laten uitlezen en de mapping
handmatig corrigeren.

> **Status:** beschikbaar, maar **niet op echte hardware gevalideerd** en
> deels compatibiliteit. Nieuwe installaties gebruiken bij voorkeur de
> universele `homeassistant`-adapter of de directe Zigbee2MQTT-plugin.

## Toevoegen

1. Instellingen → **Slimme apparaten** → **Slimme stekker toevoegen**.
2. Kies **Home Assistant entiteit**.
3. Gebruik de gedeelde HA-URL en het token onder **Koppelingen**, of vul ze in
   de wizard in.
4. Klik **Apparaten ophalen** en kies het apparaat, bijvoorbeeld een
   Zigbee2MQTT-stekker.
5. Kies:
   - de vermogensmeting (W);
   - de energiemeting (kWh), indien aanwezig;
   - de schakelaar, indien aanwezig.
6. Sla op.

## Werking

- Vermogen en energie worden als `smart_plug`-asset in het grootboek opgenomen.
- De schakelaar verschijnt op het Overzicht.
- Schakelen gebeurt via `switch.turn_on` / `switch.turn_off`, of de juiste
  service voor `light`, `fan` of `input_boolean`.
- De plugin leest in batches via `/api/states`.

## Beperkingen

- Alleen apparaten die in Home Assistant zichtbaar zijn.
- Je moet zelf de juiste entiteiten kiezen; er is geen garantie dat een
  willekeurige HA-integratie de benodigde vermogens- of energiesensoren heeft.
- De bestaande Weheat-mapping staat hier los van.
- De plugin is niet op echte hardware gevalideerd; test de mapping voordat je
  erop vertrouwt.
