# PLAN – co stavíme a proč (finální rozhodnutí po 3 nezávislých review)

## Co je Story2Data

Generátor syntetických firemních světů: z textového příběhu udělá scénář, odsimuluje firmu a vyrobí propojený dataset, ve kterém je příběh dohledatelný. Protože jde o simulaci, známe pravdu – včetně toho, co by se stalo bez události (kontrafaktuál).

**Pitch:** *„Ostatní generují tabulky. My generujeme světy, ve kterých jde dokázat, co způsobilo co.“*
Na pódiu vždy: *„Známe pravdu světa, který jsme vytvořili“* – ne tvrzení o skutečné firmě.

## Jak splníme 4 povinné body zadání

| Zadání | Řešení |
|---|---|
| 1. Zadání příběhu | Text → LLM → editovatelný Scenario JSON. Status supported / partial / unsupported – nic se netiše nepřekládá. |
| 2. Datový model + propojené tabulky | 13 tabulek MUST + 2 číselníky (+ 2 SHOULD), ER diagram generovaný ze `schema.py`, 13 kontrol konzistence. |
| 3. Důkaz v datech | Obecný **rozklad tržeb** (návštěvnost × konverze × košík) po regionech/kategoriích/prodejnách + **detekce bodu zlomu z dat** (ne ze scénáře) + hypotézy pro/proti. Funguje pro jakýkoli příběh. |
| 4. Změna parametru | Re-run se změnou a srovnání; **common random numbers** → rozdíl je jen efekt změny. Plus kontrafaktuál. |

## Klíčová technická rozhodnutí (už se nemění)

1. **LLM jen překládá text → JSON.** Data vyrábí deterministická simulace.
2. **Granularita store × product × den, agregovaně.** Účtenky se rozpadnou až na konci. Rychlé (re-run + kontrafaktuál na pódiu).
3. **Mechaniky mění jen drivery** (návštěvnost, chuť koupit, dodací lhůta, ceny konkurence). Následky počítají sdílená obchodní pravidla → mechaniky jdou kombinovat.
4. **Náhoda = funkce (seed, stream, den)** s pevným tvarem polí → kontrafaktuál a diff jsou čisté.
5. **Ground truth oddělený** v `_truth/`. Analytika a agent ho nikdy nevidí.
6. **Kontroly konzistence jen nad exportovaným SQLite**, nezávisle na enginu.
7. **React (Vite + TS) + FastAPI.** API je tenká vrstva bez logiky; frontend od H0 jede nad mock daty se stejnými tvary.
8. LLM poskytovatel přepínatelný přes `.env`; bez LLM jede fallback na vzorové scénáře.

## Dvě zrcadlové mechaniky (+ falešná stopa)

| | Zpoždění dodavatele | Cenová válka konkurenta |
|---|---|---|
| Symptom | pokles tržeb | pokles tržeb |
| Návštěvnost | ~stabilní (mírný odliv věrných při dlouhém výpadku) | klesá v jednom regionu |
| Konverze | klesá v kategoriích dodavatele | celkově drží, mírně klesá v cenově citlivých kategoriích |
| Kde | kategorie dodavatele, všechny regiony | jeden region, hlavně cenově citlivé kategorie |
| Stopa | delší dodávky, nuly na skladě, substituce, stížnosti „není skladem“ | index cen konkurence, stížnosti „drahé“ |

Záměrný **překryv** (ne dokonalá zrcadla), aby test agenta nebyl volba ze dvou možností. **Marketingová kampaň** = falešná stopa ve stejném období.

Reakce firmy: **substituce** (část zákazníků koupí náhradu) v MUST. Objednávka u náhradního dodavatele jen COULD.
Pozor (slajd do pitche): kvůli substituci naivní srovnání kategorií efekt **podhodnotí** – kontrafaktuál ukáže skutečný dopad.

## Scope

| Priorita | Funkce | Vlastník |
|---|---|---|
| MUST | Scenario + vzory, kontrakt | hotovo |
| MUST | Baseline (kmenová data, ID, skryté parametry) | Michal |
| MUST | Engine: supplier_delay, competitor_price_war, marketing_campaign, substituce, CRN | Michael |
| MUST | Dataset 13+2 tabulek, rozpad na účtenky, stížnosti se šablonami, SQLite | Michal |
| MUST | 13 kontrol konzistence | Michal (review Vojta) |
| MUST | LLM interpreter se statusem a fallbackem | Michal |
| MUST | Pipeline + kontrafaktuál + ground truth + cache | Vojta |
| MUST | Rozklad tržeb + detekce zlomu + vyšetřování (hypotézy) | Vojta |
| MUST | REST API (FastAPI) + React UI: Scénář, Data (+ER, kontroly), Vyšetřování, Lab (diff + kontrafaktuál) | David |
| SHOULD | MCP server + agent naslepo (4 scénáře) + skóre | Vojta (UI stránka David) |
| SHOULD | Výukový balíček (zadání student / řešení učitel) | Vojta |
| SHOULD | Úroveň obtížnosti (šum, falešná stopa), faktury s dobropisy, NPS | Michael / Michal |
| COULD | Objednávka u náhradního dodavatele, špinavá data, živé přehrávání simulace, AI chat nad daty | – |
| WON'T | Více domén, AI generované schéma, hlasový sběr dat, kalibrace z reálných dat, výuková platforma | vize na 1 slajd |

## Otevřené otázky

- [ ] Zeptat se mentorů, jak myslí „desítky tabulek“ (pokud trvají: přidat číselníky / SHOULD tabulky, ne nové simulace).
- [ ] Délka pitche a jestli bude projektor/internet (kvůli LLM naživo → máme fallback).
