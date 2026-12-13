# Architecture Decision Records

Deze map bevat de architectuur- en beleidsbeslissingen van KD Energy Control.
Een geaccepteerde ADR blijft staan, ook als hij later wordt vervangen. Nieuwe
beslissingen krijgen een oplopend nummer.

| ADR | Onderwerp | Status |
|---|---|---|
| [ADR-001](ADR-001-control-authority.md) | Centrale control authority en prioriteiten | Accepted; geïmplementeerd |
| [ADR-002](ADR-002-measurement-quality.md) | Meetkwaliteit, bron-tijd en stale data | Accepted; geïmplementeerd |
| [ADR-003](ADR-003-command-lifecycle.md) | Commandolevenscyclus en feedback | Accepted; geïmplementeerd, feedback deels hardcoded |
| [ADR-004](ADR-004-tasks.md) | Taken: door de gebruiker programmeerbare regels | Accepted (beta) |
| [ADR-005](ADR-005-drie-plannermodi.md) | Drie planner-modi in plaats van acht presets | Accepted |
| [ADR-006](ADR-006-docker-first.md) | Docker-first en Home Assistant App-ready | Accepted |
| [ADR-007](ADR-007-adaptive-planner.md) | Adaptieve planner per woning | Accepted als ontwerprichting; deels geïmplementeerd |

## Nummering

ADR-001 tot en met ADR-005 horen bij de control-plane en de taken. ADR-006 en
ADR-007 zijn de oudere product- en plannerbeslissingen; zij zijn bij de
documentatie-opschoning naar deze map verplaatst en hebben een uniek nummer
gekregen. Verwijzingen in oudere changelogregels kunnen nog naar de oude
bestandsnamen wijzen; de actuele documentatie gebruikt deze index.

## Status

- **Accepted:** de beslissing geldt.
- **Accepted, deels geïmplementeerd:** de richting geldt, maar niet alle
  onderdelen zijn gebouwd. Zie [STATUS.md](../STATUS.md).
- **Superseded:** de beslissing is vervangen; de tekst blijft als historie
  staan.
