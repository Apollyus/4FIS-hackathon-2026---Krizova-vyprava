# CONTRACT – rozhraní mezi moduly

> Tohle je jediný zdroj pravdy o tom, jak do sebe části zapadají. **Kód kontraktu je hotový** (`story2data/scenario.py`, `types.py`, `schema.py`, `rng.py`, `engine/base.py`, `contracts/examples/`). Měnit jen po dohodě: napiš do týmového chatu, co a proč, počkej na OK dotčených lidí, uprav kód i tento soubor v jednom commitu `contract: …`.

## 1. Tok dat

```
text příběhu ──(Michal: llm.interpreter.interpret)──▶ Scenario (JSON)
                                                         │
Scenario ──(Michal: data.baseline.build_baseline)──▶ Baseline (kmenová data + skryté parametry)
                                                         │
Scenario + Baseline ──(Michael: engine.simulate)──▶ SimResult            (skutečný běh)
Scenario.counterfactual() + Baseline ──(simulate)──▶ SimResult_cf        (stejný seed, bez "cause" eventů)
                                                         │
Baseline + SimResult ──(Michal: data.build.build_dataset)──▶ Dataset ──▶ runs/<id>/dataset.sqlite
Scenario + SimResult + SimResult_cf ──(Vojta: evaluation.ground_truth)──▶ runs/<id>/_truth/
dataset.sqlite ──(Michal: data.validate.run_checks)──▶ checks.json
dataset.sqlite ──(Vojta: analytics.*)──▶ rozklad tržeb, body zlomu, hypotézy   ◀── NIKDY nečte _truth/
                                    ──(Vojta: mcp_server)──▶ AI agent       ◀── NIKDY nevidí _truth/
celé orchestruje Vojta: pipeline.run(scenario) -> RunResult
REST API (David, story2data/api/main.py) volá jen funkce z §7  ──▶  React frontend (David, frontend/)
```

## 2. Scénář (`story2data/scenario.py`)

- Vzory: `contracts/examples/*.json` (supplier_delay, price_war, no_event, combo).
- Události mají `start_day` jako **offset od `period.start`**, `ramp_days` (lineární náběh), `duration_days` (None = do konce), `role`: `cause` (příčina) | `decoy` (falešná stopa) | `background` (kulisa: sezónnost, běžné svátky – v kontrafaktuálu zůstává, nic nevysvětluje).
- `Event.intensity(day)` → 0..1. Engine ji násobí parametry mechaniky.
- Podporované typy (katalog, nic jiného interpreter nesmí vyrobit):

| type | params | co mění (drivery) | MUST/SHOULD |
|---|---|---|---|
| `supplier_delay` | `supplier_id`, `max_delay_days` | `lead_time_extra[supplier]` | MUST |
| `competitor_price_war` | `region_id`, `price_cut_pct` | `competitor_index`, `traffic_mult` a `propensity_mult` v regionu (hlavně cenově citlivé kategorie) | MUST |
| `marketing_campaign` | `traffic_uplift_pct`, volitelně `region_id` | `traffic_mult` | MUST (jednoduchá, typicky decoy) |
| `demand_shift` | `change_pct` (−90 až +900), volitelně `region_id`, `category_id` | bez kategorie `traffic_mult`, s kategorií `propensity_mult` jen v ní | obecná: sezóna, svátky, Black Friday, počasí |
| `price_change` | `change_pct` (−70 až +100, sleva záporně), volitelně `region_id`, `category_id` | `price_mult` (skokem, bez náběhu) + `propensity_mult` podle elasticity kategorie | obecná: naše slevy, výprodej, zdražení; v datech tabulka `price_changes` |

- Obecné typy (`demand_shift`, `price_change`) skládají většinu „co se v datech stalo“; jedna věta může dát víc událostí (Black Friday = `demand_shift +400` + `price_change −20` na 1 den). Volitelné parametry a meze: `scenario.EVENT_OPTIONAL_PARAMS`, `scenario.EVENT_BOUNDS`.
- `Scenario.data_issues` (volitelné, None = čistá data): `duplicate_customers_pct`, `missing_values_pct`, `typos_pct`. Simulaci nemění, aplikuje se na hotové tabulky (`data/quality.py`) – duplicitní zákazník s novým ID, prázdné `customers.segment` / `stores.city`, překlepy v `products.name` / `stores.city`. Klíče zůstávají platné (kontroly 1–2 projdou). Co přesně je pokažené, je v `_truth/ground_truth.json` → `data_issues`.
- Co simulace neumí (vratky, předplatné, dopravci a doručení, rušení objednávek, platby…), jde do `interpretation.unsupported_parts`. Když z textu nejde žádná událost, `story.generate` vyrobí firmu bez událostí (status `partial`) místo chyby.

