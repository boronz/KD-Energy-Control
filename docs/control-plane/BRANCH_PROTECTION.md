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
