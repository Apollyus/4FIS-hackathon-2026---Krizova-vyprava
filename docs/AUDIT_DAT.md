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
2. **Stížnosti „out_of_stock“ nesouvisí se skladem.** V 80–100 % případů bylo zboží ráno skladem (průměrně 67 ks). Agent, který stížnosti porovná se skladem, uvidí nesmysl.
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

## Poznámky k interpretaci

- `transactions.customer_id` je z 60 % prázdné. Jde o anonymní účtenky bez věrnostní karty, což je realistické.
- U FitBlok `price_change +20 %` audit ukazuje obrat +24 %. Je to ale tím, že porovnávací okno spadá do letního útlumu. Podle kusů je reakce správná: objem po zdražení zůstal na letní úrovni, místo aby se vrátil.
