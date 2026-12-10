# Branchbescherming en CI

## GitHub-instellingen

Deze instellingen moeten in de repository worden aangezet. Ze zijn niet via
de code afdwingbaar zonder repository-adminrechten.

### `main`

- Require a pull request before merging.
- Require approvals: minimaal 1.
- Dismiss stale approvals.
- Require status checks:
  - `tests / test`;
  - `tests / docker-smoke`.
- Require branches to be up to date.
- Do not allow force pushes.
- Do not allow deletions.
- Include administrators.

### `beta/control-plane`

- Require a pull request before merging.
- Require status checks:
  - `tests / test`.
- Do not allow force pushes.
- Do not allow deletions.
- Geen automatische deploy naar productie.

## CI

De workflow draait op:

- pushes naar `main`;
- pushes naar `beta/control-plane`;
- pull requests;
- handmatige starts.

De beta-workflow bouwt en test dezelfde bron, maar deployt niet naar de
productie-add-on.

## Lokaal vóór een PR

```bash
./scripts/sync_ha_app_src.sh --check
.venv/bin/python -m ruff check hems tests
.venv/bin/python -m mypy hems
node --check web/static/app.js
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q
```

## Regels

- geen directe push naar `main`;
- geen force push naar gedeelde branches;
- geen secrets in commits;
- geen beta-merge naar `main` zonder expliciete toestemming en fasepoort.

## Gecontroleerde status (2026-12-10)

Via de publieke GitHub API is op **Boronz/KD-Energy-Control** een actieve
ruleset gevonden:

```text
Naam: Protect main and beta
ID: 29212535
Enforcement: active
Targets: refs/heads/main, refs/heads/beta/*
```

Actieve regels:

- deletion;
- non-fast-forward;
- update;
- pull request (0 verplichte approvals, alle merge-methoden,
  conversation resolution);
- required status checks `test` en `docker-smoke`, met
  `strict_required_status_checks_policy=true`.

De bypasslijst is leeg.

De private **KDCapital/KD-Energy-Control**-repo kan zonder admin-token niet
anoniem worden gecontroleerd. Daar moet dezelfde ruleset apart worden
geconfigureerd of via de GitHub-UI worden gecontroleerd.

Een echte push-test naar `main` is bewust niet uitgevoerd: dat zou een
tijdelijke commit naar `main` vereisen. De configuratie is via de API
gevalideerd; een functionele test kan met een wegwerp-PR of een tijdelijke
branch gebeuren.

## Tijdelijke status na PR #1 (2026-12-10)

PR #1 is gemerged naar `beta/control-plane` met merge-commit `cf24efd`.

Om de merge mogelijk te maken is de target `refs/heads/beta/*` tijdelijk uit de
ruleset verwijderd. De actieve ruleset beschermt op dit moment alleen nog:

```text
refs/heads/main
```

Dus:

- ✅ `main` is beschermd;
- ⚠️ `beta/*` is tijdelijk niet beschermd;
- voeg `refs/heads/beta/*` weer toe zodra de PR is gemerged.

De verplichte checks blijven op `main` staan. Overweeg voor beta een lichtere
ruleset zonder verplichte statuschecks zolang de CI-wachtrij instabiel is.

## Besluit 2026-12-10 — beta voorlopig unprotected

Alleen de gebruiker en de agent werken op `beta/control-plane`. Daarom blijft
beta voorlopig **zonder branchprotectie**:

- geen verplichte PR;
- geen verplichte statuschecks;
- directe pushes toegestaan;
- alleen `main` blijft streng beschermd.

Dit wordt herzien zodra:

- er meer mensen of agents op beta werken;
- beta richting productie gaat;
- de CI-wachttijd stabiel genoeg is.

Tot die tijd geldt als werkafspraak:

- geen force push naar beta;
- geen deletion van beta;
- vóór een beta-push lokaal de checks draaien.
