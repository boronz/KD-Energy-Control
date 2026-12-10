# Device registry en action-contracten

## Doel

De planner en adapters werkten tot nu toe vooral met vaste config-ids:

```text
battery
ev_charger
pv
heat_pump
```

Het register voegt een rol- en contractlaag toe, zodat meerdere apparaten
dezelfde rol kunnen hebben en de rest van het systeem niet van ids hoeft af te
hangen.

## Rollen

```text
grid_meter
battery
ev_charger
pv_inverter
heat_pump
smart_load
other
```

Per rol is één apparaat primair. Dat primaire apparaat volgt uit de bestaande
config (`battery.asset_id`, `ev.asset_id`, `heat_pump.asset_id`).

## Action-contract

Per apparaat wordt afgeleid welke acties het werkelijk ondersteunt:

```text
SET_POWER
SET_CURRENT
SET_ON_OFF
SET_CHARGING_PROFILE
SET_SOC_TARGET
SET_PHASE_MODE
CURTAIL
SG_READY
```

Batterijcontract:

```text
setpoint          altijd
hold              Deye / Marstek
self_consumption  Deye / Solis
readback          ja voor SET_POWER
```

EV-contract:

```text
SET_CURRENT
SET_PHASE_MODE   alleen als de plugin die capability heeft
SET_CHARGING_PROFILE
```

PV-contract:

```text
CURTAIL
```

Warmtepomp:

```text
SET_ON_OFF
SG_READY
```

## API

`GET /api/devices` bevat nu:

```json
{
  "devices": [
    {
      "config": {},
      "state": {},
      "descriptor": {
        "asset_id": "battery",
        "role": "battery",
        "primary": true,
        "writable": true,
        "capabilities": ["set_power"],
        "contracts": [
          {
            "action": "set_power",
            "modes": ["setpoint", "hold", "self_consumption"],
            "readback": true
          }
        ]
      }
    }
  ],
  "registry": [],
  "adapters": {}
}
```

## Pluginmanifests

Plugins publiceren hun contracten nu expliciet via
`PluginManifest.commands`:

```python
commands=(
    PluginCommandContract(
        action=CommandAction.SET_POWER,
        modes=("setpoint", "hold", "self_consumption"),
        readback=True,
    ),
)
```

De registry gebruikt die contracten als ze aanwezig zijn en valt anders terug
op de capabilities. Daarmee is de plugin eigenaar van zijn eigen mogelijkheden.

## Grenzen

De conformance-harness die plugincontracten tegen de adapter en tests
controleert, volgt in een latere slice. De planner gebruikt nog de bestaande
config-ids als primaire ingang.