- `Scenario.counterfactual()` = stejný scénář bez `cause` eventů. `Scenario.run_id()` = `<scenario_id>-s<seed>-<hash8>` (deterministické → cache).
- **Měřítko `scale`** (demo/full) data zatím nemění, proto se do hashe počítá vždy jako `demo` (jeden svět = jedno `run_id`). Až začne data ovlivňovat, odstranit normalizaci v `Scenario.content_hash` a zvýšit `DATA_VERSION`.
- **Více zadání, jeden svět:** když `pipeline.run` vrátí běh z cache pro jiný text příběhu, data zůstanou, `scenario.json` dostane poslední `interpretation` a celá historie je v `runs/<id>/interpretations.json` (`/api/runs/{id}` ji vrací jako `interpretations`).
- **Verze generátoru `config.DATA_VERSION`**: kdo změní, co ze stejného scénáře vznikne (baseline, engine, rozpad na účtenky, šablony…), zvýší ji o 1. Od verze 2 je v hashi, takže stejný scénář dostane nové `run_id` a starší běh zůstane uložený beze změny. `meta.json` nese `data_version`; `/api/runs` a `/api/runs/{id}` vrací i `outdated` a UI starší běh označí („zastaralý“, s nabídkou vytvořit ho znovu).
- `interpretation.status` = `supported | partial | unsupported`. UI ho musí ukázat.

## 3. ID entit (generuje baseline, deterministicky ze seed + company)

`REG1..`, `ST01..`, `SUP01..`, `CAT01..`, `P0001..`, `C00001..`, `PO000001..`, `D000001..`, `T0000001..`, `CMP0001..`, `PC0001..` (naše změny cen).
Každý dodavatel zásobuje 1–2 kategorie, každá kategorie má ≥ 2 dodavatele (substituce). Defaultní company musí obsahovat `SUP03`, `SUP05`, `REG1`, `REG2`, `REG3`.

**Kontext firmy z příběhu** (volitelná pole `Company`, výchozí `None` = číselníky baseline podle pořadí a seedu):

| pole | tvar | co dělá v baseline |
|---|---|---|
| `regions` | `[{name, store_cities: [město, …]}]` | první `REG` dostanou tyto názvy; každé město v `store_cities` = jedna prodejna (jdou jako první `ST`), zbytek do `n_stores` se doplní do regionů s nejméně prodejnami |
| `categories` | `[název z katalogu]` | první `CAT` = tyto kategorie, neznámé názvy se přeskočí, zbytek z katalogu |
| `suppliers` | `[{name, categories: [≤ 2 názvy]}]` | první `SUP` mají tento název a kategorie; ostatním baseline kategorie doplní |

Délky nesmí přesáhnout `n_regions` / `n_stores` (součet měst) / `n_categories` / `n_suppliers`. Plní je `story.scenario_from_story` (setup z textu); nevyplněná pole nemění `run_id`.

## 4. Simulace (`types.SimResult`, `engine/base.py`)

- **Granularita: store × product × den, agregovaně.** Jednotlivé účtenky vznikají až v datové vrstvě. Smyčka jen přes dny (180), uvnitř numpy pole `[S, P]`.
- Mechaniky mění jen `DayDrivers` (`traffic_mult[S]`, `propensity_mult[S,P]`, `lead_time_extra[K]`, `competitor_index[R,C]`, `price_mult[S,P]` = naše prodejní cena vůči ceníku; `store_product_daily.unit_price` je skutečná denní cena). Následky počítají sdílená pravidla v `engine/rules.py`.
- **Náhoda jen přes `rng.gen(seed, stream, day)` s pevným tvarem polí** (losuj celé `[S,P]`, i když potřebuješ pár prvků). Jinak kontrafaktuál a diff nefungují.
- `SimResult.store_product_daily` obsahuje i latentní `demand`, `lost`, `substituted_in` – ty se **neexportují**, jdou jen do ground truth.

## 5. Run na disku

