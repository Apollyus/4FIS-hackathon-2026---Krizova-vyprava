# Zadání: David Běna – Frontend (React) + REST API

> Pro tebe i tvého agenta. Nejdřív přečti `AGENTS.md`, `docs/PLAN.md`, `docs/CONTRACT.md` (hlavně §7) a `docs/DEMO.md`.

## Tvoje role

Porota uvidí jen to, co postavíš ty. Aplikace musí demo z `docs/DEMO.md` provést **plynule, srozumitelně a bez pádu**. Vizuální jednoduchost > množství funkcí.

**Vlastníš:** `frontend/` (React + Vite + TypeScript) a `story2data/api/main.py` (FastAPI – tenká vrstva).
**API nesmí obsahovat logiku.** Jen zavolá funkci z CONTRACT §7a a převede výsledek na JSON (`to_json` helper už je připravený). Výpočty patří Vojtovi (analytics) nebo Michalovi (data). Když ti něco chybí, řekni jim.

## Stack (už nainstalovaný ve `frontend/package.json`, build prochází)

React 19 · TypeScript (strict) · **Mantine** (komponenty: AppShell, Card, Table, Badge, Stepper, forms) · **TanStack Query** (načítání a cache) · React Router · **Recharts** (grafy) · **React Flow** `@xyflow/react` (ER diagram).
Kostra je hotová: `App.tsx` (layout + navigace), `api/types.ts` (typy kontraktu), `api/client.ts` (všechna volání), `mocks/index.ts`, 5 stránek v `pages/`.

```bash
cd frontend && npm install && cp .env.example .env.local && npm run dev
uvicorn story2data.api.main:app --reload --port 8000     # z kořene repa, druhý terminál
```

## Hned od H0: mock data

Backend nebude mít data dřív než na M1 (~H5). Do té doby `VITE_USE_MOCK=1` a naplň `src/mocks/` věrohodnými daty **přesně podle `api/types.ts`**: 26 týdnů tržeb s poklesem od března, rozklad (návštěvnost drží, konverze padá u 2 kategorií), pár bodů zlomu, 2–3 hypotézy, 13 kontrol, schéma (můžeš vzít `GET /api/schema`, to už funguje). Po M1 ulož skutečné JSON odpovědi backendu do `src/mocks/*.json` – mock pak zůstane jako **záloha pro demo** bez backendu.

## REST API (`story2data/api/main.py`)

Endpointy jsou nadefinované se signaturami (CONTRACT §7b). `GET /api/examples` a `GET /api/schema` už fungují. Postupně je zapojuj, jak ostatní dodávají funkce:
- `/runs*`, `/interpret`, `/baseline` – jakmile Vojta / Michal mají `pipeline.run`, `interpret`, `build_baseline`
- `/decompose`, `/investigate`, `/counterfactual`, `/compare` – Vojtova analytika
- `/tables/{name}`: **název tabulky ověřit proti `TABLES`** (jinak SQL injection), `LIMIT`/`OFFSET`
- chyby → `HTTPException` se srozumitelnou hláškou (frontend ji ukáže)
- test: `tests/test_api.py` přes `fastapi.testclient.TestClient` aspoň na `/examples`, `/schema`, `/runs` (po M1)

## Obrazovky

Sdílený stav: vybraný `run_id` (a `compareRunId`) – React context nebo URL parametr (`/investigation?run=…`), ať jde odkaz poslat. Header: výběr runu (`api.listRuns`).

### 1. Scénář (`ScenarioPage`) – MUST
- Textové pole + tlačítka vzorových příběhů (`api.examples`): dodavatel / cenová válka / nic se nestalo / kombinace.
- „Interpretovat“ → `api.interpret` → **status**: supported zeleně, partial oranžově s výpisem `unsupported_parts`, unsupported červeně.
- Editovatelný formulář: firma, období, obtížnost, seed; seznam událostí (typ, entita – Select z `api.baseline`, start, náběh, trvání, síla, role cause/decoy), přidat/odebrat.
- **Časová osa událostí** (Recharts horizontální pruhy nebo vlastní SVG; decoy šedě).
- „Generovat“ → `api.createRun` (loader) → přesměrovat na Data. Ukázat časy běhu.

