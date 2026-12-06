# Zigbee2MQTT-apparaten

De plugin ondersteunt slimme stekkers, schakelaars en energiemeters die via
Zigbee2MQTT op MQTT staan.

## Toevoegen

1. Instellingen → Algemeen & net → **Slimme stekker**.
2. Kies **Zigbee2MQTT**.
3. Vul de MQTT-broker in:
   - host `core-mosquitto` bij de Home Assistant Mosquitto-add-on;
   - poort `1883`;
   - gebruikersnaam/wachtwoord;
   - TLS alleen als de broker dat vereist.
4. Vul de **friendly name** in, precies zoals boven het apparaat in
   Zigbee2MQTT staat.
5. Kies de rol:
   - **Slimme stekker** — meten en schakelen;
   - **Schakelaar** — schakelen;
   - **Energiemeter** — alleen meten.
6. Test de verbinding en sla op.

Het state-topic is standaard:

```text
zigbee2mqtt/<friendly_name>
```

## Velden

Standaard worden deze JSON-velden gebruikt:

| Veld | Betekenis |
|---|---|
| `state` | `ON` / `OFF` |
| `power` | watt |
| `energy` | kWh |
| `voltage` | volt |
| `current` | ampère |

Wijkt je apparaat af, dan kun je de veldnamen in de wizard aanpassen.

## Bediening

Schakelbare apparaten verschijnen op het Overzicht onder **Slimme stekkers en
schakelaars**. Daar zie je state, vermogen en energie en kun je ze aan- of
uitzetten.

Dezelfde actie is beschikbaar via:

```text
POST /api/devices/{asset_id}/command
{"action": "set_on_off", "value": 1}
```

De plugin wacht na het commando op de terugmelding van Zigbee2MQTT. Zonder
bevestiging binnen 5 seconden wordt de actie als mislukt gemeld.

## Kosten

Een slimme stekker of energiemeter wordt als `smart_plug`-asset in het
grootboek opgenomen. De gemeten kWh en het vermogen worden per kwartier
verwerkt, zodat de kosten met de geldende tarieven kunnen worden berekend.
