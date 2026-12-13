# Control-plane

De control-plane is de laag tussen planner/veiligheid en de adapters. Hij kent
prioriteiten, één owner per asset, een commandolevenscyclus en een auditlog. Dit
document beschrijft de actuele werking. De historische roadmap en de losse
faseverslagen zijn verwijderd; de ontwerpbeslissingen staan in
[ADR-001](adr/ADR-001-control-authority.md),
[ADR-002](adr/ADR-002-measurement-quality.md) en
[ADR-003](adr/ADR-003-command-lifecycle.md).

## Prioriteit

| Bron | Prioriteit |
|---|---|
| Dead-man | 100 |
| Veiligheid / DLB | 90 |
| Gebruiker | 80 |
| Taak | 60 |
| Planner | 50 |
| Adapter | 10 |

Een lagere prioriteit wordt geblokkeerd zolang een hogere prioriteit een
geldig autoriteitsvenster heeft. Een nieuwe opdracht van dezelfde of een hogere
prioriteit vervangt de oude. De dead-man voert zijn veilige standen bewust
rechtstreeks uit en registreert het resultaat daarna als hoogste autoriteit.

Het standaardvenster is 30 seconden. Veiligheid gebruikt 15 seconden, de
dead-man 60 seconden en de gebruiker 30 seconden. Een commando kan met
`valid_until` een eigen venster meegeven.

## Levenscyclus

```text
proposed → validated → dispatched → acknowledged → observed
                                      ↘ failed
                         ↘ superseded / blocked / expired
```

| Status | Betekenis |
|---|---|
| `proposed` | Ontvangen, nog niet gevalideerd. |
| `validated` | Contract en prioriteit zijn gecontroleerd. |
| `dispatched` | Naar de adapter verstuurd. |
| `acknowledged` | De adapter meldde succes. |
| `observed` | De eerstvolgende meting bevestigt het effect. |
| `failed` | De adapter weigerde of de call faalde. |
| `superseded` | Vervangen door een nieuwere opdracht. |
| `blocked` | Geblokkeerd door een hogere autoriteit. |
| `expired` | Het autoriteitsvenster is verlopen. |

Observe-feedback vergelijkt `set_current` binnen 10% (minimaal 0,5 A) en
`set_power` binnen 25% (minimaal 100 W) met de eerstvolgende meting. Het venster
is 120 seconden. Deze toleranties zijn op dit moment hardcoded.

## Meetkwaliteit

`MeterReading` en `AssetState` hebben naast `ts` ook:

```text
received_ts    moment waarop HEMS de waarde ontving
source_ts      moment waarop de bron de waarde bijwerkte
quality        good / degraded / stale / unknown
sequence       oplopende teller bij een nieuwe bronwaarde
```

De veiligheidslaag gebruikt `received_ts` en `quality`. Een stale of onbekende
meting slaat de DLB-bevestigingstijd over en blokkeert nieuwe ingrepen. De
Deye-CT verhoogt `sequence` alleen als het gridvermogen echt verandert;
`received_ts` wordt bij elke poll bijgewerkt. Zo kan de lus onderscheiden of een
waarde echt nieuw is of alleen opnieuw is uitgelezen.

`GET /api/status` bevat een `data_health`-blok met kwaliteit, leeftijd en
sequence per meter. De Systeem-pagina toont de meetleeftijd naast de laatste
meting.

## Device registry en contracten

`hems/core/device_registry.py` leidt per asset een rol en contract af:

```text
grid_meter
battery
ev_charger
pv_inverter
heat_pump
smart_load
other
```

Per rol is één apparaat primair. Dat volgt uit `battery.asset_id`,
`ev.asset_id` en `heat_pump.asset_id`. De registry gebruikt pluginmanifests als
die beschikbaar zijn en valt anders terug op de capabilities van het asset.

Een contract bevat de actie, de ondersteunde modes en de readback-vlag. De
control-plane valideert een intent daartegen:

- de actie moet in `commands` staan;
- de mode moet in `modes` voorkomen;
- een apparaat zonder contract is read-only voor de control-plane.

De conformance-test controleert dat gedeclareerde acties een capability hebben,
dat `SET_POWER` expliciete modes heeft en dat plugin-id's uniek zijn. Dit is een
manifestcheck, geen volledige hardwareharness.

**Let op:** `readback=True` is metadata. Niet elke plugin leest na een write
daadwerkelijk terug. Zie [STATUS.md](STATUS.md#readback).

## Planvalidatie

`validate_plan()` controleert een plan vóór opslag en uitvoering op:

- batterij laadt en ontlaadt niet tegelijk;
- laad- en ontlaadvermogen blijven binnen de som van de device-limieten;
- batterij-SoC blijft binnen minimum/maximum;
- EV-stroom is 0 of tussen minimum en maximum;
- warmtepompvermogen blijft binnen het contract;
- netimport/export blijft binnen geconfigureerde maxima;
- geen negatieve waarden;
- een batterijasset heeft een `SET_POWER`-contract.

De runtime geeft geen pluginmanifests mee aan `validate_plan()`. De registry
wordt uit de configuratie afgeleid en de validatie is **adviserend**: meldingen
komen in `plan.warnings` en de uitvoering gaat door. Zie
[STATUS.md](STATUS.md#planvalidatie).

## Audit en API

| Endpoint | Inhoud |
|---|---|
| `GET /api/control-plane` | Actieve autoriteit, recente commando's en incidenten. |
| `GET /api/control-plane/audit` | Persistent auditlog. |
| `GET /api/v1/control-plane` | Zelfde, met expliciet response-model. |
| `GET /api/v1/control-plane/audit` | Audit via de versioned API. |

Incidenten zijn mislukte, geblokkeerde, verlopen of vervangen commando's. De
Systeem-pagina toont dezelfde gegevens als de API. Het auditlog wordt in de
database bewaard; de commando-historie in het geheugen is beperkt tot 100
records.

## Wat nog niet via de control-plane loopt

De control-plane is de hoofdroute, maar niet elk schrijfpad loopt er al
doorheen:

- de EV-stroom wordt via `write_ev_current()` rechtstreeks naar de adapter
  geschreven;
- de zekeringbewaking en de dead-man hebben eigen directe paden;
- de planner schrijft het eerste kwartier via de bestaande dispatchlaag.

Er is nog geen architectuurtest die directe writes blokkeert. Dit is bewust
gedocumenteerd als open werk in [STATUS.md](STATUS.md).

## Shadow mode

De control-plane heeft nog een `shadow`-vlag, `record_actual()` en
`actual_*`-velden. De runtime gebruikt deze niet meer actief; ze zijn een
overblijfsel van de vroegere shadow-vergelijking. Nieuwe code hoort geen
gebruik te maken van deze velden. Opruimen is apart werk.

## Configuratie

De control-plane heeft geen eigen configuratiesectie. De prioriteiten en
vensters zijn in de code vastgelegd; de observe-toleranties zijn hardcoded.
Taken gebruiken `ControlSource.TASK` met autoriteit 60. Zie
[TASKS.md](TASKS.md) en [CONFIGURATION.md](CONFIGURATION.md).
