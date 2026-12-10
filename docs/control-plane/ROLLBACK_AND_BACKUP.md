# Rollback en back-up

## Productie

De productie-add-on blijft op `main` en wordt niet door de beta aangepast.

### Back-up vóór iedere productiewijziging

1. Stop de add-on niet onnodig; back-up eerst de data.
2. Kopieer de add-on-datamap:
   - configuratie;
   - `hems.db`;
   - exports en logs.
3. Bewaar de back-up buiten de git-repository.
4. Noteer de actieve add-onversie en commit.

### Terugrollen

1. Zet de add-on terug naar de vorige versie.
2. Herstel de datamap uit de back-up.
3. Start de add-on.
4. Controleer:
   - health;
   - batterijcontroller;
   - EV-controller;
   - geen onverwachte waarschuwingen;
   - actueel plan.

## Beta

### Database

De beta gebruikt een eigen datamap. Een productie-back-up mag alleen als
testkopie worden gebruikt, nooit als gedeelde database.

### Feature flags

Bij problemen eerst de nieuwe flag uitzetten:

```text
features.control_plane = false
```

Daarna de beta-container herstarten. Zo blijft de bestaande route actief.

### Git

- beta-branch blijft behouden;
- nooit `git reset --hard` op een gedeelde branch;
- productie-fixes via `main` en daarna cherry-pick naar beta;
- bij een mislukte fase: laatste groene beta-commit uitrollen.

## Herstelvalidatie

Na een rollback controleren:

- `/api/health`;
- laatste meetwaarden;
- batterij Hold/setpoint;
- EV-laadsessie;
- DLB-status;
- geen dead-man;
- geen afwijkende waarschuwingen.

## Bewaarbeleid

- back-ups nooit committen;
- `.hems-backups/` en `.hems-beta/` blijven genegeerd;
- geen tokens of wachtwoorden in back-upnotities;
- back-updatum en versie vastleggen.

## Volledige back-up via de UI

De Systeem-pagina biedt:

- **Volledige back-up**: zip met `config.json`, `hems.db` en `manifest.json`;
- **Back-up terugzetten**: uploadt een zip, valideert de inhoud en zet deze klaar
  voor de volgende start.

Een restore wordt nooit live toegepast. Na de upload moet de add-on opnieuw
worden gestart. Bij de start worden de configuratie en SQLite-database vervangen
voordat de runtime ze opent. De oude database blijft als
`hems.db.pre-restore` bewaard.

Alleen SQLite wordt ondersteund. Bewaar volledige back-ups veilig: ze bevatten
de volledige configuratie, inclusief secrets.
