"""REST API obecného světa (prefix /api/world).  Vlastník: Vojta.

Samostatný router – maloobchodní endpointy v api/main.py se nemění, main ho jen připojí.
"""
from __future__ import annotations

import io
import json
import sqlite3
import zipfile

import pandas as pd
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from story2data.world import interpret, pipeline
from story2data.world.spec import WorldSpec

router = APIRouter(prefix="/api/world", tags=["world"])


class TextIn(BaseModel):
    text: str


class EditIn(BaseModel):
    instruction: str
    spec: WorldSpec


class RunIn(BaseModel):
    spec: WorldSpec
    force: bool = False


class SqlIn(BaseModel):
    query: str


def _records(df: pd.DataFrame) -> list[dict]:
    return json.loads(df.to_json(orient="records", date_format="iso", force_ascii=False))


def _spec_dump(spec: WorldSpec) -> dict:
    return json.loads(spec.model_dump_json())


def _conn(run_id: str) -> sqlite3.Connection:
    try:
        path = pipeline.run_path(run_id) / "dataset.sqlite"
    except FileNotFoundError as exc:
        raise HTTPException(404, f"Běh {run_id} neexistuje") from exc
    if not path.exists():
        raise HTTPException(404, f"Běh {run_id} nemá dataset")
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _spec_of(run_id: str) -> WorldSpec:
    try:
        return WorldSpec.model_validate(pipeline.load(run_id)["spec"])
    except FileNotFoundError as exc:
        raise HTTPException(404, f"Běh {run_id} neexistuje") from exc


# ---------------------------------------------------------------- návrh světa
@router.get("/examples")
def examples() -> list[dict]:
    return [_spec_dump(s) for s in interpret.examples()]


@router.post("/classify")
def classify(body: TextIn) -> dict:
    """Síť prodejen (hotový model), nebo jiný obor (obecný svět)? Volá to „Z pár vět“ před generováním."""
    if not body.text.strip():
        raise HTTPException(422, "Napište, o jakou firmu jde.")
    return interpret.classify(body.text)


@router.post("/interpret")
def from_text(body: TextIn) -> dict:
    if not body.text.strip():
        raise HTTPException(422, "Napište, o jakou firmu jde.")
    try:
        return _spec_dump(interpret.world_from_text(body.text))
    except interpret.WorldError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/edit")
def edit(body: EditIn) -> dict:
    try:
        return _spec_dump(interpret.edit_world(body.instruction, body.spec))
    except interpret.WorldError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/validate")
def validate(body: RunIn) -> dict:
    spec = body.spec
    problems = spec.problems()
    rows = {t.name: round(spec.expected_rows(t)) for t in spec.facts()} if not problems else {}
    return {"problems": problems, "expected_rows": rows}


# ---------------------------------------------------------------- běhy
@router.post("/runs")
def create_run(body: RunIn) -> dict:
    try:
        return pipeline.run(body.spec, force=body.force)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/runs")
def list_runs() -> list[dict]:
    return pipeline.list_runs()


@router.get("/runs/{run_id}")
def get_run(run_id: str) -> dict:
    try:
        return pipeline.load(run_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, f"Běh {run_id} neexistuje") from exc


@router.get("/runs/{run_id}/tables")
def tables(run_id: str) -> list[dict]:
    spec = _spec_of(run_id)
    conn = _conn(run_id)
    try:
        out = []
        for t in spec.tables:
            n = conn.execute(f'SELECT COUNT(*) FROM "{t.name}"').fetchone()[0]
            cols = [{"name": c, "label": next((x.label for x in t.columns if x.name == c), None)}
                    for c in spec.column_names(t)]
            # layer = stejné členění jako u sítě prodejen, aby stránka Data vypadala stejně
            out.append({"name": t.name, "label": t.label, "kind": t.kind, "layer": "master" if t.kind == "entity" else "event",
                        "rows": n, "columns": cols,
                        "parent": t.parent_table,
                        "refs": [{"column": c.name, "table": c.ref_table} for c in t.columns if c.kind == "ref"]})
        return out
    finally:
        conn.close()


