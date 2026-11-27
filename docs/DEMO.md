# DEMO – scénář prezentace (~6 min)  ·  vlastník: Vojta

Všechny běhy mít **předem nacachované** (`runs/`), LLM naživo jen s fallbackem na vzorový JSON.

| Čas | Část | Co ukázat | Obrazovka |
|---|---|---|---|
| 0:00–0:35 | Problém | Náhodná data ve správně propojených tabulkách neobsahují žádný příběh. | slajd |
| 0:35–1:15 | Vstup | Napíšu příběh (dodavatel), AI ho převede na parametry, status „supported“, ukážu časovou osu. | Scénář |
| 1:15–2:00 | Data | ER diagram, 13 tabulek + číselníky, „13/13 kontrol OK“, náhled účtenek. | Data |
| 2:00–3:30 | Vyšetřování | Tržby klesají → rozklad: návštěvnost drží, padá konverze → jen kategorie X → dostupnost zásob → dodávky SUP03 se zpožďují. Kampaň proběhla, ale nevysvětluje to. **Bod zlomu našla detekce, ne my.** Pak „Odhalit pravdu“: sedí s ground truth. | Vyšetřování |
| 3:30–4:20 | Změna + kontrafaktuál | Zpoždění 6 → 2 dny, re-run, srovnání. Kontrafaktuál: „ve světě bez zpoždění by tržby byly o Y % vyšší“. Slajd o substituci (naivní odhad vs. pravda). | Lab |
| 4:20–5:00 | Jiný příběh | Cenová válka v REG2: stejný pokles tržeb, **opačná stopa** v rozkladu (padá návštěvnost, ne konverze). | Vyšetřování |
| 5:00–5:40 | AI agent (SHOULD) | Agent přes MCP dostal 4 datasety naslepo včetně „nic se nestalo“ → výsledky a skóre. Záložně nahraný běh. | Agent |
| 5:40–6:00 | Závěr | Výuka (výukový balíček), testování agentů. Pitch věta. | slajd |

Porota si může vybrat jeden ze skrytých scénářů (B1–B4) – rozklad nebo agent ho najde. Tím dokazujeme, že nejde o předpřipravený dataset.

## Checklist před demem
- [ ] nacachované runy: supplier_delay, supplier_delay (delay 2), price_war, no_event, combo, blind B1–B4
- [ ] záložní video celé ukázky
- [ ] `.env` s klíčem + funkční fallback bez internetu
- [ ] 3 slajdy: problém, substituce (naivní vs. pravda), vize
