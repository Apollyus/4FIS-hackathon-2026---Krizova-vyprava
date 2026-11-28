"""REST API pro React frontend.  Vlastník: David (tenká vrstva, žádná logika!).

Spuštění:  uvicorn story2data.api.main:app --reload --port 8000
Frontend (Vite) proxuje /api -> :8000. Endpointy a tvary JSON: docs/CONTRACT.md §7
a frontend/src/api/types.ts – obojí měnit spolu.

Zásady: endpoint jen zavolá funkci z kontraktu a převede výsledek na JSON (helpers níže).
Žádné výpočty tady – patří do analytics/ (Vojta) nebo data/ (Michal).
/truth a /counterfactual jsou jediné endpointy, které čtou _truth/ (tlačítko "Odhalit pravdu").
"""
from __future__ import annotations

import dataclasses
import json
import os
import shutil
import sqlite3
import tempfile
import threading
import zipfile
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel

from story2data import config
from story2data.scenario import Scenario
from story2data.schema import TABLES

app = FastAPI(title="Story2Data API")

# obecný svět z libovolného oboru (samostatný router, viz story2data/world/)
from story2data.world.api import router as world_router  # noqa: E402

app.include_router(world_router)


# ---------- helpers ----------
def to_json(obj: Any) -> Any:
    if isinstance(obj, pd.DataFrame):
        return json.loads(obj.to_json(orient="records", date_format="iso"))
    if dataclasses.is_dataclass(obj):
        return {k: to_json(v) for k, v in dataclasses.asdict(obj).items()}
    if isinstance(obj, BaseModel):
        return obj.model_dump(mode="json")
    if isinstance(obj, (list, tuple)):
        return [to_json(x) for x in obj]
    if isinstance(obj, dict):
        return {k: to_json(v) for k, v in obj.items()}
    return obj


def run_dir(run_id: str) -> Path:
    root = config.RUNS_DIR.resolve()
    d = (root / run_id).resolve()
    if root not in d.parents or d == root:
        raise HTTPException(400, "Neplatné ID běhu")
    if not (d / "meta.json").exists():
        raise HTTPException(404, f"run {run_id} neexistuje")
    return d


def unavailable(exc: NotImplementedError) -> HTTPException:
    return HTTPException(503, f"Závislá funkce zatím není dostupná: {exc}")


def read_json(path: Path, description: str) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise HTTPException(404, f"{description} nebyl nalezen") from exc
    except (json.JSONDecodeError, OSError) as exc:
        raise HTTPException(500, f"{description} nelze načíst") from exc


def dataset(run_id: str) -> sqlite3.Connection:
    from story2data.data.store import open_dataset

    try:
        connection = open_dataset(run_dir(run_id), read_only=True)
        connection.row_factory = sqlite3.Row
        return connection
    except FileNotFoundError as exc:
        raise HTTPException(404, f"Dataset běhu {run_id} nebyl nalezen") from exc
    except sqlite3.Error as exc:
        raise HTTPException(500, f"Dataset běhu {run_id} nelze otevřít") from exc
    except NotImplementedError as exc:
        raise unavailable(exc) from exc


_export_lock = threading.Lock()          # export a mazání běhů se nesmí potkat


class InterpretIn(BaseModel):
    text: str
    base: Scenario | None = None


class RunIn(BaseModel):
    scenario: Scenario
    force: bool = False


# ---------- scénář ----------
@app.get("/api/examples")
def examples() -> list[dict]:
    return [Scenario.load(str(p)).model_dump(mode="json") for p in sorted(config.EXAMPLES_DIR.glob("*.json"))]


# ---------- ukázkový případ (úvod: „Prohlédnout ukázku“) ----------
DEMO_EXAMPLE = "supplier_delay"     # pevný vzor: zpoždění dodavatele + reklamní kampaň jako falešná stopa


def _demo_scenario() -> Scenario:
    return Scenario.load(str(config.EXAMPLES_DIR / f"{DEMO_EXAMPLE}.json"))


