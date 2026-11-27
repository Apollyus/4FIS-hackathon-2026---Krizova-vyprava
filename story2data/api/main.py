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
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from story2data import config
from story2data.scenario import Scenario
from story2data.schema import TABLES

app = FastAPI(title="Story2Data API")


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
    d = config.RUNS_DIR / run_id
    if not (d / "meta.json").exists():
        raise HTTPException(404, f"run {run_id} neexistuje")
    return d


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


@app.post("/api/baseline")
def baseline(scenario: Scenario) -> dict:
    """-> BaselineSummary (regions, categories, suppliers s category_ids, stores) pro selectboxy v UI."""
    raise NotImplementedError("TODO(David): build_baseline(scenario) -> zjednodušený JSON")


@app.post("/api/interpret")
def interpret(body: InterpretIn) -> dict:
    raise NotImplementedError("TODO(David): llm.interpreter.interpret(text, build_baseline(base), base)")


# ---------- běhy ----------
@app.post("/api/runs")
def create_run(body: RunIn) -> dict:
    raise NotImplementedError("TODO(David): pipeline.run(scenario, force) -> to_json(RunResult)")


@app.get("/api/runs")
def list_runs() -> list[dict]:
    raise NotImplementedError("TODO(David): pipeline.list_runs()")


@app.get("/api/runs/{run_id}")
def get_run(run_id: str) -> dict:
    raise NotImplementedError("TODO(David): {meta, scenario, checks} z run_dir")


# ---------- data ----------
@app.get("/api/schema")
def schema() -> dict:
    return TABLES


@app.get("/api/runs/{run_id}/tables")
def tables(run_id: str) -> list[dict]:
    raise NotImplementedError("TODO(David): [{name, layer, rows}] z dataset.sqlite")


@app.get("/api/runs/{run_id}/tables/{name}")
def table_rows(run_id: str, name: str, limit: int = 200, offset: int = 0) -> list[dict]:
    raise NotImplementedError("TODO(David): SELECT * ... LIMIT/OFFSET, name ověřit proti TABLES (SQL injection!)")


# ---------- analytika ----------
@app.get("/api/runs/{run_id}/decompose")
def decompose(run_id: str, by: str = "total", freq: str = "W") -> list[dict]:
    raise NotImplementedError("TODO(David): analytics.decomposition.decompose(open_dataset(...), by, freq)")


@app.get("/api/runs/{run_id}/investigate")
def investigate(run_id: str) -> dict:
    raise NotImplementedError("TODO(David): analytics.investigate.investigate(open_dataset(...))")


@app.get("/api/runs/{run_id}/truth")
def truth(run_id: str) -> dict:
    raise NotImplementedError("TODO(David): run_dir/_truth/ground_truth.json")


@app.get("/api/runs/{run_id}/counterfactual")
def counterfactual(run_id: str, by: str = "total") -> list[dict]:
    raise NotImplementedError("TODO(David): analytics.counterfactual.counterfactual_series(run_dir, by)")


@app.get("/api/runs/{run_id}/compare/{other_id}")
def compare(run_id: str, other_id: str) -> dict:
    """-> CompareResult. Metriky počítá analytics (Vojta) – přidat funkci analytics.compare.compare_runs."""
    raise NotImplementedError


@app.get("/api/runs/{run_id}/agent")
def agent(run_id: str) -> dict:
    raise NotImplementedError("TODO(David, SHOULD): agent_log.jsonl + agent_answer.json + evaluation.scoring.score")
