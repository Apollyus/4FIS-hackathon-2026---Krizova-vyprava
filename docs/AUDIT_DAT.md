# Nezávislý audit dat – realističnost, mezery, smysl

Skript: `scripts/audit_data.py` – **nepoužívá nic z `story2data`** (ani `validate.py`, `checks.json`, `_truth/`).
Čte jen `dataset.sqlite` a `scenario.json` (jako zadání, co má být v datech vidět).

```
python3 scripts/audit_data.py runs/<id> [runs/<id2> …] --out audit_out
```

Prověřeno 8 běhů (28. 11. 2026), pokrývají všech 5 typů událostí:

| běh | firma | období | události |
|---|---|---|---|
| combo-s7-bace48d8 | Krámek, 12 prodejen | 180 d | supplier_delay, price_war, kampaň (decoy) |
| pribeh-s42-a32a4371 | Krámek, 12 | 180 d | supplier_delay |
| pribeh-s42-ae476e15 | Krámek, 12 | 180 d | price_war |
| pribeh-s42-ba256187 | Krámek, 20 | 365 d | supplier_delay, kampaň |
| blind B1 / B4 | Krámek, 12 | 180 d | kampaň / price_war + kampaň (jiné seedy) |
| pribeh-s42-c5e0f105 | FitBlok (posilovny), 4 | 334 d | 6× demand_shift, price_change |
| supplier_delay-s42-830e3db1 | Zrnko (e-shop s kávou), 4 | 365 d | Black Friday demand_shift + price_change, léto |

Výsledek: **0 FAIL, 57 WARN, 235 INFO.**

## ✅ Co je v pořádku (všechny běhy)

- **Žádné mezery:** úplná mřížka obchod×den (návštěvnost) i obchod×produkt×den (sklad), žádný den bez účtenek, žádné propady obratu sítě.
- **Časová logika:** nikdo nenakupuje před registrací ani před otevřením prodejny; faktury nejsou před dodáním; PO, dodavatel, produkt a faktura sedí.
- **Události jsou v datech vidět a mají správný směr:**
  - supplier_delay: zpoždění dodávek dodavatele 0,2 → 5,1 dne,
  - price_war: −11 % obratu v regionu proti kontrolním regionům,
  - kampaň: +9 %,
  - demand_shift −30 %: −29 %,
  - Black Friday: 13 460 účtenek vs. ~2 000 běžně.
- **Rozumné hodnoty:**
  - týdenní rytmus (pátek a sobota +11–25 %),
  - marže 25–40 %,
  - medián účtenky ~140–150 Kč a 3 položky,
  - index konkurence 0,85–1,06,
  - průzkum cen konkurence každých 7 dní.

## ⚠️ Co nepůsobí reálně (seřazeno podle toho, jak moc to porota uvidí)

1. **Sortiment nesedí na obor firmy.** FitBlok (síť posiloven) i Zrnko (e-shop s kávou) prodávají rohlíky, banány a prací gel přes kamenné „prodejny“. Katalog je napevno potravinový. Pro demo s vlastním příběhem je to nejviditelnější slabina.
2. ~~Stížnosti „out_of_stock“ nesouvisí se skladem.~~ **Falešný poplach.** Stížnost přichází se zpožděním. U všech kontrolovaných stížností zboží v předchozích 10 dnech skutečně došlo. Kontrola v auditu je opravená.
3. **Prodej ve státní svátky** (1. 1., Velikonoční pondělí, 8. 5., 28. 9., 28. 10., 25.–26. 12.) jde v plném objemu, přestože prodejny nad 200 m² mají v ČR zavřeno.
4. **Zákazníci nakupují ze 100 % v domovské prodejně.** Nikdo nikdy nenakoupí jinde.
5. **Moc „čisté“ vztahy mezi veličinami:**
   - obrat vs. velikost prodejny má korelaci 0,98–1,00,
   - konverze návštěvník → účtenka je na všech prodejnách stejná (61–65 % ± 1 bod),
   - 96–98 % řádků účtenky je 1 kus (v potravinách by mělo být běžné 2–6 ks rohlíků, jogurtů a podobně).
