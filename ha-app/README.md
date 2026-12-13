# KD Energy Control — Home Assistant App

> **1.152.0-beta.1** — deze bèta brengt de planner terug tot drie modi:
> **Kostenminimalisatie**, **Zelfconsumptie** (samenvoeging van "Eigen zon" en
> "Zelfvoorzienend") en de nieuwe stand **Uit**. De vijf niet-afgemaakte modi
> (piekbewaking, comfort, back-up, accu sparen en max-power arbitrage) zijn
> verwijderd. Bestaande configuraties migreren automatisch; de vergelijking
> toont beide modi plus "geen slimme sturing". Zie de hoofd-`CHANGELOG.md` voor
> details.


Deze map is de complete, self-contained Home Assistant App. Bij een update haalt Home
Assistant de kant-en-klare multi-arch image uit GitHub Container Registry
(`ghcr.io/boronz/kd-energy-control-addon`, tag = `version`). De image wordt door
GitHub Actions gebouwd uit `ha-app/`; de HA-machine bouwt dus niet meer lokaal en
er groeit geen Docker-buildcache meer op de HA-host.

Voor lokaal ontwikkelen kan de App nog steeds lokaal gebouwd worden: staging
verwijdert de `image:`-regel, waarna Supervisor de `Dockerfile` gebruikt.

## Installeren via de repository

1. **Instellingen → Add-ons → Add-on Store → ⋮ → Repositories**.
2. Voeg toe: `https://github.com/boronz/KD-Energy-Control`.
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
