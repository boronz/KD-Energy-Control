# Plugin- en capability-inventarisatie

> Baseline: 1.144.0 op `main`, inventarisatie op `beta/control-plane`.
> Dit is de **huidige** werkelijkheid, niet het einddoel.

## 1. Command-acties

De kern kent deze acties:

| Actie | Betekenis |
|---|---|
| `SET_POWER` | (ont)laden met een vermogen in W |
| `SET_CURRENT` | laadstroom in A |
| `SET_ON_OFF` | aan/uit |
| `SET_CHARGING_PROFILE` | laadprofiel/limiet |
| `SET_SOC_TARGET` | SoC-doel |
| `SET_PHASE_MODE` | 1- of 3-fase |
| `CURTAIL` | PV beperken |
| `SG_READY` | warmtepompstand |
| `NOOP` | geen actie |

Batterijmodi:

```text
setpoint          exact vermogen
hold              expliciete 0 W Hold
self_consumption  lokale CT/zero-export volgen
```

## 2. Huidige plugins

| Plugin | Transport | Capabilities | Schrijf-acties | Bijzonderheden |
|---|---|---|---|---|
| **Deye** | Modbus TCP / Solarman | power, SOC, temperatuur, SET_POWER | `SET_POWER` | setpoint, hold, self_consumption; payload `allow_grid_charge`; CT-registers ~4 s |
| **Solis** | Modbus | power, energy, SOC, temperatuur, SET_POWER | `SET_POWER` | setpoint en self_consumption; geen expliciete hold-mode |
| **Marstek** | Modbus | power, SOC, temperatuur, SET_POWER | `SET_POWER` | setpoint en hold; enkelfase-accu |
| **Generieke Modbus** | Modbus | power, energy, SOC, SET_POWER, CURTAIL | `SET_POWER`, `CURTAIL`, eventueel `SET_ON_OFF` | registermapping per asset |
| **RAEDIAN** | Modbus TCP/RTU/RS485 | power, energy, fasen, SET_CURRENT, SET_ON_OFF, SET_PHASE_MODE | `SET_CURRENT`, `SET_ON_OFF`, `SET_PHASE_MODE`, `SET_CHARGING_PROFILE` | één globale stroom; geen aparte stroom per fase |
| **Alfen** | Modbus | power, energy, fasen, SET_CURRENT, SET_ON_OFF, SET_PHASE_MODE | `SET_CURRENT`, `SET_ON_OFF`, `SET_PHASE_MODE` | geen aparte stroom per fase |
| **OCPP** | WebSocket/OCPP 1.6J | power, energy, SET_CURRENT, SET_CHARGING_PROFILE, SET_ON_OFF, RFID, MID | `SET_CURRENT`, `SET_POWER`, `SET_CHARGING_PROFILE`, `SET_ON_OFF`, `CURTAIL` | geen `SET_PHASE_MODE`; SoC-doel is no-op |
| **Zigbee2MQTT** | MQTT | power, energy, SET_ON_OFF | `SET_ON_OFF` | slimme stekker/schakelaar |
| **Home Assistant universeel** | HA REST | afhankelijk van asset | `SET_POWER`, `SET_CURRENT`, `SET_CHARGING_PROFILE`, `SET_ON_OFF`, `CURTAIL` | `SET_SOC_TARGET` wordt niet aangeroepen |
| **SG-Ready** | Modbus/relais | SET_ON_OFF, SG_READY, temperatuur | `SG_READY`, `SET_ON_OFF` | warmtepomp/back-up |
| **Weheat** | HA | power, temperatuur | geen | alleen lezen |
| **DSMR/P1** | seriële poort | power, energy, fasen | geen | alleen meten |
| **HomeWizard P1** | HTTP | power, energy, fasen | geen | alleen meten |
| **Simulator** | intern | vrijwel alles | alle acties | voor tests en demo |

## 3. Doelcontract per apparaatrol

### Batterij

```text
signed power          laden positief, ontladen negatief
min/max charge
min/max discharge
SOC-grenzen
hold-ondersteuning
self-consumption-ondersteuning
readback
grid-charge toestemming
fase-aantal
rate limit
```

### EV-lader

```text
current min/max
current in A
1/3-fase ondersteuning
fasekeuze (welke fase, indien hardware dit kan)
start/stop
charging profile
kabel/plug-status
sessie-identiteit
readback
```

### PV-omvormer

```text
curtail-limiet
uit/aan
meetwaarden
readback
```

### Warmtepomp

```text
aan/uit
SG-Ready-stand
thermische limieten
read-only-fallback
```

### Slimme last

```text
aan/uit
minimale aan/uit-tijd
meetwaarden
prioriteit voor lastafschakeling
```

## 4. Belangrijkste hiaten

1. **Capabilities zijn te grof.** `SET_POWER` zegt niet welke modes, grenzen of
   readback een apparaat heeft.
2. **Geen per-fase EV-sturing.** RAEDIAN en Alfen ondersteunen alleen totale
   stroom en 1/3-fase.
3. **Geen uniforme readback.** Niet elk commando heeft dezelfde bevestiging.
4. **OCPP 1.6 kent geen SoC-doel.** Dat moet expliciet een no-op blijven.
5. **Warmtepomp is vaak read-only.** Dat moet een capability zijn, geen
   aanname.
6. **Plugin-specifieke modes lekken naar de kern.** `hold` en
   `self_consumption` worden nu op meerdere plekken geïnterpreteerd.

## 5. Conformance-eisen voor nieuwe plugins

Een plugin is pas toelaatbaar als:

- capabilities correct zijn;
- elke actie readback of een expliciete no-op heeft;
- veilige stand gedocumenteerd is;
- stale/unknown gedrag beschreven is;
- transport- en firmwarebeperkingen bekend zijn;
- contracttests bestaan;
- de plugin geen `hems.runtime` importeert;
- falen nooit een exception naar de control-plane laat ontsnappen.
