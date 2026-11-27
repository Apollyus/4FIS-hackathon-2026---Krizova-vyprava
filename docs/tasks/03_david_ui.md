# Zadání: David Běna – UI (Streamlit)

> Pro tebe i tvého agenta. Nejdřív přečti `AGENTS.md`, `docs/PLAN.md`, `docs/CONTRACT.md` (hlavně §7) a `docs/DEMO.md`.

## Tvoje role

Porota uvidí jen to, co postavíš ty. UI musí demo z `docs/DEMO.md` provést **plynule, srozumitelně a bez pádu**. Vizuální jednoduchost > množství funkcí.

**Vlastníš:** `app/` (`Home.py`, `pages/*.py`, `mock.py`, případně `app/components/`).
**Voláš jen veřejné API z CONTRACT §7.** Nic neimportuješ z `engine/` ani nečteš `_truth/` (kromě `counterfactual_series` a tlačítka „Odhalit pravdu“).

## Hned od H0: mock data

Než bude pipeline (M1 ~H5), pracuj nad `app/mock.py`: funkce se **stejnými signaturami a tvary** jako `decompose`, `investigate`, `counterfactual_series`, `run` (vrací falešný RunResult s checks) a malý SQLite s pár tabulkami. Přepínač v sidebaru „Mock / Reálná data“. Až pipeline poběží, přepneš a mock zůstane jako záloha pro demo.

## Stránky

Sdílený stav: `st.session_state["scenario"]`, `["run_id"]`, `["compare_run_id"]`. Sidebar: výběr existujícího runu (`list_runs()`), přepínač mock.

### 1. Scénář (`pages/1_Scenar.py`) – MUST
- Textové pole + tlačítka vzorových příběhů (dodavatel / cenová válka / nic se nestalo / kombinace).
- „Interpretovat“ → `interpret(text, build_baseline(base))` → zobraz **status** (supported zeleně / partial oranžově s výpisem `unsupported_parts` / unsupported červeně).
- Editovatelný formulář: firma (počty), období, obtížnost, seed; seznam událostí (typ, entita – selectbox z baseline, start, náběh, trvání, síla, role cause/decoy). Přidat/odebrat událost.
- **Časová osa událostí** (plotly timeline: pruh na každou událost, decoy šedě).
- „Generovat“ → `run(scenario)` se spinnerem → uložit `run_id` → odkaz na Data/Vyšetřování. Ukázat časy z `meta`.

### 2. Data (`pages/2_Data.py`) – MUST
- Nahoře velký badge **„13/13 kontrol konzistence OK“** + rozbalovací seznam kontrol s detailem.
- **ER diagram** z `schema.TABLES` přes `st.graphviz_chart` (vestavěné, bez internetu): uzly = tabulky, barva podle vrstvy (číselník / kmenová / události / odvozené), hrany = FK. Legenda vrstev.
- Seznam tabulek: počet řádků, vrstva, popis. Klik → náhled (`st.dataframe`, filtr podle data/prodejny), stažení CSV.

### 3. Vyšetřování (`pages/3_Vysetrovani.py`) – MUST, nejdůležitější obrazovka
- Nahoře: tržby v čase (týdně) + **body zlomu z `investigate()`** (svislá čára + popisek „detekováno: 2026-03-09, −14 %“).
- Rozklad: 3 malé grafy pod sebou se sdílenou osou – návštěvnost, konverze, průměrný košík. Výběr členění: celkem / region / kategorie / prodejna (`decompose(conn, by=…)`). Zvýraznit skupiny se zlomem.
- „Mechanismus“: grafy z `Findings.mechanisms` (dostupnost zásob, zpoždění dodávek po dodavateli, index cen konkurence, kampaně jako vyznačené období, stížnosti po důvodech).
- **Hypotézy**: karty s příčinou, důkazy pro / proti, skóre.
- Tlačítko **„Odhalit pravdu“** (až nakonec): ground truth události vs. detekce (sedí / nesedí, rozdíl dní) + kontrafaktuální graf (skutečnost vs. svět bez události, vyplněná mezera) s větou „Ve světě, který jsme vytvořili, způsobila událost pokles o X %.“

### 4. Lab (`pages/4_Lab.py`) – MUST
- Vyber parametr existující události (např. `max_delay_days` 6 → 2) → „Spustit znovu“ → druhý run.
- Srovnání A vs. B: tabulka klíčových metrik (tržby, dny bez zásob, stížnosti, konverze) s rozdílem; překryv tržeb A/B v jednom grafu.
- Kontrafaktuál obou běhů. Krátké vysvětlení: „stejná náhoda v obou bězích → rozdíl je jen efekt změny“.

### 5. Agent (`pages/5_Agent.py`) – SHOULD (po M2)
- Načte `runs/blind/*/agent_log.jsonl` a `agent_answer.json`: log volání toolů (SQL), závěr agenta, skóre a breakdown (`score()`), správná odpověď po odkrytí. Tabulka 4 scénářů naslepo.

## Vzhled

- Jedno barevné schéma: zasažené/klíčové = jedna akcentová barva, zbytek šedě. Decoy (kampaň) vždy šedě vyšrafovaně.
- Česky, krátké popisky, žádné technické termíny bez vysvětlení (kontrafaktuál = „svět bez události“).
- `st.cache_data` na načítání z SQLite, ať přepínání neblikne.
- Žádný pád: vše obalit chybovou hláškou + fallback na mock.

## Akceptační kritéria

- [ ] Celé demo z `docs/DEMO.md` jde proklikat na reálných datech bez chyby
- [ ] Body zlomu v grafech pochází z `investigate()`, ne ze scénáře
- [ ] Přepínání stránek / členění < 1 s (cache)
- [ ] Bez API klíče stránka Scénář nabídne vzorový scénář místo pádu

## Postup

1. **H0–H1:** `mock.py`, kostra 4 stránek, sidebar, session_state.
2. **H1–H5:** Scénář (formulář + timeline) a Vyšetřování nad mockem. → na M1 přepnout na reálná data.
3. **H5–H8:** Data (ER, kontroly, náhledy), Lab.
4. **H8–H10:** Odhalit pravdu + kontrafaktuál, doladit vzhled. → **M2**
5. **H10–H14:** Agent stránka, leštění podle zkoušky dema s Vojtou.
6. **H14+:** jen opravy a nácvik.
