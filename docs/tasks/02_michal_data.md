# Zadání: Michal Kozumplík – Datová vrstva + LLM interpreter

> Pro tebe i tvého agenta. Nejdřív přečti `AGENTS.md`, `docs/PLAN.md`, `docs/CONTRACT.md`.

## Tvoje role

Vyrábíš **firmu na začátku** (baseline) a **dataset na konci** (to, co uvidí porota, analytik i agent). Odpovídáš za to, že data vypadají jako z reálné firmy a že sedí na korunu – kontroly konzistence jsou tvoje. Navíc převod textu příběhu na scénář přes LLM.

**Vlastníš:** `story2data/data/` (`baseline.py`, `expand.py`, `build.py`, `validate.py`, `store.py`), `story2data/llm/` (`client.py`, `interpreter.py`), `data/` (šablony textů), `tests/test_data.py`, `tests/test_llm.py`.
**Spolupracuješ:** s Michaelem (on bere tvoji `Baseline`, ty bereš jeho `SimResult`), s Vojtou (pipeline volá tvoje funkce; reviewuje tvoje kontroly), s Davidem (jeho REST API volá `interpret` a `build_baseline`).

## Rozhraní (KONTRAKT)

```python
build_baseline(scenario) -> Baseline                          # data/baseline.py
build_dataset(scenario, baseline, sim) -> Dataset             # data/build.py
expand_transactions(...) / expand_complaints(...)             # data/expand.py
write_dataset(run_dir, dataset) -> Path; open_dataset(run_dir, read_only=True)   # data/store.py
run_checks(conn) -> list[CheckResult]                         # data/validate.py
interpret(text, baseline, base=None) -> Scenario              # llm/interpreter.py
complete_json(system, user, json_schema) -> dict              # llm/client.py
```
Tabulky a sloupce: **přesně `story2data/schema.py`**. ID formáty: CONTRACT §3.

## 1. Baseline (`baseline.py`) – PRVNÍ PRIORITA (Michael na tom stojí)

Deterministicky z `rng.gen(seed, "baseline", …)` a `scenario.company`, **nezávisle na events**.
- `regions` (REG1..): česká jména (Praha, Brno, Ostrava, Plzeň…), `stores` (ST01..): město, velikost, region; rozdělit rovnoměrně.
- `categories` (CAT01..): např. Pečivo, Mléčné, Ovoce a zelenina, Maso, Nápoje, Drogerie, Trvanlivé, Mražené; `price_sensitivity` low/medium/high (aspoň 2 high, 2 low).
- `suppliers` (SUP01..): věrohodná jména firem, `base_lead_time_days` 2–5, `reliability_rating`.
- `products` (P0001..): název (kategorie + varianta), `unit_price` log-normálně podle kategorie, `unit_cost` ≈ 60–75 % ceny. Každý dodavatel 1–2 kategorie, **každá kategorie ≥ 2 dodavatelé**.
- `customers` (C00001..): `home_store_id`, `segment` (family / single / senior / student), `joined_date` před obdobím.
- Skryté parametry (`types.Baseline`): `store_base_visitors` (300–1500 podle velikosti), `propensity[S,P]` (aby průměrně ~3 kusy na účtenku a ~60–70 % návštěvníků nakoupilo), `substitute_of[P]` (náhrada ze stejné kategorie od jiného dodavatele), `reorder_point`, `order_up_to`, `initial_stock` (sklad na ~5–8 dní poptávky), `dow_profile[7]` (víkend vyšší).
- `summary_for_llm()`: krátký text „SUP03 FreshFarm a.s. – dodává Mléčné, Pečivo; …; regiony REG1 Praha …“.

**Do H2 pushni funkční `build_baseline`**, i kdyby byla hrubá. Pak zjemňuj.

## 2. Dataset (`build.py`, `expand.py`, `store.py`)

- `day` → `date` přes `scenario.period.day_to_date`.
- `inventory_daily`, `store_visits_daily`, `purchase_orders`, `deliveries` = přímé převody ze `SimResult` (bez latentních sloupců `demand`, `lost`, `substituted_in`!).
- **Účtenky** (`expand_transactions`): `n_receipts[s,d] = round(Σ_p sold[s,p,d] / 3.0)` (min 1, pokud něco prodáno). Kusy rozdělit mezi účtenky náhodně (stream "receipts"), **součty musí přesně sedět se `sold`**. ~40 % účtenek s `customer_id` (zákazník s `home_store_id` = ta prodejna; stream "customers"). Tím konverze = účtenky / návštěvníci sama klesne při výpadcích a drží při poklesu návštěvnosti.
  Vektorizace: např. pro každý store-den vygenerovat přiřazení kus → účtenka přes `rng.integers` na „rozbalený“ vektor kusů. Demo < 2 s.
