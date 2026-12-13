# ADR-003 — Commandolevenscyclus en feedback

- **Status:** Accepted; geïmplementeerd. Het observe-venster en de toleranties zijn nog hardcoded.
- **Datum:** 2026-12-10
- **Fase:** 2
- **Versie:** 1.153.0

## Context

Een commando wordt nu verstuurd en als “uitgevoerd” gelogd zonder uniforme
bevestiging dat het apparaat de opdracht heeft aangenomen en dat de meting
daadwerkelijk is gevolgd. Bij trage of onbetrouwbare terugkoppeling kunnen
lagen blijven stapelen of tegengesteld sturen.

## Beslissing

Elk apparaatcommando doorloopt één uniforme state machine:

```text
proposed
  → validated
  → dispatched
  → acknowledged
  → observed
  → expired / failed / superseded
```

Eigenschappen:

- elk commando heeft een `command_id`;
- `valid_until` is verplicht voor sturing;
- de control-plane bewaart de laatste bedoeling per asset;
- een nieuwer commando met gelijke of hogere prioriteit vervangt het oude;
- na verzending volgt een feedbackvenster;
- pas bij `observed` is het effect bevestigd;
- bij timeout of stale feedback volgt een expliciete fout- of veilige toestand;
- dezelfde intentie mag idempotent opnieuw worden aangeboden;
- DLB en dead-man mogen een lager commando onderbreken;
- de UI toont de laatste toestand en de reden.

## Gevolgen

### Positief

- geen eindeloos herhaalde setpoints;
- duidelijk of een apparaat de opdracht volgt;
- meetbare commandolatentie;
- betere audit en incidentanalyse.

### Negatief

- meer state en opslag;
- plugins moeten ack/readback ondersteunen;
- voor eenvoudige aan/uit-apparaten is de levenscyclus zwaarder dan nodig;
  daarvoor geldt een verkorte route met dezelfde staten.

## Implementatie

1. `Command`/`CommandState`-model toevoegen.
2. per-asset lock en state machine implementeren.
3. feedbackvenster en timeout configureren (nog niet geïmplementeerd; het
   observe-venster en de toleranties zijn nu hardcoded).
4. bestaande commandologging migreren.
5. UI-incidenten en status koppelen.
