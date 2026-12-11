# Beta als lokale Home Assistant add-on

## Waarom

De losse Docker-container buiten Supervisor gaf de melding
“niet-ondersteunde software”. Voor testen op Home Assistant is een lokale
add-on de normale route:

- Supervisor bouwt en start de app;
- eigen Ingress-paneel in het HA-zijmenu;
- eigen add-on-data;
- logs en opties in de HA-interface;
- geen extra losse container.

## Stage

```bash
./scripts/stage_beta_addon.sh
```

Of direct naar de HA-host:

```bash
./scripts/stage_beta_addon.sh /tmp/kd_energy_control_beta
```

De stage heeft een eigen config:

```text
naam:       KD Energy Control Beta
slug:       kd_energy_control_beta
paneel:     KD Energy Beta
boot:       manual
safe_mode:  true (standaard)
poorten:    geen directe hostpoorten
```

## Installeren

1. Kopieer de map naar `/addons/kd_energy_control_beta`.
2. Instellingen → Add-ons → Add-on Store → Lokale add-ons.
3. **KD Energy Control Beta** installeren.
4. Nog niet starten; eerst de read-only Deye-configuratie in
   `/data/config.json` van de add-on zetten.
5. Starten en openen via het HA-zijmenu.

## Read-only testconfiguratie

De configuratie moet:

- alleen de Deye-adapter bevatten;
- `control_enabled=false` hebben;
- `safe_mode=true` en `optimizer.dry_run=true` hebben;
- geen HA-, ERE- of MQTT-tokens bevatten.

Sinds 1.146.0-beta.6 staan de control-plane en de data-health-gate altijd aan;
de bijbehorende feature flags zijn vervallen. Oude configuraties met die
sleutels worden bij het laden genegeerd.

## Later

Voor gecontroleerde schrijftests worden `safe_mode`, `dry_run` en
`control_enabled` pas na een expliciet testvenster aangepast.

## Installatie op de test-HA (2026-12-10)

De lokale beta-add-on is geïnstalleerd via Supervisor:

```text
naam:           KD Energy Control Beta
slug:           local_kd_energy_control_beta
repository:     local
state:          started
ingress_panel:  true
versie:         1.144.0
```

Configuratie in de add-on-data:

```text
alleen Deye-adapter
control_enabled = false
safe_mode = true
optimizer.dry_run = true
geen HA/ERE/MQTT-tokens
```

Live controle:

```text
Deye-adapter: online
warnings: geen
commands: 0
```

De add-on is bereikbaar via het HA-zijmenu **KD Energy Beta** en via
Instellingen → Add-ons → KD Energy Control Beta → Open webinterface.

De losse Docker-beta en de SSH-tunnel zijn verwijderd.