6. **Rating dodavatele neodpovídá chování.** Rating 0,87–0,99, ale včasnost všech dodavatelů vychází stejně (~0,91, v seedu 7 ~0,82).
7. **Sklad se nepřizpůsobuje poptávce.** FitBlok ST03 při −90 % poptávce drží zásobu na 63–100 dní prodeje (jinak 7 dní).
8. **Stížnosti jsou šablonovité:** jen 3–13 % unikátních textů.
9. **NPS v běhu Zrnko má špičku na 0** (269× nula proti 16× jednička), soustředěnou do 30. 11.–14. 12. Buď je to záměrný následek Black Friday, nebo se chybějící hodnoty kódují jako 0 místo NULL. Stojí za ověření u Michala.
10. **Tržba na m²** vychází ~17–48 tis. Kč za rok. Orientačně je to spíš nízko, ale tento benchmark není ověřený.

## 🔧 Opravy (větev `vojta/overeni-dat`)

| # | Problém | Oprava | Soubor |
|---|---|---|---|
| 1 | Prodej ve svátky | Prodejny nad 200 m² mají v zavírací svátky návštěvnost 0. Den předtím je o 50 % víc nákupů; u pondělního svátku (Velikonoce) se nákupy dohánějí v úterý, aby týdenní řady neměly umělý skok. Velikonoce se počítají algoritmem. | `engine/rules.py` (`holiday_traffic`), `engine/simulate.py` |
| 2 | 100 % nákupů doma | 15 % účtenek s kartou má zákazníka odjinud. NPS je dál jen po skutečném nákupu. | `data/expand.py` (`_assign_customers`) |
| 3 | Obrat ∝ m², stejná konverze | Každá prodejna má vlastní lokalitu (návštěvnost ×lognormal σ 0,25) a kupní sílu (konverze ×0,8–1,2). Je to nový stream `_K_STORE_CHARACTER`, ostatní skryté parametry se nemění. | `data/baseline.py` |
| 4 | Rating ≠ včasnost | Šance na zpoždění = 1 − rating (u medium). Easy a hard ji úměrně zmenšují nebo zvětšují. | `engine/rules.py` (`replenish`) |
| 5 | NPS špička na 0 | Očekávané skóre prodejny má spodní mez 3,5. | `data/derived.py` |
| 6 | Řádek účtenky = 1 ks | Kusy se nejdřív seskupí do balení podle kategorie (pečivo 2–6, mléčné 1–3, nápoje 1–4…), teprve balení jdou do účtenek. | `data/expand.py` |
| 7 | Přezásobení | Objednávací bod a cílová zásoba se násobí 14denním průměrem poptávky vůči baseline (meze 0,1–3×). | `engine/simulate.py`, `engine/rules.py` |
| 8 | Šablonovité stížnosti | Text = volitelný úvod + šablona + volitelný závěr. Unikátních textů je 47–65 % místo 3–13 %. | `data/expand.py` |

Upravené testy: `test_data.py` teď ověřuje „většinou doma (75–95 %)“, konverze v průměru 1,95 ±20 % a podíl řádků s více kusy. Původní testy výslovně vyžadovaly staré nerealistické chování.

**Po opravách** (combo, supplier_delay, price_war, no_event, 365 dní / 20 prodejen, B2): **0 FAIL, 0 WARN.**
- Svátky: 0 prodejů.
- Doma 86 %.
- Konverze po prodejnách 50–75 %.
- Korelace obratu s m² 0,74–0,86.
- Řádky s 1 ks: 57–59 %.
- Krytí zásobou max 7 dní.
- Rating odpovídá včasnosti (mimo dodavatele se zpožděním ze scénáře).

Analytika (`investigate`) na stejných scénářích dál dává skutečnou příčinu na 1. místo se skóre 1,0. Falešné stopy jsou o něco silnější, což odpovídá realističtějšímu šumu.

⚠️ **Po merge je potřeba přegenerovat běhy.** `run_id` je hash scénáře, takže pipeline by jinak vrátila stará data z cache. Spusť `--force`, nebo smaž `runs/`, a přegeneruj i slepou sadu (`scripts/make_blind_set.py`).

**Zbývá (bod 9):** sortiment podle oboru firmy. Potřebuje nové volitelné pole v `Company` a úpravu LLM interpretu.

## Poznámky k interpretaci

- `transactions.customer_id` je z 60 % prázdné. Jde o anonymní účtenky bez věrnostní karty, což je realistické.
- U FitBlok `price_change +20 %` audit ukazuje obrat +24 %. Je to ale tím, že porovnávací okno spadá do letního útlumu. Podle kusů je reakce správná: objem po zdražení zůstal na letní úrovni, místo aby se vrátil.
