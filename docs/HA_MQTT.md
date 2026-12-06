# Home Assistant MQTT-export

De HEMS publiceert EV-sensoren via **MQTT Discovery**. Home Assistant maakt de
entiteiten automatisch aan.

## Broker

Instellingen → **Home Assistant**:

- host: `core-mosquitto` bij de Mosquitto-add-on;
- poort: `1883`;
- gebruikersnaam/wachtwoord van een MQTT-gebruiker;
- TLS alleen aanzetten als de broker dat vereist.

De knop **Verbinding testen** gebruikt de huidige velden, ook zonder opslaan.

## Entiteiten

Per EV-laadpaal:

| Entiteit | Eenheid | Geschikt voor Energy Dashboard |
|---|---|---|
| EV-laadvermogen | W | nee |
| EV-energie totaal | kWh | ja (`total_increasing`) |
| EV-energie vandaag | kWh | ja (`total_increasing`) |
| EV-sessie-energie | kWh | nee |
| EV-sessiekosten | EUR | nee |
| EV-SOC | % | nee |
| EV laadt | — | nee |
| EV-status | — | nee |

De totale energieteller komt uit het grootboek en blijft na een herstart
doorlopen. De dagsensor reset om lokale middernacht.

## Topics

```text
kden/ev/<asset_id>/state
kden/status
homeassistant/sensor/kden_ev_<asset_id>/<object>/config
homeassistant/binary_sensor/kden_ev_<asset_id>/charging/config
```

De state- en config-topics zijn retained. De beschikbaarheid gebruikt
`kden/status` met `online`/`offline` (inclusief MQTT last will).

## Energy Dashboard

Voeg in Home Assistant **EV-energie totaal** toe als individueel apparaat.
Gebruik niet de sessie-energie: die reset per laadsessie.
