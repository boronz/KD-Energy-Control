# Beta-omgeving

De beta draait **naast** de productie-add-on en gebruikt aparte poorten en data.

## Starten

```bash
docker compose -f docker-compose.beta.yml up -d --build
```

- web/API: <http://localhost:8096>
- OCPP: poort 9002
- data: `.hems-beta/data/`
- image: `kd-energy-control:beta`

## Bewust gescheiden

| Onderdeel | Productie | Beta |
|---|---|---|
| HA-add-on | `kd_energy_control` | niet aangeraakt |
| webpoort | 8098 | 8096 |
| OCPP | 9000 | 9002 |
| data | `/data` in add-on | `.hems-beta/data` |
| config | productie-add-on | `.hems-beta/data/config.json` |

## Veiligheidsregels

- Kopieer nooit automatisch de productie-database naar beta.
- Gebruik aparte testapparaten of een simulator.
- Laat de beta niet schrijven naar dezelfde Deye/laadpaal als productie.
- Zet feature flags in beta expliciet aan per fase.
- Verwijder de beta-container met:

```bash
docker compose -f docker-compose.beta.yml down
```

## Feature flags

```json
{
  "features": {
    "control_plane": false,
    "data_health": false,
    "multi_asset": false,
    "api_v1": false
  }
}
```

Deze velden zijn in fase 0 toegevoegd en staan standaard uit. Ze worden per
fase geactiveerd.


## Hostvalidatie

Op de HA-host zijn 8097 en 9001 al door een andere dienst bezet. Daarom is de
testomgeving daar gestart op **8096** (web) en **9002** (OCPP), uitsluitend
gebonden aan `127.0.0.1`.

Gecontroleerd:

```text
GET http://127.0.0.1:8096/api/health → 200
webinterface → KD Energy
database → true
adapters → []   (lege testconfig, geen productiehardware)
status → degraded (verwacht zonder setup)
```
