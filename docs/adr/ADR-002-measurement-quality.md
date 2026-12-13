# ADR-002 — Meetkwaliteit, bron-tijd en stale data

- **Status:** Accepted; geïmplementeerd. De data-health-gate staat altijd aan.
- **Datum:** 2026-12-10
- **Fase:** 1
- **Versie:** 1.153.0

## Context

Een meting heeft nu vaak alleen een uitleestijd. De Deye-CT ververst zijn
vermogensregisters bijvoorbeeld veel trager dan HEMS pollt. Daardoor kan een
waarde “vers” lijken terwijl de onderliggende bron al meerdere seconden oud is.
De veiligheidslaag kan dan op oude data reageren.

## Beslissing

Elke meetwaarde krijgt een expliciete kwaliteit en herkomst:

```text
value
unit
source_ts        tijdstip waarop de bron de waarde bepaalde
received_ts      tijdstip waarop HEMS de waarde ontving
age_s            afgeleid van nu - source_ts
quality          good / degraded / stale / unknown
sequence         optionele monotonie/verversingsindicator
source           plugin/adapter
phase            optioneel
```

Regels:

- `received_ts` is niet hetzelfde als `source_ts`.
- Als een bron geen betrouwbare source-tijd levert, gebruikt de plugin een
  conservatieve fallback en markeert de meting als `degraded`.
- De veiligheidslaag mag niet op `stale` of `unknown` data sturen.
- Bij stale data geldt een expliciete veilige stand: geen nieuwe actuatie,
  vasthouden van de laatst veilige toestand of veilig stoppen, afhankelijk
  van het apparaat.
- Een verse uitlezing van een onveranderde waarde is geen nieuwe meting.

## Gevolgen

### Positief

- DLB en planner reageren niet meer op schijnbaar verse oude waarden;
- uitlegbaarheid in de UI;
- betere plugincontracten;
- minder kans op pendelen.

### Negatief

- adapters moeten source-tijd leveren;
- meer data in snapshots en API;
- bestaande plugins zonder bron-tijd moeten tijdelijk `degraded` zijn.

## Implementatie

1. `Measurement`-model toevoegen.
2. Adaptercontract uitbreiden met source-tijd en kwaliteit.
3. Deye CT-tijd corrigeren.
4. Data-health-gate voor actuatie.
5. UI/API-tonen meetleeftijd en kwaliteit.