```
runs/<run_id>/
  scenario.json
  meta.json                 # run_id, created, seed, scale, timings{baseline,sim,sim_cf,dataset,checks,total}, row_counts
  dataset.sqlite            # JEDINÉ, co vidí analytika, UI-vyšetřování a MCP agent
  dataset_csv/*.csv         # SHOULD (export)
  checks.json               # [{name, passed, detail}]
  _truth/                   # skrytá pravda – jen pipeline, ground_truth, scoring, counterfactual view
    ground_truth.json
    counterfactual_daily.csv
    latent.csv.gz           # demand/lost/substituted_in (volitelné)
  agent_log.jsonl           # SHOULD – volání MCP toolů
  agent_answer.json         # SHOULD – odpověď agenta
  teaching_pack/            # SHOULD
```

## 6. Kontroly konzistence (`data/validate.py`, jen SQL nad dataset.sqlite)

| # | kontrola | pravidlo |
|---|---|---|
| 1 | primary keys | žádné duplicity PK v žádné tabulce |
| 2 | foreign keys | každý FK odkazuje na existující řádek (NULL customer_id povolen) |
| 3 | chronologie dodávek | `delivered_date >= order_date` |
| 4 | bilance zásob | `stock_close = stock_open + received - sold`, `stock_close >= 0` |
| 5 | návaznost zásob | `stock_open(d) = stock_close(d-1)` |
| 6 | příjem = dodávky | `sum(received)` po store×product×den = `sum(qty_delivered)` dodávek toho dne |
| 7 | prodej = účtenky | `sum(sold)` v inventory_daily = `sum(qty)` v transaction_items po store×product×den |
| 8 | účtenky sedí | `total_amount = sum(line_amount)`, `n_items = počet řádků`, `line_amount = qty × unit_price` |
| 9 | ceny | `unit_price` na řádku = ceník produktu, nebo ceník × (1 + `change_pct`) některé naší změny ceny z `price_changes` (tolerance 1 haléř), vždy > 0 |
| 10 | návštěvnost ≥ nákupy | `visitors >= count(transactions)` po store×den |
| 11 | období | všechna data v `[period.start, period.start + days)` |
| 12 | stížnosti | `complaint.date` v období, reason ∈ {out_of_stock, price, quality, service} |
| 13 | faktury (SHOULD) | `amount = qty_delivered × unit_cost`, dobropis jen u pozdních dodávek |

Kontroly píše Michal, **reviewuje Vojta** (nezávislost na autorovi enginu).

## 7. API pro frontend

### 7a. Python funkce, které volá `story2data/api/main.py` (nic jiného)

```python
from story2data.pipeline import run, list_runs              # run(scenario, force=False) -> RunResult
from story2data.story import generate                        # generate(text) -> (Scenario, RunResult): pár vět -> celý dataset
from story2data.llm.interpreter import interpret            # interpret(text, baseline, base=None) -> Scenario
from story2data.data.baseline import build_baseline         # pro interpret() a selectboxy v UI
from story2data.data.store import open_dataset              # read-only sqlite3.Connection
from story2data.schema import TABLES                        # ER diagram, vrstvy tabulek
from story2data.analytics.decomposition import decompose    # -> [period, group, revenue, visitors, transactions, conversion, avg_basket]
from story2data.analytics.investigate import investigate    # -> Findings(symptom, localized, mechanisms, hypotheses, series)
from story2data.analytics.counterfactual import counterfactual_series  # -> [date, group, revenue_actual, revenue_cf, gap_abs, gap_pct]
from story2data.analytics.compare import compare_runs       # -> {metrics: [...], revenue: [...]}
from story2data.evaluation.scoring import score             # SHOULD
```

### 7b. REST endpointy (FastAPI, prefix `/api`; TS typy ve `frontend/src/api/types.ts`)

