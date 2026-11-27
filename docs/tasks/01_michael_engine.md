# Zadání: Michael Kříž – Simulační engine

> Pro tebe i tvého agenta. Nejdřív přečti `AGENTS.md`, `docs/PLAN.md`, `docs/CONTRACT.md`.

## Tvoje role

Jsi **srdce projektu a kritická cesta**. Všechno ostatní (data, analytika, frontend) stojí na tom, že `simulate()` vrátí kauzálně správný a deterministický `SimResult`. Kvalita simulace = to, co porota hodnotí („věrohodnost a konzistence“).

**Vlastníš:** `story2data/engine/` (`simulate.py`, `rules.py`, `mechanics/*.py`), `tests/test_engine.py`.
**Spolupracuješ hlavně s:** Michalem (dává ti `Baseline`, bere od tebe `SimResult`) a Vojtou (ground truth porovnává `sim` vs. `sim_cf`).

## Rozhraní (KONTRAKT)

```python
def simulate(scenario: Scenario, baseline: Baseline) -> SimResult   # story2data/engine/simulate.py
```
- Vstup: `Scenario` (`scenario.py`), `Baseline` (`types.py`) – pořadí řádků `baseline.stores`/`products` = indexy v polích `[S, P]`.
- Výstup: `SimResult` (`types.py`), sloupce přesně dle docstringu. `day` = int offset.
- Mechaniky: `engine/base.py` → `DayDrivers`, `Mechanic.apply(...)`. Registr `MECHANICS` v `mechanics/__init__.py`.

Dokud Michal nemá `build_baseline`, **napiš si v testu vlastní malou fake Baseline** (3 prodejny, 10 produktů, 3 dodavatelé) a jeď.

## Obchodní pravidla (`rules.py`) – co spočítat každý den `d`

Všechno vektorizovaně přes `[S]`, `[S,P]`. Náhoda jen `rng.gen(seed, "<stream>", d)` a vždy celé pole.

1. **Návštěvnost** `visitors[S] = base_visitors × dow_profile[weekday] × traffic_mult × churn_factor × lognormal_noise("traffic")`
2. **Poptávka** `demand[S,P] = Poisson(visitors[:,None] × propensity × propensity_mult × noise("demand"))`
3. **Dostupnost** `available = stock_open + received_today`
4. **Prodej** `sold = min(demand, available)`, `lost = demand − sold`
5. **Substituce** část `lost` (např. 30 %, stream "substitution") se přesune na `baseline.substitute_of[p]`, pokud má sklad → `substituted_in` (přičíst do `sold` náhradníka, odečíst z jeho skladu)
6. **Sklad** `stock_close = available − sold` (≥ 0, celé kusy)
7. **Objednávky** (periodická revize): když `stock_close + on_order < reorder_point` → objednat do `order_up_to`. `promised_day = d + base_lead`, skutečné doručení `d + base_lead + lead_time_extra[supplier] + šum("leadtime")` (šum ≥ 0, malý). Zapsat PO a naplánovat příjem (`arrivals[day, s, p]`). Dodávka = 1 řádek v `deliveries` na PO.
8. **Odliv věrných** `churn_factor[S]` pomalu klesá podle podílu ztracené poptávky v posledních ~14 dnech (malý efekt, pomalé zotavení) – dává překryv: dlouhý výpadek trochu sníží i návštěvnost.
9. **Stížnosti** `complaints_daily`: důvod `out_of_stock` ~ úměrně `lost` s **prodlevou 3–10 dní**; `price` ~ úměrně poklesu `competitor_index` v regionu; `quality`, `service` = nízké pozadí. Stream "complaints".
10. **Ceny konkurence** `competitor_prices[day, region, category] = competitor_index × (1 + malý šum("competitor"))`
11. **Ceny naše** pevné z `products.unit_price` (žádné promo v MUST). `revenue = sold × unit_price`.

Do `drivers` DataFrame zapisuj nenulové hodnoty, které měnily mechaniky (např. `lead_time_extra` pro SUP03 po dnech) – Vojta je potřebuje pro ground truth.

## Mechaniky (`mechanics/*.py`)

Každá mění **jen drivery**. Nikdy nesahá na tržby, sklad ani tabulky.

- `supplier_delay` (MUST): `lead_time_extra[k] += intensity × max_delay_days`
- `competitor_price_war` (MUST): v regionu `competitor_index[r, c] *= 1 − cut × w_c` (w = 1 high / 0.5 medium / 0.1 low price_sensitivity); `traffic_mult[stores v r] *= 1 − 0.8 × cut × intensity`; `propensity_mult[stores v r, produkty citlivých kategorií] *= 1 − 0.5 × cut × w_c × intensity`. Konstanty dej nahoru do souboru, ať jdou ladit.
- `marketing_campaign` (MUST, 15 min): `traffic_mult[stores] *= 1 + uplift × intensity`

## Obtížnost (`scenario.difficulty`, SHOULD)

`easy`: σ šumu malé · `medium`: střední · `hard`: velké. Jedna tabulka konstant σ pro traffic/demand/leadtime/competitor. Nic víc.

## Akceptační kritéria

- [ ] `simulate(s, b)` 2× za sebou → identické DataFrame (`pd.testing.assert_frame_equal`)
- [ ] **CRN test:** `simulate(s.counterfactual(), b)` vs. `simulate(s, b)` → **do `start_day` prvního cause eventu identické** (visitors, demand, sold…)
- [ ] supplier_delay: průměrná zpoždění dodávek SUP03 rostou po `start_day`; podíl dní s nulovou zásobou u jeho produktů roste; `visitors` celkem se mění < ~5 %; tržby v jeho kategoriích klesají vs. cf
- [ ] price_war: `visitors` v REG2 klesají vs. cf; v ostatních regionech beze změny; konverze (sold/visitors) celkově ~drží
- [ ] no_event: tržby vs. cf identické (decoy kampaň je v obou)
- [ ] bilance: `stock_close == stock_open + received − sold` všude, žádné záporné hodnoty
- [ ] demo scale (12 × 120 × 180) `simulate` < 1 s

## Postup (doporučené pořadí)

1. **H0–H1:** fake Baseline v testu, kostra smyčky přes dny, `DayDrivers.neutral`, prázdné výstupy se správnými sloupci.
2. **H1–H3:** pravidla 1–7 bez šumu + `supplier_delay` → první `SimResult`. **Hned pushni** (Michal a Vojta na tom staví M1).
3. **H3–H5:** šum přes `rng`, CRN test, determinismus test. Napojit na Michalovu `build_baseline`. → **M1**
4. **H5–H8:** `competitor_price_war`, `marketing_campaign`, substituce, churn, stížnosti, ceny konkurence, `drivers`.
5. **H8–H10:** akceptační testy výše, ladění konstant tak, aby efekty byly viditelné, ale ne kreslené (pokles tržeb v zasažené kategorii cca 10–25 %). → **M2**
6. **H10+:** obtížnost; COULD: objednávka u náhradního dodavatele po X dnech výpadku.

## Na co si dát pozor

- **Tvar losovaných polí nesmí záviset na scénáři.** Šum lead time losuj každý den pro celé `[S,P]`, i když objednáváš jen 3 položky. Jinak se rozjede CRN.
- Žádné `for s in stores: for p in products`. Jen `for d in range(days)`.
- Celé kusy (int), žádné záporné sklady, žádná dodávka před objednávkou.
- Ladění konstant dělej proti **kontrafaktuálu**, ne proti ground truth analytiky.