@app.get("/api/demo")
def demo_info() -> dict:
    """ID ukázkového případu a jestli už je vygenerovaný (UI podle toho označí „Ukázka“)."""
    run_id = _demo_scenario().run_id()
    return {"run_id": run_id, "ready": (config.RUNS_DIR / run_id / "meta.json").exists()}


@app.post("/api/demo")
def demo_open() -> dict:
    """Zajistí ukázkový případ (z cache okamžitě, jinak ho jednou vygeneruje) a vrátí jeho ID."""
    from story2data.pipeline import run

    try:
        result = run(_demo_scenario())
    except NotImplementedError as exc:
        raise unavailable(exc) from exc
    return {"run_id": result.run_id, "ready": True}


# ---------- diktování ----------
@app.get("/api/speech")
def speech_status() -> dict:
    """Jestli jde diktovat (je nainstalovaná knihovna a stažený model)."""
    from story2data import speech

    return speech.status()


@app.post("/api/transcribe")
async def transcribe_audio(request: Request) -> dict:
    """Tělo požadavku = nahrávka z prohlížeče (webm/mp4/…). Přepíše se lokálně, neukládá se."""
    from story2data import speech

    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > speech.MAX_AUDIO_BYTES:
        raise HTTPException(413, "Nahrávka je moc velká.")
    audio = await request.body()
    try:
        return await run_in_threadpool(speech.transcribe, audio)    # výpočet nesmí blokovat zbytek API
    except speech.SpeechUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except speech.BadAudio as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/baseline")
def baseline(scenario: Scenario) -> dict:
    """-> BaselineSummary (regions, categories, suppliers s category_ids, stores) pro selectboxy v UI."""
    from story2data.data.baseline import build_baseline

    try:
        value = build_baseline(scenario)
        products = value.products
        supplier_categories = products.groupby("supplier_id")["category_id"].apply(lambda items: sorted(set(items))).to_dict()
        return to_json({
            "regions": value.regions[["region_id", "name"]],
            "categories": value.categories[["category_id", "name", "price_sensitivity"]],
            "suppliers": [{"supplier_id": row.supplier_id, "name": row.name,
                           "category_ids": supplier_categories.get(row.supplier_id, [])}
                          for row in value.suppliers.itertuples()],
            "stores": value.stores[["store_id", "name", "region_id"]],
        })
    except NotImplementedError as exc:
        raise unavailable(exc) from exc


@app.post("/api/interpret")
def interpret(body: InterpretIn) -> dict:
    """Text -> scénář, stejnou cestou jako /api/story (firma a období z textu, pak události).
    `base` = aktuální nastavení ve formuláři; text ho přepíše jen tam, kde něco uvádí."""
    from story2data.story import scenario_from_story

    # bez base stejné výchozí nastavení jako /api/story a /api/scenario/from-text (ne první vzor = combo, seed 7)
    base = (body.base or Scenario(scenario_id="pribeh")).model_copy(update={"scenario_id": "pribeh"})
    try:
        return to_json(scenario_from_story(body.text, base))
    except NotImplementedError as exc:
        raise unavailable(exc) from exc
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, f"Scénář se nepodařilo interpretovat: {exc}") from exc


class ScenarioTextIn(BaseModel):
    text: str
    base: Scenario | None = None


class ScenarioEditIn(BaseModel):
    instruction: str
    scenario: Scenario


@app.post("/api/scenario/from-text")
def scenario_from_text(body: ScenarioTextIn) -> dict:
    """Krok po kroku: pár vět -> celý scénář (firma, období, obtížnost i události), nic nespouští."""
    from story2data.story import scenario_from_story

    try:
        # vlastní text = vlastní příběh, i když formulář vyšel ze vzoru (jinak by běh nesl jméno vzoru)
        base = body.base.model_copy(update={"scenario_id": "pribeh"}) if body.base else None
        return to_json(scenario_from_story(body.text, base))
    except NotImplementedError as exc:
        raise unavailable(exc) from exc
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, f"Scénář se nepodařilo interpretovat: {exc}") from exc


