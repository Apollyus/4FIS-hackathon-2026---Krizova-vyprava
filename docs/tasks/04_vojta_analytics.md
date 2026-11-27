# Zadání: Vojta – Analytika, ground truth, integrace, MCP agent, pitch

> Pro tebe i tvého agenta. Nejdřív přečti `AGENTS.md`, `docs/PLAN.md`, `docs/CONTRACT.md`, `docs/DEMO.md`.

## Tvoje role

Tři věci: (1) **důkaz v datech** – analytika, která příběh najde bez znalosti scénáře; (2) **pravda** – pipeline, kontrafaktuál, ground truth, skóre; (3) **koordinace** – integrace modulů, hlídání harmonogramu, demo a pitch. Jsi i reviewer kontrol konzistence (nezávislost).

**Vlastníš:** `story2data/analytics/`, `story2data/evaluation/`, `pipeline.py`, `mcp_server.py`, `config.py`, `scripts/`, `docs/`, `tests/test_analytics.py`, `tests/test_pipeline.py`.

## 1. Pipeline (`pipeline.py`) – MUST, do M1

Postup v docstringu: baseline → sim → sim_cf (`scenario.counterfactual()`) → dataset → ground truth → checks → meta. Cache podle `scenario.run_id()`. `list_runs()` pro UI. `scripts/run_scenario.py` jako CLI.
Do M1 klidně se stuby ostatních – hlavně ať existuje cesta end-to-end a zapne se `test_end_to_end_demo_is_fast_and_consistent`.

## 2. Analytika – MUST (čte JEN dataset.sqlite)

- `decomposition.decompose(conn, by, freq)`: revenue = visitors × conversion × avg_basket; po kategoriích přes podíl účtenek obsahujících kategorii (CONTRACT §7 tvar výstupu). SQL nad `transactions`, `transaction_items`, `products`, `stores`, `store_visits_daily`.
- `changepoint.detect(series, metric, group)`: baseline z prvních ~6 týdnů, z-score + CUSUM, práh pevný. **Nelaď práh podle ground truth** – laď na `no_event` (nesmí najít nic výrazného) a pak ověř na ostatních.
- `investigate.investigate(conn)`: symptom (zlom v total revenue) → lokalizace (decompose po region/category/store, detect na každé složce, seřadit) → mechanismus (doplňkové řady: podíl nulových zásob, zpoždění dodávek po dodavateli = `delivered_date − promised_date`, index cen konkurence po regionu, kampaně, stížnosti po důvodech) → hypotézy s důkazy pro/proti (např. „kampaň: proběhla 22.2.–7.3., ale návštěvnost se pak vrátila a výpadky zásob nevysvětluje“).
- `counterfactual.counterfactual_series(run_dir, by)`: z `_truth/counterfactual_daily.csv`.
- `compare.compare_runs(conn_a, conn_b)`: metriky pro obrazovku Lab (viz docstring).
- Davidovo REST API volá jen tyhle funkce – tvary výstupů drž přesně podle CONTRACT §7 (a `frontend/src/api/types.ts`).

Cíl: na `supplier_delay` najít konverzi v kategoriích SUP03 a zpoždění SUP03; na `price_war` návštěvnost v REG2 a index cen; na `no_event` nic (nebo jen krátký výkyv kampaně označený jako kampaň).

## 3. Ground truth (`evaluation/ground_truth.py`) – MUST

`events` (ze scénáře + baseline: dotčené kategorie/prodejny), `propagation` (první den, kdy se `sim` a `sim_cf` liší nad prahem, po metrikách: delivery_delay, stockout_rate, visitors, conversion, revenue, complaints), `counterfactual` (gap celkem / po regionech / kategoriích + denní CSV). Díky CRN je rozdíl `sim − sim_cf` čistý efekt.

## 4. MCP agent – SHOULD (H10–H14)

- `mcp_server.py` dle docstringu (FastMCP: `dataset_info`, `list_tables`, `describe_table`, `run_sql` read-only, `submit_answer`), log do `agent_log.jsonl`. Nikdy nesmí otevřít `_truth/`.
- `scripts/make_blind_set.py`: B1–B4 (supplier_delay, price_war, no_event, combo) s **jinými seedy a entitami než demo**, štítky do `runs/blind/_labels.json`.
- Agent: existující klient (Claude Desktop / Claude Code) připojený na MCP, prompt: „Tržby se změnily. Zjisti, co se stalo, a odpověz přes submit_answer ve formátu …“ (CONTRACT §8). Nepsat vlastního agenta.
- `scoring.score(answer, run_dir)` dle vah v CONTRACT §8. **Nahrát záložní běh** (log + answer) pro demo.

## 5. Výukový balíček – SHOULD

`teaching_pack.build_teaching_pack(run_dir)`: `zadani_student.md` (jen symptom + popis tabulek), `reseni_ucitel.md` (z ground truth: co/kdy/kde, kontrafaktuální dopad, 3–5 referenčních SQL, poznámka o substituci: naivní srovnání kategorií efekt podhodnotí). Tlačítko ve frontendu dodá David.

## 6. Koordinace a pitch

- Každé ~2 h krátký sync (5 min): kdo co má, co blokuje, je `main` zelený?
- Na M1 a M2 osobně proklikej celé demo. Po H10 hlídej feature freeze MUST, po H14 vše.
- Review kontrol konzistence od Michala (jsou opravdu nad SQLite? dávají smysl?).
- Zeptat se mentorů na „desítky tabulek“ (PLAN – otevřené otázky).
- `docs/DEMO.md`: nacachovat runy, 3 slajdy (problém, substituce, vize), záložní video, 2× nácvik.

## Akceptační kritéria

- [ ] `python scripts/run_scenario.py contracts/examples/supplier_delay.json` < 5 s, vypíše 13/13 OK
- [ ] `investigate` najde správnou oblast na supplier_delay, price_war a combo, a nic falešného na no_event – **bez čtení `_truth/`** (ověř grepem importů)
- [ ] ground truth: CRN ověřeno (sim == sim_cf před prvním cause eventem)
- [ ] SHOULD: agent na B1–B4 + skóre + záložní nahrávka

## Postup

1. **H0–H1:** sync týmu, rozdat zadání, ověřit, že všichni mají venv a zelený pytest.
2. **H1–H5:** pipeline se stuby → `decompose` + `detect` (nad prvním reálným datasetem nebo ručně vyrobeným SQLite) → **M1** proklik.
3. **H5–H10:** `investigate`, ground truth, kontrafaktuál, review kontrol, ladění na 4 vzorech → **M2** proklik.
4. **H10–H14:** MCP + blind set + scoring, výukový balíček.
5. **H14–H18:** demo, slajdy, nácvik, video.
