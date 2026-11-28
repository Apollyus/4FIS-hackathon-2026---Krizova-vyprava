# Story2Data – Krizová výprava (4FIS hackathon 2026)

**Generujeme firemní světy, ve kterých jde dokázat, co způsobilo co.**

Z textového příběhu („od března začne dodavatel dodávat pozdě…“) vyrobíme scénář, odsimulujeme
firmu den po dni a dostaneme propojený dataset (~15 tabulek + číselníky), ve kterém je příběh
vidět ve věcných a časových souvislostech. Pak ho z dat zpětně odhalíme – rozkladem tržeb a
detekcí bodu zlomu, nebo AI agentem přes MCP – a porovnáme s pravdou. Protože jde o simulaci,
známe i **kontrafaktuál**: jak by svět vypadal, kdyby se událost nestala.

Zadání FIS: [`docs/ZADANI_FIS.md`](docs/ZADANI_FIS.md) · Rozhodnutí a scope: [`docs/PLAN.md`](docs/PLAN.md) · Rozhraní: [`docs/CONTRACT.md`](docs/CONTRACT.md) · Demo: [`docs/DEMO.md`](docs/DEMO.md) · Libovolný obor: [`docs/WORLD.md`](docs/WORLD.md)

## Tým a role

| Kdo | Role | Vlastní | Zadání |
|---|---|---|---|
| **Michael Kříž** | Simulační engine | `story2data/engine/` | [`docs/tasks/01_michael_engine.md`](docs/tasks/01_michael_engine.md) |
| **Michal Kozumplík** | Data + LLM interpreter | `story2data/data/`, `story2data/llm/`, `data/` | [`docs/tasks/02_michal_data.md`](docs/tasks/02_michal_data.md) |
| **David Běna** | UI (React) + tenké REST API | `frontend/`, `story2data/api/` | [`docs/tasks/03_david_ui.md`](docs/tasks/03_david_ui.md) |
| **Vojta** | Analytika, ground truth, integrace, MCP, pitch | `story2data/analytics/`, `evaluation/`, `pipeline.py`, `mcp_server.py`, `scripts/`, `docs/` | [`docs/tasks/04_vojta_analytics.md`](docs/tasks/04_vojta_analytics.md) |

Kontraktní soubory (`scenario.py`, `types.py`, `schema.py`, `rng.py`, `engine/base.py`, `contracts/`) patří všem – mění se jen po dohodě (viz [`AGENTS.md`](AGENTS.md)).

## Architektura

```
Příběh (text) ─▶ LLM interpreter ─▶ Scenario JSON (editovatelný, validovaný)
                                        │
                     Baseline firmy ◀───┤ (kmenová data, ID SUP03/REG2…, deterministicky ze seedu)
                                        ▼
                 Simulační engine (den po dni, store×product, mechaniky mění jen drivery,
                                   následky počítají sdílená obchodní pravidla, common random numbers)
                    │                                  │
             běh se scénářem                    kontrafaktuál (stejný seed, bez "cause" eventů)
                    ▼                                  ▼
   dataset.sqlite (~15 tabulek)                _truth/ground_truth.json (skryté)
        │            │                                 │
  kontroly    analytika: rozklad tržeb                 │
 konzistence  + detekce zlomu + hypotézy ──────▶ porovnání s pravdou, kontrafaktuální dopad
              MCP server ─▶ AI agent naslepo ─▶ skóre vůči ground truth
```

## Rychlý start

Vše spouštět z kořene repa.

```bash
# backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # doplň API klíč (bez něj jede fallback na vzorové scénáře)
pytest -q                        # testy kontraktu – musí vždy projít
python scripts/run_scenario.py contracts/examples/supplier_delay.json   # po milníku M1
python scripts/story.py "Síť 20 prodejen v 5 regionech, data za rok 2025. Od května dodavatel mléčných výrobků dodává pozdě."
uvicorn story2data.api.main:app --reload --port 8000

# frontend (druhý terminál)
cd frontend && npm install
cp .env.example .env.local      # VITE_USE_MOCK=1 = jede bez backendu nad mock daty
npm run dev                      # http://localhost:5173 (/api se proxuje na :8000)

python -m story2data.mcp_server --run runs/<run_id>                     # SHOULD
```