@app.post("/api/scenario/edit")
def scenario_edit(body: ScenarioEditIn) -> dict:
    """Krok po kroku: současný scénář + věta, co změnit -> nový scénář (co věta nezmíní, zůstane)."""
    from story2data.story import edit_scenario

    if not body.instruction.strip():
        raise HTTPException(422, "Napište, co se má změnit.")
    try:
        edited = edit_scenario(body.instruction, body.scenario)
        return to_json(edited.model_copy(update={"scenario_id": "pribeh"}))   # upravený vzor už není vzor
    except NotImplementedError as exc:
        raise unavailable(exc) from exc
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, f"Úpravu se nepodařilo provést: {exc}") from exc


class StoryIn(BaseModel):
    text: str
    force: bool = False


@app.post("/api/story")
def story(body: StoryIn) -> dict:
    """Pár vět -> celý dataset. Logika je ve story2data.story.generate (setup firmy + události + pipeline)."""
    from story2data.story import generate

    try:
        scenario, result = generate(body.text, force=body.force)
    except NotImplementedError as exc:
        raise unavailable(exc) from exc
    except ValueError as exc:                          # nepodporovaný příběh / nevalidní výstup LLM
        raise HTTPException(422, str(exc)) from exc
    r = to_json(result)
    return {"scenario": to_json(scenario),
            "run": {"run_id": r["run_id"], "checks": r["checks"], "timings": r["timings"]}}


# ---------- běhy ----------
@app.post("/api/runs")
def create_run(body: RunIn) -> dict:
    from story2data.pipeline import run

    try:
        result = to_json(run(body.scenario, force=body.force))
        return {"run_id": result["run_id"], "checks": result["checks"], "timings": result["timings"]}
    except NotImplementedError as exc:
        raise unavailable(exc) from exc
    except ValueError as exc:                  # scénář nejde nasimulovat (např. region bez prodejen): 422, ne 500
        raise HTTPException(422, f"Scénář nejde nasimulovat: {exc}") from exc


@app.get("/api/blind")
def blind_runs() -> list[dict]:
    """Slepé runy pro test agenta (scripts/make_blind_set.py -> runs/blind/). run_id = "blind/<id>"."""
    out = []
    for meta_path in sorted((config.RUNS_DIR / "blind").glob("*/meta.json")):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        meta["run_id"] = f"blind/{meta_path.parent.name}"
        meta["has_answer"] = (meta_path.parent / "agent_answer.json").exists()
        from story2data.pipeline import with_version
        out.append(with_version(meta))                    # i slepé běhy můžou být ze starší verze generátoru
    return sorted(out, key=lambda m: m.get("scenario_id", ""))


@app.get("/api/runs")
def list_runs() -> list[dict]:
    from story2data.pipeline import list_runs as list_pipeline_runs

    try:
        return to_json(list_pipeline_runs())
    except NotImplementedError as exc:
        raise unavailable(exc) from exc


@app.get("/api/runs/{run_id}")
def get_run(run_id: str) -> dict:
    directory = run_dir(run_id)
    from story2data.pipeline import with_version

    meta = with_version(read_json(directory / "meta.json", "Metadata běhu"))   # + data_version, outdated
    scenario = read_json(directory / "scenario.json", "Scénář běhu")
    checks = read_json(directory / "checks.json", "Kontroly běhu")
    # stejný svět mohl vzniknout z víc zadání (cache podle run_id): historie, scenario.json má poslední
    history = directory / "interpretations.json"
    interpretations = json.loads(history.read_text(encoding="utf-8")) if history.exists() else [scenario.get("interpretation", {})]
    return {"meta": meta, "scenario": scenario, "checks": checks, "interpretations": interpretations}