| Metoda | Cesta | Vrací (TS typ) | Volá |
|---|---|---|---|
| GET | `/examples` | `Scenario[]` | `contracts/examples/*.json` |
| POST | `/baseline` (body: Scenario) | `BaselineSummary` | `build_baseline` |
| POST | `/interpret` `{text, base?}` | `Scenario` | `interpret` |
| POST | `/story` `{text, force}` | `StoryResult` `{scenario, run}` | `story.generate` – pár vět → celý dataset |
| POST | `/runs` `{scenario, force}` | `RunResult` | `pipeline.run` |
| GET | `/runs` | `RunMeta[]` | `list_runs` |
| GET | `/runs/{id}` | `{meta, scenario, checks}` | soubory runu |
| GET | `/schema` | `Record<string, SchemaTable>` | `TABLES` |
| GET | `/runs/{id}/tables` | `TableInfo[]` | dataset.sqlite |
| GET | `/runs/{id}/tables/{name}?limit&offset` | `Row[]` | dataset.sqlite (název ověřit proti TABLES) |
| GET | `/runs/{id}/decompose?by&freq` | `DecompRow[]` | `decompose` |
| GET | `/runs/{id}/investigate` | `Findings` | `investigate` |
| GET | `/runs/{id}/truth` | `GroundTruth` | `_truth/ground_truth.json` („Odhalit pravdu“) |
| GET | `/runs/{id}/counterfactual?by` | `CounterfactualRow[]` | `counterfactual_series` |
| GET | `/runs/{id}/compare/{other}` | `CompareResult` | `compare_runs` |
| DELETE | `/runs` | `{deleted, failed, freed_bytes}` | úklid všech běhů (slepé zůstanou); jen z localhostu, jinak `S2D_ALLOW_DELETE=1` |
| POST | `/runs/{id}/agent` | `AgentStatus` (202) | `agent.start` – AI agent naslepo na pozadí; jen z localhostu, jinak `S2D_ALLOW_AGENT=1`; průběh v `GET /runs/{id}/agent` (`status`) |
| GET | `/speech` | `SpeechStatus` | `speech.status` – jestli je zapnuté diktování (`python scripts/setup_speech.py`) |
| POST | `/transcribe` | `Transcript` | `speech.transcribe` – tělo = nahrávka (webm/mp4), přepis lokálním Whisperem, nic se neukládá |
| GET | `/runs/{id}/graph` | `DataGraph` | `data.graph.build_graph` – uzly a vazby s tržbami pro záložku Mapa |
| GET | `/runs/{id}/export.zip` | ZIP se všemi tabulkami jako CSV | `data.store.export_csv` |
| GET | `/runs/{id}/agent` | `AgentRun` | agent_log.jsonl, agent_answer.json, `score` (SHOULD) |
| GET | `/blind` | `BlindRun[]` | slepé runy z `runs/blind/*/meta.json`, `run_id` = `blind/<id>`, `has_answer` (SHOULD) |
| GET / POST | `/demo` | `DemoInfo` `{run_id, ready}` | ukázkový případ (vzor `supplier_delay`): GET vrátí jeho ID a jestli je vygenerovaný, POST ho zajistí přes `pipeline.run` (z cache hned) |
| GET | `/views` | `RoleInfo[]` | `data.views.role_list` – role (Obchod, Logistika, Zákaznická péče, Vedení) a jejich grafy |
| GET | `/runs/{id}/views/{role}` | `ChartResult[]` | `data.views.role_charts` – přednastavené grafy role i s daty (SQL nad dataset.sqlite) |
| POST | `/runs/{id}/chart` `{question}` | `ChartResult` | `llm.charts.chart_from_text` – graf z textu (AI píše SELECT, read-only, timeout); 503 bez LLM, 422 když selže |
| POST | `/runs/{id}/sweep` `{event_id, field, values, seeds}` | `SweepResult` | `data.experiments.sweep` – křivka dopadu v Labu: jedna páka v řadě hodnot, jen simulace (bez datasetu), dopad na tržby proti světu bez této události, `seeds>1` = pásmo p10–p90 |

Změna endpointu = změna `api/main.py` + `frontend/src/api/types.ts` + `client.ts` + této tabulky v jednom PR.
`RunResult.checks` → zelené „13/13 kontrol OK“. Body zlomu v grafech **vždy z `/investigate`**, nikdy z ground truth (kromě „Odhalit pravdu“).

## 8. Odpověď agenta / studenta (pro `evaluation/scoring.py`)

```json
{
  "primary_cause": {"type": "supplier_delay | competitor_price_war | demand_shift | price_change | none | other", "entity": "SUP03"},
  "start_date": "2026-03-02",
  "affected": {"categories": ["CAT02"], "regions": [], "stores": []},
  "impact_estimate_pct": 12.5,
  "evidence": [{"claim": "…", "sql": "SELECT …"}],
  "alternatives_rejected": [{"hypothesis": "marketing_campaign", "reason": "…"}],
  "confidence": 0.8
}
```
Váhy: typ 30 · entita 20 · načasování 15 (±7 dní plně, ±14 půl) · rozsah 20 (Jaccard) · důkazy 15 (SQL musí projít read-only a vrátit řádky).

## 9. Výkon

Demo scale (12 prodejen × 120 produktů × 180 dní): `simulate` < 1 s, celý `pipeline.run` včetně kontrafaktuálu a rozpadu na účtenky < 5 s. Re-run se stejným scénářem = cache (okamžitě).
