# AGENTS.md – pravidla pro všechny AI agenty (a lidi) v tomto repu

Čteš tohle jako agent jednoho ze čtyř členů týmu. Na stejném repu paralelně pracují další tři agenti.
Máme ~18 hodin. Cílem je funkční demo pro porotu FIS, ne dokonalý software.

## 0. Než začneš

1. Přečti v tomto pořadí: `README.md` → `docs/PLAN.md` → `docs/CONTRACT.md` → své zadání v `docs/tasks/`.
2. Zeptej se svého člověka, za koho pracuješ (Michael / Michal / David / Vojta), pokud to není jasné.
3. Spusť `pytest -q`. Musí být zelený, než cokoli pushneš.

## 1. Vlastnictví souborů (nejdůležitější pravidlo)

| Cesta | Vlastník | Ostatní smí |
|---|---|---|
| `story2data/engine/**` (kromě `base.py`) | Michael | číst |
| `story2data/data/**`, `story2data/llm/**`, `data/**` | Michal | číst |
| `app/**` | David | číst |
| `story2data/analytics/**`, `story2data/evaluation/**`, `pipeline.py`, `mcp_server.py`, `config.py`, `scripts/**`, `docs/**` | Vojta | číst; navrhnout změnu |
| **KONTRAKT:** `scenario.py`, `types.py`, `schema.py`, `rng.py`, `engine/base.py`, `contracts/**`, `tests/test_contract.py` | všichni | měnit jen po dohodě (viz §2) |
| `tests/test_<modul>.py` | vlastník modulu | – |

**Needituj cizí soubory.** Když potřebuješ změnu v cizím modulu, napiš svému člověku přesně co a proč – on to předá vlastníkovi. Když potřebuješ data, která ještě neexistují, **mockuj je podle kontraktu u sebe** a nečekej.

## 2. Změna kontraktu

Kontrakt = tvary dat mezi moduly. Změna rozbije ostatní. Postup:
1. Navrhni změnu svému člověku (co, proč, koho se týká).
2. Ten ji odsouhlasí s dotčenými lidmi v týmovém chatu.
3. Jeden commit `contract: <popis>` mění kód kontraktu + `docs/CONTRACT.md` + `tests/test_contract.py` najednou.
4. Člověk dá vědět ostatním, ať pullnou.

Přidat **nový volitelný** sloupec / pole / stream je OK bez schůze (jen oznámit). Přejmenovat nebo odebrat – vždy dohoda.

## 3. Git

- Pracuj na větvi `<jmeno>/<feature>` (např. `michael/supplier-delay`), **mergeuj do `main` často** (každou 1–2 h, jakmile něco funguje). Malé PR / přímý merge po zeleném `pytest`. Nečekat na review, kromě změn kontraktu.
- Před pushem: `git pull --rebase origin main && pytest -q`.
- Commity: `engine: …`, `data: …`, `ui: …`, `analytics: …`, `contract: …`, `docs: …`.
- Nikdy necommituj `.env`, `runs/`, API klíče, velké soubory.
- `main` musí být vždy spustitelný (může obsahovat `NotImplementedError`, ale ne syntax error ani rozbitý import).

## 4. Technické zásady (platí pro všechny)

- Python 3.11+, numpy/pandas, typy (type hints), dataclasses/pydantic dle kontraktu.
- **Náhoda jen přes `story2data.rng.gen(seed, stream, *keys)`**, s pevným tvarem losovaných polí. Žádné `np.random.seed`, `random.random()` apod.
- **Analytika a MCP nikdy nečtou `runs/<id>/_truth/`.** Body zlomu se v UI kreslí z detekce, ne ze scénáře.
- Vektorizuj. Smyčka jen přes dny, ne přes prodejny/produkty/zákazníky. Demo běh < 5 s.
- Žádné nové těžké závislosti bez dohody (přidej do `requirements.txt` a oznam).
- Jednoduché > chytré. Když váháš, vyber řešení, které jde vysvětlit porotě jednou větou.
- Kód anglicky (identifikátory), komentáře a docstringy klidně česky, UI texty česky.

## 5. Jak pracovat se svým člověkem

- Začni krátkým plánem (3–6 kroků) podle svého zadání, nech ho potvrdit, pak jeď.
- Pracuj po malých krocích, každý krok ověř (test nebo spuštění), commitni.
- Když narazíš na nejasnost v kontraktu nebo závislost na jiném modulu, **nezastavuj se**: mockni, poznač `# TODO(závislost na X)` a řekni to svému člověku.
- Na konci každého bloku shrň: co funguje, co ne, co blokuje ostatní.
- Hlídej harmonogram v README. Po **M2 (H10)** už žádné nové MUST funkce, po **H14** žádné nové funkce vůbec.

## 6. Definice hotového (pro jakýkoli úkol)

- Funguje na vzorových scénářích `contracts/examples/*.json`.
- Má aspoň jeden test nebo spustitelnou ukázku.
- `pytest -q` zelený, mergnuto do `main`, člověk to oznámil týmu.