# ---------- grafy na míru (přednastavené pohledy podle role + graf z textu přes AI) ----------
class ChartIn(BaseModel):
    question: str


@app.get("/api/views")
def views() -> list[dict]:
    from story2data.data.views import role_list

    return role_list()


@app.get("/api/runs/{run_id}/views/{role}")
def role_views(run_id: str, role: str) -> list[dict]:
    from story2data.data.views import ROLES, role_charts

    if role not in ROLES:
        raise HTTPException(404, f"Neznámá role: {role}")
    connection = dataset(run_id)
    try:
        return to_json(role_charts(connection, role))
    finally:
        connection.close()


class SweepIn(BaseModel):
    event_id: str
    field: str                     # parametr události (max_delay_days…) nebo start_day / ramp_days / duration_days
    values: list[float]
    seeds: int = 1                 # >1 = opakování s jinou náhodou (pásmo nejistoty)


@app.post("/api/runs/{run_id}/sweep")
def sweep(run_id: str, body: SweepIn) -> dict:
    """Křivka dopadu v Labu: jedna páka v řadě hodnot, jen simulace (bez datasetu)."""
    from story2data.data.experiments import sweep as run_sweep

    scenario = Scenario.model_validate(read_json(run_dir(run_id) / "scenario.json", "Scénář běhu"))
    try:
        return to_json(run_sweep(scenario, body.event_id, body.field, body.values, body.seeds))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/runs/{run_id}/chart")
def ai_chart(run_id: str, body: ChartIn) -> dict:
    from story2data.llm.charts import ChartError, chart_from_text
    from story2data.llm.client import LLMUnavailable

    if not body.question.strip():
        raise HTTPException(422, "Napište, jaký graf chcete vidět.")
    connection = dataset(run_id)
    try:
        return to_json(chart_from_text(body.question, connection))
    except LLMUnavailable as exc:
        raise HTTPException(503, f"AI teď není dostupná ({exc}). Použijte přednastavené pohledy.") from exc
    except ChartError as exc:
        raise HTTPException(422, str(exc)) from exc
    finally:
        connection.close()


def _may_delete(request: Request) -> bool:
    """API nemá přihlášení: mazat smí jen tentýž počítač, jinde se to musí výslovně povolit."""
    host = request.client.host if request.client else ""
    return host in {"127.0.0.1", "::1"} or os.getenv("S2D_ALLOW_DELETE") == "1"


@app.delete("/api/runs")
def delete_runs(request: Request) -> dict:
    """Úklid: smaže všechny hotové běhy ze seznamu. Slepé runy (runs/blind) a rozdělané běhy zůstanou."""
    if not _may_delete(request):
        raise HTTPException(403, "Mazání je na tomto serveru vypnuté. Správce ho povolí proměnnou S2D_ALLOW_DELETE=1.")
    deleted, failed, freed = 0, [], 0
    with _export_lock:                       # nemazat pod rukama běžícímu exportu
        for meta_path in list(config.RUNS_DIR.glob("*/meta.json")):
            directory = meta_path.parent
            if directory.name.startswith(".") or directory.name == "blind":
                continue
            trash = directory.with_name(f".{directory.name}.trash")
            try:
                shutil.rmtree(trash, ignore_errors=True)
                size = sum(f.stat().st_size for f in directory.rglob("*") if f.is_file())
                # nejdřív přejmenovat: otevřený soubor (Windows) to zastaví dřív, než se cokoli smaže
                directory.rename(trash)
                shutil.rmtree(trash)
                deleted += 1
                freed += size
            except OSError:
                failed.append(directory.name)
    return {"deleted": deleted, "failed": sorted(failed), "freed_bytes": freed}


# ---------- data ----------
@app.get("/api/schema")
def schema() -> dict:
    return TABLES


