# Centrale control-plane (fase 2)

## Doel

Alle apparaatsturing loopt via één laag met:

- één owner per asset;
- vaste prioriteit;
- een commandolevenscyclus;
- incidentenhistorie.

## Prioriteit

```text
deadman  100
safety    90
user      80
planner   50
adapter   10
```

Een lagere prioriteit wordt geblokkeerd zolang de hogere prioriteit actief is.

## Levenscyclus

```text
proposed → validated → dispatched → acknowledged
                                      ↘ failed
                         ↘ superseded / blocked / expired
```

De huidige implementatie vult de eerste staten. `observed` wordt toegevoegd
zodra de meetfeedback per commando wordt gekoppeld.

## Feature flag

```json
{
  "features": {
    "control_plane": false
  }
}
```

Standaard uit. Bij `true` gaan planner en veiligheidslus via de control-plane.
Zonder de flag blijft de bestaande directe route actief.

## API

```text
GET /api/control-plane
GET /api/status  → veld control_plane
```

De status bevat:

- actieve autoriteit per asset;
- laatste commando's;
- incidenten (blocked/failed/superseded).

## Integratie

- `_apply_control()` is de centrale ingang;
- `_apply_control_direct()` blijft de bestaande batterijgroep- en adapterroute;
- de veiligheidslus gebruikt nu dezelfde ingang;
- lagere prioriteiten worden tijdens het autoriteitsvenster geblokkeerd.

## Wat nog volgt

- observe-feedback per commando;
- dead-man via dezelfde ingang;
- incidenten in de UI;
- feature flag in de beta testen;
- daarna de bestaande plannerroutes volledig als intents modelleren.
