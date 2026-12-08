# KD Energy Control — Home Assistant App

Deze map is de complete, self-contained Home Assistant App. Home Assistant bouwt de image
lokaal uit `src/`; er is geen registry-image nodig.

## Installeren via de repository

1. **Instellingen → Add-ons → Add-on Store → ⋮ → Repositories**.
2. Voeg toe: `https://github.com/KDCapital/KD-Energy-Control`.
3. Zoek **KD Energy Control** en kies **Installeren**.
4. Start de App en open hem via het zijpaneel (Ingress).

De eerste build duurt 5–15 minuten. Daarna blijven `/data` en de configuratie bewaard bij
updates.

## Optioneel lokaal stagen

```bash
scripts/stage_ha_app.sh /addons/kd_energy_control
```

Daarna verschijnt de App onder **Local add-ons**.

## Poorten

| Poort | Gebruik |
|---|---|
| 8099 | Interne webinterface (via Ingress) |
| 8098 | Gepubliceerde directe web/API-poort; standaard geblokkeerd |
| 9000 | OCPP 1.6J Central System voor de laadpaal |

## Directe API tijdelijk openzetten

Standaard is de directe poort geblokkeerd; alleen de HA-ingress, localhost en
de Supervisor-netwerken mogen doorlopen. Zet in de App-configuratie:

```yaml
direct_api: true
admin_password: "<sterk-tijdelijk-wachtwoord>"
dev_api: true
```

Daarna is de API bereikbaar op `http://<ha-host>:8098` met:

```text
X-HEMS-Token: <admin_password>
```

Zet `direct_api` en `dev_api` daarna weer uit.

## Data

`/data` bevat `config.json`, `hems.db`, `logs/` en `exports/`. Maak hier een back-up van.
