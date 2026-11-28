"""Celý běh obecného světa: spec -> dataset.sqlite + kontroly + ground truth.  Vlastník: Vojta.

runs/world/<run_id>/
  dataset.sqlite        – všechny tabulky světa (s chybami v datech, pokud je spec chce)
  spec.json             – WorldSpec, ze kterého běh vznikl
  checks.json           – kontroly konzistence (world/checks.py)
  meta.json             – run_id, název, obor, časy, počty řádků, počet prošlých kontrol
  _truth/ground_truth.json, _truth/daily.csv – efekty, kontrafaktuál, co je v datech pokažené

Běhy obecného světa žijí odděleně od maloobchodních (runs/world/), takže je stávající stránky
(Data, Vyšetřování, Lab) nikdy nedostanou a nespadnou na neznámých tabulkách.
"""
from __future__ import annotations

import dataclasses
import json
import shutil
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from story2data import config
from story2data.rng import gen
from story2data.world.checks import run_checks
from story2data.world.generate import generate
from story2data.world.spec import WorldSpec


def runs_dir() -> Path:
    return config.RUNS_DIR / "world"


# ------------------------------------------------------------------ chyby v datech
def apply_issues(tables: dict[str, pd.DataFrame], spec: WorldSpec) -> tuple[dict[str, pd.DataFrame], list[dict]]:
    """Kopie tabulek s chybami podle spec.data_issues + popis pro ground truth."""
    from story2data.data.quality import _typo
    out = dict(tables)
    described = []
    for i, di in enumerate(spec.data_issues):
        t = spec.table(di.table)
        df = out[di.table].copy()
        g = gen(spec.seed, "world:issues", i)
        n = len(df)
        k = min(n, max(1, round(n * di.pct / 100))) if n else 0
        rows = np.sort(g.choice(n, size=k, replace=False)) if k else np.array([], dtype=int)
        if di.kind == "duplicate":
            dup = df.iloc[rows].copy()
            width = max(4, len(str(n + k)))
            dup[t.id_column] = [f"{t.id_prefix}{n + 1 + j:0{width}d}" for j in range(len(dup))]
            df = pd.concat([df, dup], ignore_index=True)
            described.append({"table": di.table, "kind": "duplicate", "count": int(k),
                              "ids": list(dup[t.id_column]), "copies_of": list(df.iloc[rows][t.id_column])})
        elif di.kind == "missing":
            df[di.column] = df[di.column].astype(object)
            df.loc[df.index[rows], di.column] = None
            described.append({"table": di.table, "column": di.column, "kind": "missing", "count": int(k)})
        else:
            vals = df[di.column].to_numpy(dtype=object).copy()
            changed = 0
            for r in rows:
                if isinstance(vals[r], str):
                    new = _typo(vals[r], g)
                    changed += new != vals[r]
                    vals[r] = new
            df[di.column] = vals
            described.append({"table": di.table, "column": di.column, "kind": "typo", "count": int(changed)})
        out[di.table] = df
    return out, described


# ------------------------------------------------------------------ ground truth
def _numeric_columns(spec: WorldSpec, table: str) -> list[str]:
    t = spec.table(table)
    return [c.name for c in t.columns if c.kind in ("number", "integer", "formula")
            or (c.kind == "copy" and _copy_is_numeric(spec, t, c))]


def _copy_is_numeric(spec, t, c) -> bool:
    _, src = spec.copy_source(t, c)
    return src is not None and src.kind in ("number", "integer", "formula")


def ground_truth(spec: WorldSpec, actual: dict[str, pd.DataFrame], cf: dict[str, pd.DataFrame],
                 issues: list[dict]) -> tuple[dict, pd.DataFrame]:
    dates = pd.date_range(spec.start, periods=spec.days, freq="D").date
    summary, frames = {}, []
    for t in spec.facts():
        a, c = actual[t.name], cf[t.name]
        num = _numeric_columns(spec, t.name)
        row = {"rows_actual": len(a), "rows_cf": len(c),
               "rows_gap_pct": round((len(a) - len(c)) / len(c) * 100, 2) if len(c) else 0.0, "sums": {}}
        for col in num:
            sa, sc = float(pd.to_numeric(a[col], errors="coerce").sum()), float(pd.to_numeric(c[col], errors="coerce").sum())
            row["sums"][col] = {"actual": round(sa, 2), "cf": round(sc, 2),
                                "gap_pct": round((sa - sc) / sc * 100, 2) if sc else 0.0}
        summary[t.name] = row
        da = a.groupby("date").size().reindex(dates, fill_value=0)
        dc = c.groupby("date").size().reindex(dates, fill_value=0)
        f = pd.DataFrame({"table": t.name, "date": [d.isoformat() for d in dates],
                          "rows_actual": da.to_numpy(), "rows_cf": dc.to_numpy()})
        if num:
            col = num[0]
            f["metric"] = col
            f["sum_actual"] = pd.to_numeric(a[col], errors="coerce").groupby(a["date"]).sum().reindex(dates, fill_value=0).round(2).to_numpy()
            f["sum_cf"] = pd.to_numeric(c[col], errors="coerce").groupby(c["date"]).sum().reindex(dates, fill_value=0).round(2).to_numpy()
        frames.append(f)
    truth = {
        "world_id": spec.world_id, "name": spec.name, "domain": spec.domain,
        "effects": [e.model_dump(mode="json") for e in spec.effects],
        "causes": [e.id for e in spec.effects if e.role == "cause"],
        "counterfactual": summary,
        "data_issues": issues,
    }
    daily = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    return truth, daily


