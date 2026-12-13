# Documentatie KD Energy Control

Deze map bevat de actuele documentatie van KD Energy Control. De documentatie is
gescheiden in gebruikersinformatie, bedrijfsvoering, technische referentie en
ontwerpbeslissingen. Historische plannen en beta-verslagen staan niet meer in de
actieve set; zij blijven beschikbaar in de git-historie en in
[`CHANGELOG.md`](../CHANGELOG.md).

## Waar begin je?

| Doel | Document |
|---|---|
| Installeren en de eerste configuratie doen | [README](../README.md), [INSTALL_HA_APP.md](INSTALL_HA_APP.md) |
| Weten wat werkt en wat nog niet | [STATUS.md](STATUS.md) |
| De werking begrijpen | [ARCHITECTURE.md](ARCHITECTURE.md), [PLANNER.md](PLANNER.md) |
| Configuratie aanpassen | [CONFIGURATION.md](CONFIGURATION.md) |
| De API gebruiken | [API.md](API.md), [DEV_API.md](DEV_API.md) |
| Een apparaat koppelen | [PLUGINS.md](PLUGINS.md) en de merkpagina's |
| De commando- en veiligheidslaag begrijpen | [CONTROL_PLANE.md](CONTROL_PLANE.md) |
| Taken maken | [TASKS.md](TASKS.md) |
| Beheren, back-uppen en herstellen | [OPERATIONS.md](OPERATIONS.md) |
| Ontwerpkeuzes nalezen | [adr/](adr/) |

## Statuslabels

In de documentatie worden de volgende labels gebruikt:

| Label | Betekenis |
|---|---|
| **Werkend** | Geïmplementeerd, getest en in de praktijk bruikbaar. |
| **Experimenteel** | Bewust aanwezig, maar nog niet aanbevolen voor onbeheerde productie. |
| **Niet op hardware gevalideerd** | De code en tests zijn aanwezig, maar de koppeling is nog niet op echte hardware bevestigd. |
| **Alleen lezen** | De koppeling meet wel, maar kan het apparaat niet besturen. |
| **Nog niet af** | De functie is gedeeltelijk aanwezig; het ontbrekende deel staat expliciet in [STATUS.md](STATUS.md). |
| **Alleen via config.json/API** | De instelling bestaat en werkt, maar is niet in de webinterface opgenomen. |

## Bron van waarheid

Bij tegenstrijdigheid geldt deze volgorde:

1. veiligheid en [`AGENTS.md`](../AGENTS.md);
2. [`README.md`](../README.md) voor gebruikers;
3. [`CHANGELOG.md`](../CHANGELOG.md) voor releases;
4. deze map voor detaildocumentatie;
5. de code en tests voor exact gedrag.

Een document dat een functie belooft die de code niet heeft, is een fout in de
documentatie. Een functie die bewust beperkt is, hoort in
[STATUS.md](STATUS.md) te staan en niet verstopt te zijn in een losse opmerking.

## Onderhoud

- Nieuwe of gewijzigde functies werken README, de relevante pagina en
  `CHANGELOG.md` bij.
- Een nieuwe plugin krijgt een eigen pagina of een duidelijke sectie in
  [PLUGINS.md](PLUGINS.md) met status, capabilities en beperkingen.
- Verwijderde functies worden uit de actieve documentatie gehaald. De
  git-historie en de changelog blijven de historie dragen.
- Links in deze map zijn relatief en verwijzen binnen de repository.