@app.get("/api/runs/{run_id}/tables")
def tables(run_id: str) -> list[dict]:
    connection = dataset(run_id)
    try:
        result = []
        for name, spec in TABLES.items():
            exists = connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
            if exists:
                count = connection.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
                result.append({"name": name, "layer": spec["layer"], "rows": count})
        return result
    except sqlite3.Error as exc:
        raise HTTPException(500, f"Tabulky datasetu nelze načíst: {exc}") from exc
    finally:
        connection.close()


@app.get("/api/runs/{run_id}/tables/{name}")
def table_rows(run_id: str, name: str, limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0)) -> list[dict]:
    if name not in TABLES:
        raise HTTPException(404, f"Neznámá tabulka: {name}")
    connection = dataset(run_id)
    try:
        exists = connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
        if not exists:
            raise HTTPException(404, f"Tabulka {name} v tomto běhu neexistuje")
        cursor = connection.execute(f'SELECT * FROM "{name}" LIMIT ? OFFSET ?', (limit, offset))
        return [dict(row) for row in cursor.fetchall()]
    except sqlite3.Error as exc:
        raise HTTPException(500, f"Řádky tabulky nelze načíst: {exc}") from exc
    finally:
        connection.close()


# Pozor na zdroje: export_csv načte každou tabulku celou do paměti (účtenky a jejich položky mají miliony
# řádků) a hotový ZIP zůstává ve složce běhu, dokud se běh nesmaže. Na slabším serveru před veřejným
# provozem ověřit paměť a místo na disku.
@app.get("/api/runs/{run_id}/export.zip")
def export_zip(run_id: str) -> FileResponse:
    """Všechny tabulky datasetu jako CSV v jednom ZIPu. Hotový ZIP se uloží do složky běhu."""
    from story2data.data.store import export_csv

    directory = run_dir(run_id)
    if not (directory / "dataset.sqlite").exists():
        raise HTTPException(404, f"Dataset běhu {run_id} nebyl nalezen")
    target = directory / "dataset_csv.zip"
    with _export_lock:                       # dva souběžné exporty by si přepisovaly soubory
        if not target.exists():
            partial = target.with_suffix(".part")
            try:
                with tempfile.TemporaryDirectory(dir=directory) as tmp, zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
                    # export_csv píše do <složka>/dataset_csv – dočasná složka nenechá v běhu stovky MB navíc
                    os.link(directory / "dataset.sqlite", Path(tmp) / "dataset.sqlite")
                    for table in sorted(export_csv(Path(tmp)).glob("*.csv")):
                        archive.write(table, table.name)
                partial.replace(target)
            except (OSError, sqlite3.Error) as exc:
                partial.unlink(missing_ok=True)
                raise HTTPException(500, f"Export do CSV se nepodařil: {exc}") from exc
    return FileResponse(target, media_type="application/zip", filename=f"{run_id}-csv.zip")


@app.get("/api/runs/{run_id}/graph")
def data_graph(run_id: str) -> dict:
    """Uzly a vazby pro záložku Mapa (regiony, prodejny, kategorie, produkty, dodavatelé s tržbami)."""
    from story2data.data.graph import build_graph

    connection = dataset(run_id)
    try:
        return build_graph(connection)
    except sqlite3.Error as exc:
        raise HTTPException(500, f"Mapu dat nelze sestavit: {exc}") from exc
    finally:
        connection.close()


# ---------- analytika ----------
@app.get("/api/runs/{run_id}/decompose")
def decompose(run_id: str, by: str = "total", freq: str = "W") -> list[dict]:
    if by not in {"total", "region", "store", "category", "region_category"} or freq not in {"D", "W"}:
        raise HTTPException(422, "Neplatné členění nebo frekvence rozkladu")
    from story2data.analytics.decomposition import decompose as decompose_data

    connection = dataset(run_id)
    try:
        return to_json(decompose_data(connection, by=by, freq=freq))
    except NotImplementedError as exc:
        raise unavailable(exc) from exc
    finally:
        connection.close()


