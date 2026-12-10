# Measurement-contract (fase 1)

## Doel

Een meetwaarde moet niet alleen een getal zijn, maar ook weten:

- wanneer de bron hem bepaalde;
- wanneer HEMS hem ontving;
- hoe oud hij is;
- of hij betrouwbaar is;
- of het een nieuwe waarde of een herhaalde uitlezing is.

## Velden

`MeterReading` en `AssetState` hebben nu:

```text
ts             referentietijd / bestaand contract
received_ts    moment waarop HEMS de waarde ontving
source_ts      moment waarop de bron de waarde bijwerkte
quality        good / degraded / stale / unknown
sequence       oplopende teller bij een nieuwe bronwaarde
```

`ts` blijft bestaan voor backward compatibility. Nieuwe code gebruikt waar
mogelijk `received_ts` en `source_ts`.

## Deye CT

De Deye-adapter houdt bij wanneer de gridvermogensregisters veranderen:

```text
grid_power
grid_l1_power
grid_l2_power
grid_l3_power
```

Als die tuple wijzigt:

- `source_ts` wordt bijgewerkt;
- `sequence` wordt verhoogd.

Bij iedere poll wordt `received_ts` bijgewerkt, ook als de waarde gelijk blijft.

Daarmee kunnen we onderscheiden:

```text
nieuwe uitlezing, dezelfde CT-waarde
```

## Data-health

`features.data_health` is standaard `false`.

Als de flag aan staat:

- gebruikt de veiligheidslaag `received_ts` en `quality`;
- een stale/unknown meting slaat de DLB-bevestigingstijd over;
- de status/API toont meetleeftijd en kwaliteit.

Zonder de flag blijft het bestaande gedrag actief.

## Status/API

`/api/status` bevat nu:

```json
"data_health": {
  "meter": {
    "available": true,
    "quality": "good",
    "received_age_s": 0.4,
    "source_age_s": 3.8,
    "sequence": 42,
    "source": "deye_ct"
  }
}
```

De UI toont de meetleeftijd naast “Laatste meting”.

## Wat nog volgt

- dezelfde metadata voor alle adapters;
- een formele `Measurement`-wrapper voor niet-meterbronnen;
- device registry en capability-descriptors;
- brede actuatiegate;
- UI-paneel voor meetgezondheid en incidenten.
