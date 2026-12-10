# Planvalidatie tegen device-contracten

## Doel

Een optimizerplan mag geen waarden bevatten die een apparaat niet kan of mag
uitvoeren. Daarom wordt ieder plan vóór opslag en uitvoering gevalideerd.

## Controles

Per kwartier:

- batterij laadt en ontlaadt niet tegelijk;
- laad- en ontlaadvermogen blijven binnen de som van de device-limieten;
- batterij-SoC blijft binnen minimum/maximum;
- EV-stroom is 0 of tussen minimum en maximum;
- warmtepompvermogen blijft binnen het contract;
- netimport/export blijft binnen geconfigureerde maxima;
- geen negatieve waarden.

Daarnaast wordt gecontroleerd of een batterijasset daadwerkelijk een
`SET_POWER`-contract heeft.

## Integratie

`validate_plan()` wordt in de runtime aangeroepen direct na de optimizer.
Meldingen worden toegevoegd aan `plan.warnings` en zijn daarmee zichtbaar via
`/api/plan` en de UI.

## Complexe woning

De test `tests/test_plan_validation.py` simuleert:

```text
2 batterijen
2 EV-laders
2 PV-omvormers
1 warmtepomp
```

Een geldig plan levert geen meldingen op; een plan met te veel batterijvermogen,
een te lage EV-stroom, een te lage SoC of te veel warmtepompvermogen wordt
afgekeurd.