### Diktování hlasem (nepovinné)

Ve Scénáři jde příběh nadiktovat. Přepis běží lokálně (Whisper přes faster-whisper), zvuk nikam neodchází.
Bez tohoto kroku aplikace funguje normálně, jen tlačítko „Diktovat“ napíše, jak diktování zapnout.

```bash
# macOS / Linux (ve venv: source .venv/bin/activate)
python scripts/setup_speech.py
```

```powershell
# Windows (PowerShell)
.venv\Scripts\python.exe scripts\setup_speech.py
```

Potom restartujte backend. Model `large-v3-turbo` (asi 1,6 GB) se uloží do `models/` (není v gitu).
S kartou NVIDIA se počítá na ní, jinak na procesoru; na Macu vždy na procesoru. Když je přepis pomalý:
`python scripts/setup_speech.py --model small` a do `.env` `S2D_STT_MODEL=small` (rychlejší, méně přesný).
V prohlížeči je potřeba povolit mikrofon (macOS: i v Nastavení systému → Soukromí a zabezpečení → Mikrofon).

## Struktura repa

```
story2data/
  scenario.py  types.py  schema.py  rng.py   ← KONTRAKT (hotové)
  engine/      simulate.py rules.py base.py mechanics/{supplier_delay,price_war,marketing_campaign}.py   (Michael)
  data/        baseline.py expand.py build.py validate.py store.py                                       (Michal)
  llm/         client.py interpreter.py                                                                  (Michal)
  analytics/   decomposition.py changepoint.py investigate.py counterfactual.py                          (Vojta)
  evaluation/  ground_truth.py scoring.py teaching_pack.py                                               (Vojta)
  analytics/compare.py                                                                                   (Vojta)
  pipeline.py  mcp_server.py  config.py                                                                  (Vojta)
  story.py     pár vět -> setup firmy + události -> pipeline (s LLM i bez)                              (Vojta)
  api/main.py  FastAPI – tenká vrstva nad kontraktem pro frontend                                        (David)
frontend/      React + Vite + TS: src/api (typy, klient), src/mocks, src/pages, src/components            (David)
contracts/examples/   vzorové scénáře (supplier_delay, price_war, no_event, combo)
data/          statická data (šablony textů stížností)                                                   (Michal)
scripts/       run_scenario.py make_blind_set.py                                                         (Vojta)
tests/         test_contract.py (+ vlastní testy každého modulu)
docs/          ZADANI_FIS, PLAN, CONTRACT, DEMO, tasks/
runs/          výstupy běhů (gitignored)
```

## Harmonogram (18 h, H0 = start)

| Čas | Milník | Co musí platit |
|---|---|---|
| H0–H1 | **M0 Setup** | všichni přečetli README + CONTRACT + svoje zadání, venv běží, `pytest` zelený |
| H1–H5 | **M1 Kostra end-to-end** | `run_scenario.py supplier_delay.json` vyrobí dataset.sqlite (bez šumu stačí), frontend ukáže graf tržeb z reálných dat přes API |
| H5–H10 | **M2 MUST hotovo (feature freeze MUST)** | obě mechaniky, kontrafaktuál, rozklad + detekce zlomu, 13 kontrol zelených, LLM interpreter, všechny 4 MUST obrazovky v Reactu |
| H10–H14 | **M3 SHOULD** | MCP + test naslepo, výukový balíček, faktury/NPS, obtížnost – vybrat 2–3, které fungují |
| H14–H18 | **M4 Demo** | žádné nové funkce; ladění, nacachované běhy, nácvik, záložní video |

Git: každý na vlastní větvi `<jmeno>/<feature>`, do `main` **jen přes Pull Request** (detail v `AGENTS.md` §3).

Spánek: střídat se po dvojicích (např. 2 lidi 01–04, 2 lidi 04–07), nikdy nespí oba lidé ze stejné dvojice závislostí (Michael+Michal).