@router.get("/runs/{run_id}/schema")
def schema(run_id: str) -> dict:
    """Schéma světa ve stejném tvaru jako GET /api/schema u sítě prodejen (pro diagram na stránce Data)."""
    spec = _spec_of(run_id)
    conn = _conn(run_id)
    try:
        out = {}
        for t in spec.tables:
            cols = {r["name"]: r["type"] or "TEXT" for r in conn.execute(f'PRAGMA table_info("{t.name}")')}
            fks = {c.name: f"{c.ref_table}.{spec.table(c.ref_table).id_column}" for c in t.columns if c.kind == "ref"}
            if (par := spec.parent(t)) is not None:
                fks[par.id_column] = f"{par.name}.{par.id_column}"
            out[t.name] = {"layer": "master" if t.kind == "entity" else "event", "priority": "MUST",
                           "pk": [t.id_column], "columns": cols, "fks": fks}
        return out
    finally:
        conn.close()


@router.get("/runs/{run_id}/tables/{name}")
def table_rows(run_id: str, name: str, limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0)) -> list[dict]:
    spec = _spec_of(run_id)
    if name not in [t.name for t in spec.tables]:
        raise HTTPException(404, f"Neznámá tabulka: {name}")
    conn = _conn(run_id)
    try:
        return [dict(r) for r in conn.execute(f'SELECT * FROM "{name}" LIMIT ? OFFSET ?', (limit, offset)).fetchall()]
    finally:
        conn.close()


@router.get("/runs/{run_id}/weekly")
def weekly(run_id: str) -> list[dict]:
    """Pozorovatelné týdenní počty řádků každého faktu (z datasetu, ne z pravdy) – pro první graf."""
    spec = _spec_of(run_id)
    conn = _conn(run_id)
    try:
        frames = []
        first, last = spec.start.isoformat(), spec.end.isoformat()
        for t in spec.facts():
            # jen celé týdny (po–ne) uvnitř období – neúplné okrajové týdny by vypadaly jako propad
            df = pd.read_sql_query(f"SELECT date(date, '-6 days', 'weekday 1') AS week, COUNT(*) AS n "
                                   f'FROM "{t.name}" GROUP BY week '
                                   f"HAVING week >= '{first}' AND date(week, '+6 days') <= '{last}'", conn)
            df["table"] = t.name
            frames.append(df)
        return _records(pd.concat(frames, ignore_index=True)) if frames else []
    finally:
        conn.close()


@router.post("/runs/{run_id}/sql")
def sql(run_id: str, body: SqlIn) -> dict:
    """Read-only dotaz nad datasetem (stejná ochrana jako u agenta)."""
    from story2data.analytics.sqlguard import SqlRejected, open_readonly, run_select
    try:
        path = pipeline.run_path(run_id) / "dataset.sqlite"
        conn = open_readonly(path)
    except FileNotFoundError as exc:
        raise HTTPException(404, f"Běh {run_id} neexistuje") from exc
    try:
        return run_select(conn, body.query, limit=500)
    except SqlRejected as exc:
        raise HTTPException(422, str(exc)) from exc
    finally:
        conn.close()


@router.get("/runs/{run_id}/truth")
def truth(run_id: str) -> dict:
    try:
        d = pipeline.run_path(run_id) / "_truth"
        gt = json.loads((d / "ground_truth.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError) as exc:
        raise HTTPException(404, f"Pravda běhu {run_id} neexistuje") from exc
    daily = pd.read_csv(d / "daily.csv")
    daily["week"] = pd.to_datetime(daily["date"]).dt.to_period("W-SUN").dt.start_time.dt.date.astype(str)
    agg = {c: "sum" for c in ("rows_actual", "rows_cf", "sum_actual", "sum_cf") if c in daily}
    agg["date"] = "count"
    weekly = daily.groupby(["table", "week"], as_index=False).agg(agg)
    weekly = weekly[weekly["date"] == 7].drop(columns="date")          # jen celé týdny
    if "metric" in daily:
        metric = daily.groupby("table")["metric"].first().to_dict()
        weekly["metric"] = weekly["table"].map(metric)
    num = [c for c in weekly.columns if c not in ("table", "week", "metric")]
    weekly[num] = weekly[num].fillna(0)
    gt["weekly"] = _records(weekly)
    return gt


@router.get("/runs/{run_id}/export.zip")
def export_zip(run_id: str) -> StreamingResponse:
    spec = _spec_of(run_id)
    conn = _conn(run_id)
    buf = io.BytesIO()
    try:
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
            for t in spec.tables:
                z.writestr(f"{t.name}.csv", pd.read_sql_query(f'SELECT * FROM "{t.name}"', conn).to_csv(index=False))
            z.writestr("datovy_model.json", json.dumps(
                {t.name: {"popis": t.label, "sloupce": spec.column_names(t)} for t in spec.tables}, ensure_ascii=False, indent=2))
    finally:
        conn.close()
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="{run_id}-csv.zip"'})