- **Stížnosti** (`expand_complaints`): z `complaints_daily` počty → řádky; `product_id` u out_of_stock; text ze šablon `data/complaint_templates.json` (15–20 variant na důvod, placeholdery `{product_name}`, `{store_name}`, `{days}`; vygeneruj jednou LLM a commitni). ~50 % stížností s customer_id.
- `competitor_price_checks`: jen pondělky. `marketing_campaigns`: z eventů typu `marketing_campaign` (název, kanál, rozpočet vymysli deterministicky).
- SHOULD: `supplier_invoices` (`amount = qty_delivered × unit_cost`, `late_delivery_credit` = 2 % za každý den zpoždění oproti promised), `nps_surveys` (vzorek zákazníků, skóre nižší v prodejnách/obdobích s výpadky a stížnostmi).
- `write_dataset`: SQLite přes `schema.ddl`, indexy na `date`, `store_id`, `product_id`; `open_dataset` read-only (`file:…?mode=ro`, `uri=True`).

## 3. Kontroly (`validate.py`)

Všech 13 z CONTRACT §6, **jen SQL nad dataset.sqlite** (ne přes interní data enginu). Každá vrací `CheckResult(name, passed, detail)` s počtem porušení. Vojta je zreviewuje. Tohle je argument pro porotu „věrohodnost a konzistence“ – ať jsou jména kontrol srozumitelná česky.

## 4. LLM interpreter (`llm/`)

- `client.py`: `LLM_PROVIDER` z `.env` (anthropic | openai | none), structured output / tool use, timeout, výjimka `LLMUnavailable`.
- `interpreter.py`: system prompt = katalog mechanik (CONTRACT §2) + `baseline.summary_for_llm()` + pravidla. Výstup → `Scenario.model_validate` → při chybě 1 retry s chybou → jinak výjimka.
  - Jen podporované typy a existující ID. „Dodavatel mléka“ → najdi SUP podle kategorie.
  - Neznámé části → `interpretation.unsupported_parts`, status `partial` / `unsupported`. **Nikdy netiše přemapovat** (např. „manažer krade ze skladu“ = unsupported).
  - Kalendářní data → `start_day` offset; „postupně“ → `ramp_days` ~ 14–21; „falešná stopa / zároveň kampaň“ → `role: decoy`.
  - Fallback bez LLM: nabídni nejpodobnější `contracts/examples/*.json` (jednoduché klíčové slovo).
- Test: 6 textů (4 vzory + 1 partial + 1 unsupported) → ověřit typy, entity a status.

## Akceptační kritéria

- [ ] `build_baseline` deterministická (2× = stejné DataFrame), obsahuje SUP03, SUP05, REG1–3, každá kategorie ≥ 2 dodavatelé
- [ ] `build_dataset` vyrobí všech 13 MUST tabulek se sloupci přesně dle schématu
- [ ] na supplier_delay a price_war projde **13/13 kontrol** (12/12 bez faktur)
- [ ] celý dataset (rozpad na účtenky) pro demo scale < 2 s, SQLite < ~100 MB
- [ ] interpreter: 4 vzorové texty → správné typy/entity; „krádež ve skladu“ → unsupported; bez API klíče → fallback, ne pád

## Postup

1. **H0–H2:** `build_baseline` (hrubě) + `summary_for_llm` → push. `store.py` (DDL, zápis, read-only open).
2. **H2–H5:** `build_dataset` s přímými převody + jednoduché účtenky; napojit na Michaelův první `SimResult` → **M1** (dataset.sqlite existuje).
3. **H5–H8:** kontroly 1–12, stížnosti se šablonami, competitor_price_checks, marketing_campaigns, zjemnění baseline (realistická jména, ceny).
4. **H8–H10:** LLM interpreter + fallback + testy → **M2**.
5. **H10+:** faktury s dobropisy, NPS, kontrola 13, CSV export (pro výukový balíček).

## Na co si dát pozor

- Žádné latentní veličiny v exportu (poptávka, ztracené prodeje) – jinak je příběh „vložený jako ukazatel“, což zadání zakazuje.
- Náhoda jen přes `rng.gen` (streamy `baseline`, `receipts`, `customers`, `texts`).
- Data mají vypadat obyčejně: realistická jména, ceny s haléři (x,90), víkendové špičky.