# ------------------------------------------------------------------ zápis
def _write_sqlite(path: Path, tables: dict[str, pd.DataFrame]) -> None:
    conn = sqlite3.connect(path)
    try:
        for name, df in tables.items():
            df2 = df.copy()
            for col in df2.columns:
                if df2[col].dtype == object:
                    df2[col] = df2[col].map(lambda x: x.isoformat() if hasattr(x, "isoformat") else x)
                elif df2[col].dtype == bool:
                    df2[col] = df2[col].astype(int)
            df2.to_sql(name, conn, index=False)
            first = df2.columns[0]
            conn.execute(f'CREATE INDEX "ix_{name}_{first}" ON "{name}" ("{first}")')
            if "date" in df2.columns:
                conn.execute(f'CREATE INDEX "ix_{name}_date" ON "{name}" ("date")')
        conn.commit()
    finally:
        conn.close()


def _json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


def run(spec: WorldSpec, force: bool = False) -> dict:
    problems = spec.problems()
    if problems:
        raise ValueError("Svět není platný: " + " ".join(problems))
    run_id = spec.run_id()
    root = runs_dir()
    run_dir = root / run_id
    if not force and (run_dir / "meta.json").exists():
        return load(run_id)
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / f".{run_id}.tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    (tmp / "_truth").mkdir(parents=True)
    timings: dict[str, float] = {}
    t0 = time.perf_counter()
    try:
        t = time.perf_counter()
        actual = generate(spec)
        timings["generate"] = round(time.perf_counter() - t, 3)
        t = time.perf_counter()
        cf = generate(spec.counterfactual(), bound_spec=spec)
        timings["counterfactual"] = round(time.perf_counter() - t, 3)
        dirty, issues = apply_issues(actual.tables, spec)
        t = time.perf_counter()
        _write_sqlite(tmp / "dataset.sqlite", dirty)
        timings["write"] = round(time.perf_counter() - t, 3)
        truth, daily = ground_truth(spec, actual.tables, cf.tables, issues)
        _json(tmp / "_truth" / "ground_truth.json", truth)
        daily.to_csv(tmp / "_truth" / "daily.csv", index=False)
        conn = sqlite3.connect(tmp / "dataset.sqlite")
        try:
            t = time.perf_counter()
            checks = run_checks(conn, spec)
            timings["checks"] = round(time.perf_counter() - t, 3)
        finally:
            conn.close()
        _json(tmp / "checks.json", [dataclasses.asdict(c) for c in checks])
        (tmp / "spec.json").write_text(spec.model_dump_json(indent=2), encoding="utf-8")
        timings["total"] = round(time.perf_counter() - t0, 3)
        meta = {"run_id": run_id, "kind": "world", "world_id": spec.world_id, "name": spec.name,
                "domain": spec.domain, "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "seed": spec.seed, "start": spec.start.isoformat(), "days": spec.days,
                "rows": {k: int(len(v)) for k, v in dirty.items()},
                "n_checks": len(checks), "n_checks_passed": sum(c.passed for c in checks), "timings": timings}
        _json(tmp / "meta.json", meta)
        shutil.rmtree(run_dir, ignore_errors=True)
        tmp.rename(run_dir)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return load(run_id)


def run_path(run_id: str) -> Path:
    root = runs_dir().resolve()
    p = (root / run_id).resolve()
    if p.parent != root or run_id.startswith("."):
        raise FileNotFoundError(run_id)
    return p


def load(run_id: str) -> dict:
    d = run_path(run_id)
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    return {"meta": meta, "spec": json.loads((d / "spec.json").read_text(encoding="utf-8")),
            "checks": json.loads((d / "checks.json").read_text(encoding="utf-8"))}


def list_runs() -> list[dict]:
    out = []
    for m in runs_dir().glob("*/meta.json"):
        if m.parent.name.startswith("."):
            continue
        try:
            out.append(json.loads(m.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            continue
    return sorted(out, key=lambda x: x.get("created", ""), reverse=True)
