# Obecný svět – data z libovolného oboru

Maloobchodní simulace (`story2data/engine`, `scenario.py`) umí jednu firmu: síť prodejen se zásobami a účtenkami.
**Obecný svět** (`story2data/world/`) si datový model navrhuje sám podle popisu – posilovna, e-shop, autoservis,
knihovna, škola… V UI nemá vlastní režim: **Scénář → „Z pár vět“** je jedno pole pro všechno. Aplikace nejdřív
zavolá `POST /api/world/classify` (jednoznačné texty podle slov, sporné rozhodne LLM, bez LLM síť prodejen) a podle
oboru pustí buď hotový model sítě prodejen, nebo obecný svět (návrh modelu → data → rovnou stránka Data).
**Krok po kroku** pak upravuje to, co vzniklo naposledy (u jiného oboru datový model větou nebo v JSON).
Hotový svět se vybírá ve stejném výběru případu nahoře (skupina „Jiný obor“, v URL `?run=world:<run_id>`) a zobrazí se
na stejné stránce **Data** jako síť prodejen (kontroly, seznam tabulek s náhledem a CSV, diagram schématu; backend
`GET /api/world/runs/{id}/schema` a `layer` v `/tables` vrací tvar `/api/schema`) včetně Mapy. **Průzkum dat** je taky stejná stránka – viz Analytika níže. Dříve ukazoval průběh
v čase, vlastní SQL a odhalení pravdy; Lab a Agent fungují i pro svět (viz níže).
nabídne „Navrhnout vlastní datový model“.
V API je prefix `/api/world`, běhy žijí v `runs/world/`.

```
text ──LLM──> WorldSpec ──generate──> tabulky ──> dataset.sqlite + kontroly + ground truth
                 ▲  úprava větou / JSON editor          └── svět bez příčin (kontrafaktuál, stejná náhoda)
```

## WorldSpec (`story2data/world/spec.py`)

| Blok | Co to je | Příklad |
|---|---|---|
| **entity** | kmenová tabulka s pevným počtem řádků; volitelně platnost `active_from` / `active_to` (datumové sloupce) a `ref_weight_column` (jak často se řádek objevuje ve faktech) | pobočky s datem otevření, členové s registrací a zrušením |
| **fakta** | události v čase: `daily_rows`, nebo `per_table` + `per_row_daily_rate`; profily `weekday_profile` (7), `month_profile` (12), `hour_profile` (24 → sloupec `time`) | návštěvy, objednávky, platby |
| **podřízená fakta** | `parent_table` + `per_parent_mean`: řádky navázané na řádek rodiče, dědí datum a čas | položky objednávky, díly zakázky |
| **sloupce** | `ref`, `category`, `number`, `integer`, `bool`, `date`, `text` (jména, e-maily, města…), `copy` (atribut odkazované entity nebo rodiče), `end_time`, `formula` (`quantity * unit_price`); `cycle_values` = pevné hodnoty po řádcích u číselníků | |
| **efekty** | `rate` (násobí počet řádků), `value` (násobí číslo), `share` (nastaví podíl kategorie); `start`/`end`/`ramp_days`; podmínky `where` na sloupce, `weekday`/`month`/`hour` nebo `ref.atribut`; role `cause` / `background` / `decoy` | zdražení od září, letní útlum mimo jednu pobočku, no-show ráno 25 % |
| **data_issues** | `missing`, `typo` (popisné sloupce), `duplicate` (řádky entity s novým ID) | |

`WorldSpec.problems()` vrací české hlášky (nikdy nevyhodí výjimku) – posílají se LLM k opravě.

## Generování (`generate.py`)

1. Entity v pořadí podle odkazů, sloupce v pořadí (pozdější navazují na dřívější).
2. Fakta: horní mez `B_d = Π max(1, f_e(d))` přes **všechny** rate efekty → počet kandidátů ~ Poisson(základ × profily × B_d).
3. Kandidáti dostanou čas a sloupce (každý sloupec vlastní RNG stream pevné délky), value/share efekty hned po vzniku sloupce.
4. Přijetí s pravděpodobností `Π f_e(d, řádek) / B_d`, jen když odkazované entity v ten den platí a rodič byl přijat.

Kontrafaktuál se generuje se stejnou mezí `B_d` → stejní kandidáti, stejná náhoda; liší se jen tam, kde působí příčiny
(`tests/test_world.py::test_counterfactual_shares_randomness_until_cause`).

## Kontroly (`checks.py`, SQL nad datasetem)

1. primární klíče · 2. odkazy (vč. `copy` z odkazu a rodiče) · 3. fakta v období · 4. odkazy jen na platné záznamy ·
5. konec platnosti ≥ začátek · 6. časy HH:MM, konec ≥ začátek · 7. vzorce sedí · 8. podřízené záznamy mají datum/čas rodiče

