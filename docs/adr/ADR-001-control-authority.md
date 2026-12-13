# ADR-001 — Centrale control authority en prioriteiten

- **Status:** Accepted; geïmplementeerd. De feature flag is in 1.146.0-beta.6 verwijderd.
- **Datum:** 2026-12-10
- **Fase:** 2
- **Versie:** 1.153.0

## Context

Meerdere lagen kunnen nu hetzelfde apparaat aansturen: de planner, DLB,
dead-man, EV-Hold, Extern slim, batterij-eerst-cap en handmatige override.
Iedere laag kan direct een adaptercommando sturen. Daardoor zijn conflicten
mogelijk, zoals Hold versus lokale CT of DLB versus een externe EV-planner.
Een laatste schrijfactie wint, zonder dat duidelijk is welke laag eigenaar was.

## Beslissing

Er komt één control-plane die alle apparaatsturing coördineert.

- Planner en veiligheidslaag produceren **intents**, geen plugincommando's.
- De control-plane valideert, prioriteert en voert uit.
- Per asset is er precies één actieve owner.
- De prioriteit is:

```text
noodstop
> veiligheid / dead-man
> data-quality-blokkade
> handmatige override
> planner
> externe planner
```

- Veiligheid en dead-man mogen een lagere prioriteit altijd onderbreken.
- Een lagere prioriteit mag een hogere prioriteit nooit stilzwijgend
  overschrijven.
- Directe adapterwrites buiten de control-plane zijn verboden; een
  architectuurtest bewaakt dit.

## Gevolgen

### Positief

- conflicten worden voorspelbaar;
- één bron van waarheid voor de actuele opdracht;
- betere auditbaarheid en uitleg in de UI;
- veiligheid blijft gegarandeerd hoogste prioriteit.

### Negatief

- de planner en DLB moeten refactoren;
- extra laag en latentie;
- bestaande directe paden moeten tijdelijk naast de nieuwe laag blijven
  werken achter `features.control_plane`.

> **Update 2026-12-11:** de control-plane staat sinds 1.146.0-beta.6 altijd
> aan. `features.control_plane` en `features.shadow_control_plane` zijn
> verwijderd; oude configuraties worden bij het laden gemigreerd.

## Implementatie

1. Intentmodel en authority resolver toevoegen.
2. Bestaande `_apply_slot`, safetycommands en dead-man migreren.
3. Feature flag `features.control_plane` default `false` (later verwijderd; de
   laag staat nu altijd aan).
4. Conflicttests toevoegen voor de scenarios uit de roadmap.
5. Directe writes verwijderen zodra de nieuwe route is gevalideerd.

## Niet gekozen

- **Laatste-schrijver-wint:** onvoorspelbaar en onveilig.
- **Alles in de adapter oplossen:** leidt tot plugin-specifieke beleidslogica.
- **Alleen documenteren:** lost de conflictbron niet op.
