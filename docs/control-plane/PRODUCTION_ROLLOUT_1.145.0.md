# Productie-uitrol 1.145.0

> **Update 2026-12-11:** dit is een historisch uitrolplan. De feature flags
> (`control_plane`, `shadow_control_plane`, `data_health`, `api_v1`) zijn in
> 1.146.0-beta.6 verwijderd; deze lagen staan altijd aan. Oude
> configuratiesleutels worden bij het laden genegeerd.

## Status

Release-branch:

```text
release/1.145.0
```

Bevat de volledige beta-architectuur, versie 1.145.0 en een productiegeschikte
configuratie. De branch is gepusht; `main` is nog niet gewijzigd.

## Productieback-up

Vóór de uitrol is op de HA-host een back-up gemaakt:

```text
/mnt/data/kd-backups/production-db-<timestamp>.db
/mnt/data/kd-backups/production-config-<timestamp>.json
/mnt/data/kd-backups/production-db-latest.db
/mnt/data/kd-backups/production-config-latest.json
```

De SQLite-back-up is met de SQLite-backup-API gemaakt, niet met een lopende
bestandskopie.

## Uitrolstappen

1. Open de PR van `release/1.145.0` naar `main`.
2. Laat `test` en `docker-smoke` groen worden.
3. Merge de PR.
4. Vernieuw de HA App-store en werk de productie-add-on bij naar 1.145.0.
5. Controleer:
   - `/api/health` = ok;
   - Deye online;
   - RAEDIAN online;
   - batterij hold 0 W;
   - EV 0 A of externe modus;
   - geen onverwachte warnings.
6. Houd feature flags voorlopig uit:

```text
control_plane        = false
shadow_control_plane = false
data_health          = false
api_v1               = false
```

7. Activeer daarna in deze volgorde:
   - `data_health`;
   - `shadow_control_plane`;
   - observatieperiode;
   - `control_plane` pas na expliciete goedkeuring.

## Rollback

Bij problemen:

1. productie-add-on stoppen;
2. vorige add-on-versie terugzetten of image/back-up herstellen;
3. configuratie terugzetten uit
   `/mnt/data/kd-backups/production-config-latest.json`;
4. database terugzetten uit
   `/mnt/data/kd-backups/production-db-latest.db`;
5. add-on starten en `/api/health` controleren.

Gebruik de bestaande `docs/control-plane/ROLLBACK_AND_BACKUP.md` als
uitgebreide procedure.

## Bekende verschillen

- OCPP is verwijderd;
- één EV-laadpunt en één auto;
- nieuwe feature flags staan standaard uit;
- SQLite volledige back-up/restore; PostgreSQL gebruikt eigen back-up.