## Převod textu (`interpret.py`)

Structured output má limity (≤ 24 nepovinných polí, ≤ 16 unionů), WorldSpec je mnohem bohatší – LLM proto vrací
`{"world_json": "<JSON>"}` a tvar hlídá pydantic + `problems()` (až 2 opravné pokusy). Prompt obsahuje popis bloků,
JSON schéma vygenerované z pydantic modelů a celý vzorový svět. Bez LLM se vybere nejbližší vzor (`contracts/worlds/*.json`).

## API (`api.py`)

| Metoda | Cesta | Co |
|---|---|---|
| GET | `/api/world/examples` | vzorové světy |
| POST | `/api/world/interpret` `{text}` | text → WorldSpec (LLM, ~1 min) |
| POST | `/api/world/edit` `{instruction, spec}` | úprava větou |
| POST | `/api/world/validate` `{spec}` | `{problems, expected_rows}` |
| POST / GET | `/api/world/runs` | vytvořit běh / seznam běhů |
| GET | `/api/world/runs/{id}` | `{meta, spec, checks}` |
| GET | `/api/world/runs/{id}/tables`, `/tables/{name}` | tabulky a řádky |
| GET | `/api/world/runs/{id}/weekly` | pozorovatelné týdenní počty faktů (celé týdny) |
| POST | `/api/world/runs/{id}/sql` `{query}` | read-only SQL (stejná ochrana jako agent) |
| GET | `/api/world/runs/{id}/truth` | efekty, kontrafaktuál, pokažená data, týdenní skutečnost vs. bez příčiny |
| GET | `/api/world/runs/{id}/export.zip` | CSV všech tabulek + popis modelu |

## Co obecný svět (zatím) neumí

- agregace mezi tabulkami (součet položek do hlavičky objednávky), fronty a kapacity s čekáním,
- efekty na entity v čase (např. „v září se ruší víc členství“ jde jen jako efekt na fakta),
- automatické vyšetřování a AI agenta nad obecným světem (SQL konzole a „Odhalit pravdu“ ano).

## Analytika ve tvaru sítě prodejen (`analytics.py`)

Frontend posílá běhy `world:<id>` na `/api/world/runs/<id>/…` se stejnými cestami a tvary jako u sítě prodejen
(`investigate`, `decompose`, `truth`, `counterfactual`, `graph`, `views`, `chart`, `names`, `labels`), takže Průzkum dat
(Závěr a důkazy, Týdenní graf, Rozklad, Stopy, Vyhodnotit analýzu, Vlastní pohled) i Mapa jsou stejné komponenty.
Popisky (co je metrika, skupiny, stopy, příčiny) dostávají přes `useNames(runId).labels` (`frontend/src/analysisLabels.ts`).

- **Metrika**: součet peněžního sloupce faktu (amount, price, total…), jinak počet řádků největší tabulky událostí.
- **Skupiny**: textové sloupce hlavního faktu s 2–30 hodnotami a kategoriální atributy velkých odkazovaných entit.
- **Normál**: řady se dělí běžnou úrovní oboru z modelu (profil dnů/měsíců × aktivní členové podle dat registrace/zrušení),
  aby se lednový boom nebo letní útlum nehlásil jako zlom. Skupina, která vznikla během období, začíná prvním nenulovým týdnem.
- **Zlomy**: `analytics.changepoint.detect` opakovaně (`detect_all`: po zlomu se hledá znovu proti nové úrovni).
- **Hypotézy**: jedna na místo/stopu se zlomem („Pokles: výpůjčky – Jih“), pevné váhy (síla, velikost, shoda se zlomem celku).
- Efekty (pravda) čte jen `truth` / `counterfactual` – test `test_world_analysis_does_not_read_effects`.

## Agent a Lab nad světem

- **Agent** (`world/agent.py`): stejná smyčka jako u sítě prodejen (`agent.start(…, mode=…)`), jen zadání podle oboru,
  nástroje nad tabulkami světa (`WorldAgentSession`) a obecná odpověď (`primary_cause.description`, `affected.groups`).
  Skóre (stejné části 30/20/15/20/15) proti efektům s rolí příčina. `POST/GET /api/world/runs/{id}/agent`.
- **Lab** (`components/WorldLab.tsx`): pokusy = úprava efektů (síla, od, do, role) -> nový běh -> porovnání
  (`GET /api/world/runs/{a}/compare/{b}`, stejný panel jako u sítě prodejen); křivka dopadu = jedna páka jednoho efektu
  (`POST /api/world/runs/{id}/sweep`, síla v % nebo začátek ve dnech, stejná náhoda přes společnou horní mez).
