# Marstek Venus-accu's

De Marstek-plugin ondersteunt de Venus-familie via twee lokale routes:

| Route | Transport | Gebruik |
|---|---|---|
| Open API | JSON over UDP, poort 30000 | Aanbevolen; werkt op WiFi en LAN, apparaatzijdige lease |
| Modbus TCP | Poort 502 op de RJ45-poort | Bekabeld; één verbinding, circa 150 ms tussen requests |
| Modbus RTU | RS-485, 115200 8N1 | Gen2-units zonder RJ45 of een bekabelde bus |

> **Status:** **niet op echte hardware gevalideerd.** De plugin, protocollen,
> lease, release en batterijgroep zijn met gesimuleerde Open API/Modbus getest.
> Validatie op een Venus E 3.0 en andere modellen staat nog open.

## Wat de plugin doet

- leest SOC, vermogen, capaciteit, temperatuur en energietellers;
- kan de accu via `Passive`/forced mode aansturen;
- gebruikt standaard de HEMS-P1 als netregeling;
- ondersteunt één fysieke unit per adapter;
- de kern bundelt meerdere units tot één batterijgroep.

De interne Marstek-CT is optioneel en alleen bedoeld als terugval, omdat de
CT-loop in de praktijk niet altijd betrouwbaar is.

## Meerdere units en fasen

Eén adapter beheert één fysieke unit. Voeg elke unit apart toe en geef per unit
de fase op (L1/L2/L3). De kern bundelt alle batterij-assets tot één
batterijgroep: capaciteit en vermogen worden gesommeerd, de SOC wordt gewogen.
De setpointverdeler respecteert SOC-ruimte, vermogensgrenzen en het faseplafond.
De veiligheidslus grijpt per unit en per fase in.

## Besturing

- `SET_POWER` > 0 = laden, < 0 = ontladen, 0 = release.
- Open API: `ES.SetMode` → `Passive` met `passive_cfg.power` en `cd_time`.
- Modbus: 42000 = `0x55AA`, 42010 = 1/2/0, 42020/42021 = vermogen.
- De plugin schrijft geen persistente instellingen (WiFi, DOD, LED,
  vermogensversie).
- Bij wegvallen van de HEMS: `idle` (0 W), `auto_ct` (Auto/CT) of
  `last_setpoint` (alleen Modbus).

`control_enabled` staat standaard **aan**. Zet hem expliciet uit als je de accu
alleen wilt uitlezen.

## Netregeling

| `grid_control` | Betekenis |
|---|---|
| `hems` | De HEMS-P1-lus stuurt de accu. Aanbevolen. |
| `marstek_ct` | De Marstek-CT regelt lokaal; HEMS stuurt geen setpoints. |
| `hybrid` | HEMS voor arbitrage, Auto/CT voor zelfconsumptie. **Experimenteel.** |

Bij `marstek_ct` weigert de adapter elk setpoint. Dat is bewust: de accu is dan
eigendom van de Marstek-CT en niet van de HEMS.

## Configuratie

De wizard vraagt om host/poort of seriële poort, fase, batterijspecificaties en
de netregeling (`hems`, `marstek_ct` of `hybrid`). De volledige velden staan in
[CONFIGURATION.md](CONFIGURATION.md#batterij).

## Diagnostiek en validatie

- `marstek/README.md` beschrijft de modeldetectie en de Open API-berichten.
- [MARSTEK-PROBE.md](MARSTEK-PROBE.md) bevat de probe- en
  acceptatieprocedure.
- `tests/test_marstek.py` dekt modeldetectie, Open API-parsing, UDP-protocol,
  discovery, controller/lease/release, adapter read/apply, read-only,
  batterijgroep, faseverdeling, fase-DLB en `marstek_ct`.

## Beperkingen

- Niet op echte hardware gevalideerd.
- Niet elk Marstek-model is bekend; controleer firmware en registers.
- `grid_control=marstek_ct` betekent dat de HEMS de accu niet meer aanstuurt.
- `hybrid` is experimenteel.
- Readback is niet voor alle paden afgedwongen; de adapter werkt deels met zijn
  eigen cache.