@app.get("/api/runs/{run_id}/investigate")
def investigate(run_id: str) -> dict:
    from story2data.analytics.investigate import investigate as investigate_data

    connection = dataset(run_id)
    try:
        return to_json(investigate_data(connection))
    except NotImplementedError as exc:
        raise unavailable(exc) from exc
    finally:
        connection.close()


@app.get("/api/runs/{run_id:path}/truth")          # :path – i slepé runy "blind/B1-…"
def truth(run_id: str) -> dict:
    directory = run_dir(run_id)
    return read_json(directory / config.TRUTH_SUBDIR / "ground_truth.json", "Ground truth")


@app.get("/api/runs/{run_id}/counterfactual")
def counterfactual(run_id: str, by: str = "total") -> list[dict]:
    if by not in {"total", "region", "store", "category", "region_category"}:
        raise HTTPException(422, "Neplatné členění kontrafaktuálu")
    from story2data.analytics.counterfactual import counterfactual_series as get_counterfactual

    try:
        return to_json(get_counterfactual(run_dir(run_id), by=by))
    except NotImplementedError as exc:
        raise unavailable(exc) from exc


@app.get("/api/runs/{run_id}/compare/{other_id}")
def compare(run_id: str, other_id: str) -> dict:
    """-> CompareResult. Metriky počítá analytics (Vojta) – přidat funkci analytics.compare.compare_runs."""
    if run_id == other_id:
        raise HTTPException(422, "Běh nelze porovnat sám se sebou")
    from story2data.analytics.compare import compare_runs

    first = dataset(run_id)
    try:
        second = dataset(other_id)
    except Exception:
        first.close()
        raise
    try:
        return to_json(compare_runs(first, second))
    except NotImplementedError as exc:
        raise unavailable(exc) from exc
    finally:
        first.close()
        second.close()


def _may_spend(request: Request) -> bool:
    """Agent platí z API klíče serveru a API nemá přihlášení: jen tentýž počítač, jinde výslovně povolit."""
    host = request.client.host if request.client else ""
    return host in {"127.0.0.1", "::1"} or os.getenv("S2D_ALLOW_AGENT") == "1"


@app.post("/api/runs/{run_id:path}/agent", status_code=202)
def start_agent(run_id: str, request: Request) -> dict:
    """Spustí AI agenta na pozadí. Průběh a výsledek vrací GET stejné adresy."""
    from story2data import agent as runner

    if not _may_spend(request):
        raise HTTPException(403, "Spouštění agenta je na tomto serveru vypnuté. Správce ho povolí proměnnou S2D_ALLOW_AGENT=1.")
    directory = run_dir(run_id)
    try:
        return runner.start(directory)
    except runner.AgentBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    except runner.AgentError as exc:
        raise HTTPException(503, str(exc)) from exc


@app.get("/api/runs/{run_id:path}/agent")          # :path – i slepé runy "blind/B1-…"
def agent(run_id: str) -> dict:
    from story2data import agent as runner

    directory = run_dir(run_id)
    status = runner.read_status(directory)
    unfinished = status["state"] in {"running", "error"} and (directory / runner.RUNNING_LOG).exists()
    log_path = directory / (runner.RUNNING_LOG if unfinished else "agent_log.jsonl")
    answer_path = directory / "agent_answer.json"
    log = []
    if log_path.exists():
        try:
            lines = [line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
            if status["state"] == "running":
                lines = [line for line in lines if line.endswith("}")]   # poslední řádek se může teprve zapisovat
            log = [json.loads(line) for line in lines]
        except (json.JSONDecodeError, OSError) as exc:
            raise HTTPException(500, "Log agenta nelze načíst") from exc
    # během nového běhu se stará odpověď neukazuje
    answer = read_json(answer_path, "Odpověď agenta") if answer_path.exists() and status["state"] != "running" else None
    result = {"log": log, "answer": answer, "score": None, "status": status}
    if answer is not None:
        from story2data.evaluation.scoring import score
        try:
            result["score"] = to_json(score(answer, directory))
        except NotImplementedError:
            pass
    return result
