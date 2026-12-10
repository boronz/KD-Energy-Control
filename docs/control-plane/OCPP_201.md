# OCPP 2.0.1 — beslissing nodig

## Huidige situatie

De OCPP-plugin ondersteunt OCPP 1.6J via de bestaande adapter. Er is nog geen
2.0.1-ondersteuning.

## Waarom dit niet automatisch kan

OCPP 2.0.1 verschilt op belangrijke punten:

- andere berichtstructuur en device model;
- andere laadprofielen en transacties;
- TLS/certificaten en securityprofielen;
- andere manier van smart charging;
- een CSMS of testcharger is nodig om te valideren.

Een implementatie zonder echte 2.0.1-testomgeving zou niet aantoonbaar veilig
zijn.

## Opties

### A. OCPP 1.6J houden, 2.0.1 later

- laagste risico;
- bestaande gebruikers blijven werken;
- 2.0.1 komt pas bij een echte testcharger/CSMS.

### B. Nieuwe OCPP 2.0.1-adapter naast 1.6J

- aparte plugin of aparte adapter;
- bestaande 1.6J blijft ongewijzigd;
- vereist testcharger en CSMS;
- grotere implementatie.

### C. Externe CSMS-koppeling

- HEMS blijft via een bestaande CSMS/laadpaal-API werken;
- minder protocolcode;
- afhankelijk van de leverancier.

## Advies

Optie **A** voor nu, met **B** als vervolg wanneer een testcharger beschikbaar
is. OCPP 2.0.1 is geen blokkade voor de control-plane of multi-asset planning.

## Benodigde input

- Is er een testcharger of CSMS beschikbaar?
- Moet 2.0.1 in deze fase, of later?
- Welke leverancier/versie moet als eerste worden ondersteund?
