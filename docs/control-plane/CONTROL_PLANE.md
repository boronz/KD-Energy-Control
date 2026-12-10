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

## Beta-validatie (2026-12-10)

De beta-container is opnieuw gebouwd en gestart met:

```text
features.control_plane = true
safe_mode = true
optimizer.dry_run = true
Deye control_enabled = false
```

Gecontroleerd:

```text
GET /api/control-plane → 200
feature_enabled       → true
authorities           → leeg
history               → 0
incidents             → 0
Deye-adapter          → online
warnings              → geen
commands              → 0
```

Er zijn dus nog geen echte intentcommando's uitgevoerd. De feature flag,
API-route en statusintegratie zijn wel actief en gevalideerd.

## Eerste echte write-test (2026-12-10)

Tijdens een kort testvenster is de productie-add-on gestopt en heeft de beta
tijdelijk mogen schrijven.

Uitgevoerd op de Deye:

```text
SET_POWER    0 W    → ok, hold 0 W
SET_POWER +300 W    → ok, toegepast 0 W door zero-export/laadlimiter
SET_POWER -200 W    → ok, toegepast -200 W, Remote Mode actief
SET_POWER    0 W    → ok, hold 0 W
```

Na de test is de beta gestopt en is de productie-add-on herstart:

```text
productie: gestart
Deye: online
battery: hold 0 W
EV: 0 A
warnings: geen
```

De handmatige commandoroute loopt nu ook via `_apply_control`, zodat
control-plane-autoriteit en historie bij handmatige opdrachten worden gevolgd.

## Tweede write-test: EV en autoriteit (2026-12-10)

Tijdens een tweede testvenster is de productie-add-on gestopt en heeft de beta
de RAEDIAN tijdelijk mogen aansturen.

Uitgangssituatie:

```text
EV: aangesloten, extern slim, ~15,6 A aan het laden
```

Resultaat:

```text
SET_CURRENT 0 A  → geblokkeerd door safety (prioriteit 90)
                   control-plane: ev_charger authority = safety
SET_CURRENT 0 A  → na afloop autoriteitsvenster: ok, toegepast
                   authority = user
```

Daarna is de beta gestopt en de productie herstart. Productie nam de externe
EV-aansturing weer over; de EV ging terug naar ongeveer 15,6 A.

Belangrijke conclusies:

- de control-plane blokkeerde een handmatig user-commando zolang safety
  eigenaar was;
- na het autoriteitsvenster werd het user-commando alsnog uitgevoerd;
- de RAEDIAN-currentwrite en readback werken;
- de productie is veilig hersteld.

De DLB-terugregeling is nog niet met een geforceerde overbelasting getest.

## Observe-feedback

Na een geslaagde acknowledge kijkt de runtime bij de volgende meting of het
effect zichtbaar is:

```text
SET_CURRENT → EV-stroom binnen tolerantie
SET_POWER   → batterijvermogen binnen tolerantie (op magnitude)
```

Bij bevestiging gaat het commando van `acknowledged` naar `observed`. De
waargenomen waarde en het tijdstip worden in de historie opgeslagen.

## Dead-man

De dead-man voert zijn veilige standen bewust rechtstreeks uit, zodat geen
lagere autoriteit hem kan blokkeren. De uitkomsten worden wel centraal
geregistreerd:

```text
source:     deadman
authority:  100
action:     safe_default
state:      acknowledged / failed
```

Daarmee is de dead-man zichtbaar in dezelfde historie en incidentenlijst.

## UI

In het dashboard staat nu een **Control-plane**-paneel met:

- actieve eigenaren;
- aantal geobserveerde commando's;
- incidenten;
- laatste commando's met bron en status.

## Verlopen en persistent auditlog

Commando's met een `valid_until` die niet binnen die tijd `observed` zijn
geworden, gaan automatisch naar `expired`. Dat gebeurt bij de volgende
`submit()` of statusopvraag.

Incidenten en observaties worden naast de in-memory historie ook naar het
bestaande `audit_log` geschreven:

```text
actor:  control_plane
action: incident / superseded / expired / observed
detail: commando-record
```

Uitlezen:

```text
GET /api/control-plane/audit?limit=50
```

## Derde write-test: DLB met batterij als last (2026-12-10)

De DLB-drempel is voor deze test bewust verlaagd:

```text
grid.fuse_a        = 6 A
safety_margin_a    = 1 A
effectieve limiet  = 5 A
```

De accu werd met een handmatig `SET_POWER` van 2500 W en
`allow_grid_charge=true` als extra last gebruikt.

Resultaat:

```text
max. fasecurrent     7,59 A
DLB actief           ja
batterij verlaagd    naar 1882 W (source safety)
manueel 0 W          geblokkeerd door safety-autoriteit
```

De veiligheidslaag verlaagde de batterijlaadstroom dus automatisch toen de
verlaagde drempel werd overschreden. Daarna is de test afgebroken, de beta
gestopt en de productie herstart.

De DLB-test met een echte EV is hiermee niet nodig gebleken voor de
batterijtak; de EV-tak is eerder al via de authoritytest gevalideerd.

## Shadow mode

Met `features.shadow_control_plane=true` draait de control-plane naast de
bestaande regeling:

- de control-plane bepaalt wat hij zou doen;
- er wordt **geen hardwareactie** uitgevoerd vanuit de shadow-plane;
- de bestaande legacy-route voert het echte commando uit;
- het echte resultaat wordt aan de shadow-beslissing gekoppeld.

In `/api/control-plane` zijn zichtbaar:

```text
shadow: true
shadow:        per record
actual_ok / actual_applied / actual_message
```

Zo kan een uitrol periode langzaam worden vergeleken zonder het bestaande
gedrag te veranderen.

## Live shadow-test (2026-12-10)

Tijdens een testvenster is de productie-add-on gestopt en heeft de beta met
shadow mode gedraaid:

```text
features.control_plane        = false
features.shadow_control_plane = true
battery.enabled               = true
optimizer.dry_run              = true
Deye control_enabled          = true
```

Uitgevoerde commando's:

```text
SET_POWER    0 W    → shadow acknowledged; echt toegepast
SET_POWER -100 W    → shadow acknowledged; echt toegepast
SET_CURRENT  6 A    → shadow blocked door devicecontract;
                       echte legacy-route faalde met dezelfde conclusie
```

De historie toonde per record:

```text
shadow:          true
actual_ok:       true / false
actual_applied:  true / false
actual_message:  echt adapterresultaat
```

Daarna is de beta gestopt, is de configuratie weer veilig gezet en is de
productie-add-on herstart. Productie is healthy.