### 2. Data (`DataPage`) – MUST
- Velký badge **„13/13 kontrol konzistence OK“** + rozbalovací seznam (Mantine Accordion) s detailem.
- **ER diagram** v React Flow z `api.schema`: uzel = tabulka (název + sloupce, PK tučně), hrany = FK. Rozložení jednoduše **po sloupcích podle vrstvy** (číselníky | kmenová | události | odvozené) – žádný auto-layout engine. Barva podle vrstvy + legenda. Klik na uzel = náhled tabulky.
- Seznam tabulek (počet řádků, vrstva) → náhled `api.tableRows` (stránkování), stažení CSV.

### 3. Vyšetřování (`InvestigationPage`) – MUST, nejdůležitější obrazovka
- Nahoře tržby po týdnech (Recharts LineChart) + **body zlomu z `api.investigate`** (`ReferenceLine` s popiskem „detekováno 9. 3., −14 %“).
- Rozklad: 3 malé grafy pod sebou se sdílenou osou X – návštěvnost, konverze, průměrný košík. Přepínač členění celkem / region / kategorie / prodejna (`api.decompose(id, by)`), skupiny se zlomem zvýrazněné, ostatní šedě.
- Mechanismus: grafy z `Findings.series` (dostupnost zásob, zpoždění dodávek po dodavateli, index cen konkurence, stížnosti po důvodech; kampaň jako `ReferenceArea` šedě).
- **Hypotézy**: karty (příčina, důkazy pro / proti, skóre).
- Tlačítko **„Odhalit pravdu“** (až nakonec): `api.truth` – ground truth vs. detekce (sedí / rozdíl dní) + kontrafaktuální graf `api.counterfactual` (skutečnost vs. svět bez události, vyplněná mezera) s větou „Ve světě, který jsme vytvořili, způsobila událost pokles o X %.“

### 4. Lab (`LabPage`) – MUST
- Parametr existující události (např. `max_delay_days` 6 → 2) → „Spustit znovu“ → nový run (`api.createRun`).
- `api.compare(a, b)`: tabulka metrik s rozdílem + překryv tržeb A/B v jednom grafu. Kontrafaktuál obou běhů.
- Jedna věta vysvětlení: „Stejná náhoda v obou bězích → rozdíl je jen efekt změny.“

### 5. Agent (`AgentPage`) – SHOULD (po M2)
- `api.agent(id)` pro runy `blind/B1..B4`: log volání (SQL), závěr agenta, skóre + breakdown, správná odpověď po odkrytí. Tabulka 4 scénářů.

## Vzhled

- Jedna akcentová barva pro „zasažené / důležité“, zbytek šedě; decoy vždy šedě.
- Česky, krátké popisky, „kontrafaktuál“ = „svět bez události“.
- TanStack Query cache → přepínání bez blikání. Loader + chybová hláška všude, nikdy bílá obrazovka.

## Akceptační kritéria

- [ ] Celé demo z `docs/DEMO.md` jde proklikat na reálných datech bez chyby
- [ ] S `VITE_USE_MOCK=1` jde celé demo proklikat i bez backendu (záloha)
- [ ] Body zlomu v grafech pochází z `/investigate`, ne ze scénáře
- [ ] `npm run build` prochází, API nemá logiku (jen volání kontraktu)

## Postup

1. **H0–H1:** `npm install`, projít kostru, mock data pro Vyšetřování a Data.
2. **H1–H5:** Vyšetřování a Scénář nad mockem; v API zapojit `/runs`, `/runs/{id}`, `/tables`. Na M1 přepnout na reálná data.
3. **H5–H8:** Data (ER, kontroly, náhledy), Lab, zbytek API (`/decompose`, `/investigate`, `/compare`).
4. **H8–H10:** Odhalit pravdu + kontrafaktuál, vzhled → **M2**.
5. **H10–H14:** Agent stránka, uložit reálné odpovědi do mocků, leštění podle zkoušky dema s Vojtou.
6. **H14+:** jen opravy a nácvik.
