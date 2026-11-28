"""Integrace celého běhu.  Vlastník: Vojta.  MUST.

run(scenario):
  1. baseline = build_baseline(scenario)
  2. sim      = simulate(scenario, baseline)
  3. sim_cf   = simulate(scenario.counterfactual(), baseline)       (stejný seed -> CRN)
  4. dataset  = build_dataset(scenario, baseline, sim) -> write_dataset(run_dir)
  5. truth    = build_ground_truth(scenario, baseline, sim, sim_cf) -> run_dir/_truth/
  6. checks   = run_checks(open_dataset(run_dir)) -> run_dir/checks.json
  7. run_dir/scenario.json, run_dir/meta.json (timings, row counts, seed, scale)
Cache: run_id = scenario.run_id(); pokud runs/<run_id>/meta.json existuje a force=False, vrátit hotový run.
Cíl: demo scale celý run < 5 s.

Zápis je atomický: běh se staví v runs/.<run_id>.tmp a až po dokončení se přejmenuje,
takže nedokončený běh nikdy nevypadá jako hotový (meta.json = poslední soubor).
"""
from __future__ import annotations

import dataclasses
import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

try:
    import fcntl                     # zámek mezi procesy (Linux/macOS); na Windows bez zámku
except ImportError:                  # pragma: no cover
    fcntl = None

from story2data import config
from story2data.data.baseline import build_baseline
from story2data.data.build import build_dataset
from story2data.data.store import open_dataset, write_dataset
from story2data.data.validate import run_checks
from story2data.engine.simulate import simulate
from story2data.evaluation.ground_truth import write_ground_truth
from story2data.scenario import Scenario
from story2data.types import CheckResult, RunResult


def _write_json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


def _load_cached(run_dir: Path) -> RunResult:
    meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
    checks = [CheckResult(**c) for c in json.loads((run_dir / "checks.json").read_text(encoding="utf-8"))]
    return RunResult(
        run_id=meta["run_id"],
        run_dir=str(run_dir),
        dataset_path=str(run_dir / "dataset.sqlite"),
        checks=checks,
        timings=meta["timings"],
    )


def _remember_interpretation(run_dir: Path, scenario: Scenario) -> None:
    """Stejný svět (run_id) může vzniknout z jiného textu. Data se nemění, ale běh si pamatuje každé zadání:
    scenario.json nese poslední text, interpretations.json celou historii (nic se neztratí)."""
    new = scenario.interpretation.model_dump(mode="json")
    if not new.get("source_text", "").strip():
        return
    path = run_dir / "scenario.json"
    stored = json.loads(path.read_text(encoding="utf-8"))
    old = stored.get("interpretation") or {}
    if old.get("source_text", "").strip() == new["source_text"].strip():
        return
    history_path = run_dir / "interpretations.json"
    if history_path.exists():
        history = json.loads(history_path.read_text(encoding="utf-8"))
    else:
        created = json.loads((run_dir / "meta.json").read_text(encoding="utf-8")).get("created")
        history = [{**old, "at": created}]
    history.append({**new, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    for target, obj in ((history_path, history), (path, {**stored, "interpretation": new})):
        tmp = target.with_suffix(".tmp")
        _write_json(tmp, obj)
        tmp.replace(target)                       # atomicky: nikdy rozepsaný soubor


def run(scenario: Scenario, force: bool = False) -> RunResult:
    run_id = scenario.run_id()
    run_dir = config.RUNS_DIR / run_id
    if not force and (run_dir / "meta.json").exists():
        _remember_interpretation(run_dir, scenario)
        return _load_cached(run_dir)

    config.RUNS_DIR.mkdir(parents=True, exist_ok=True)
    # Velká firma potřebuje při generování jednotky GB RAM -> na serveru (víc uvicorn workerů)
    # pouštíme generování po jednom, jinak dvě souběžná vyčerpají paměť (OOM kill).
    with open(config.RUNS_DIR / ".generate.lock", "w") as lock:
        if fcntl is not None:
            fcntl.flock(lock, fcntl.LOCK_EX)
        if (run_dir / "meta.json").exists() and not force:   # mezitím ho mohl dopočítat jiný request
            _remember_interpretation(run_dir, scenario)
            return _load_cached(run_dir)
        return _generate(scenario, run_id, run_dir)


def _generate(scenario: Scenario, run_id: str, run_dir: Path) -> RunResult:
    tmp_dir = config.RUNS_DIR / f".{run_id}.tmp"
    shutil.rmtree(tmp_dir, ignore_errors=True)
    (tmp_dir / config.TRUTH_SUBDIR).mkdir(parents=True)

    timings: dict[str, float] = {}
    t_start = time.perf_counter()

    def timed(name: str, fn, *args):
        t0 = time.perf_counter()
        out = fn(*args)
        timings[name] = round(time.perf_counter() - t0, 3)
        return out

    try:
        baseline = timed("baseline", build_baseline, scenario)
        sim = timed("sim", simulate, scenario, baseline)
        sim_cf = timed("sim_cf", simulate, scenario.counterfactual(), baseline)

        def _dataset():
            ds = build_dataset(scenario, baseline, sim)
            write_dataset(tmp_dir, ds)
            return ds

        dataset = timed("dataset", _dataset)

        timed("ground_truth", write_ground_truth, tmp_dir / config.TRUTH_SUBDIR, scenario, baseline, sim, sim_cf)

        def _checks():
            conn = open_dataset(tmp_dir)
            try:
                return run_checks(conn)
            finally:
                conn.close()

        checks = timed("checks", _checks)
        _write_json(tmp_dir / "checks.json", [dataclasses.asdict(c) for c in checks])

        timings["total"] = round(time.perf_counter() - t_start, 3)
        (tmp_dir / "scenario.json").write_text(scenario.model_dump_json(indent=2), encoding="utf-8")
        meta = {
            "run_id": run_id,
            "scenario_id": scenario.scenario_id,
            "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "seed": scenario.seed,
            "scale": scenario.scale,
            "timings": timings,
            "row_counts": {name: int(len(df)) for name, df in dataset.tables.items()},
            "n_checks": len(checks),
            "n_checks_passed": sum(c.passed for c in checks),
            "data_version": config.DATA_VERSION,
        }
        _write_json(tmp_dir / "meta.json", meta)  # poslední: jeho existence = běh je hotový
    except BaseException:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise

    shutil.rmtree(run_dir, ignore_errors=True)
    tmp_dir.rename(run_dir)
    return _load_cached(run_dir)


def with_version(meta: dict) -> dict:
    """Doplní k meta.json verzi generátoru (běhy před zavedením verze = 1) a příznak `outdated`:
    běh vznikl starší verzí, data zůstávají, jak byla, ale současný generátor by vytvořil jiná."""
    version = int(meta.get("data_version", 1))
    return {**meta, "data_version": version, "current_data_version": config.DATA_VERSION,
            "outdated": version < config.DATA_VERSION}


def list_runs() -> list[dict]:
    """Pro UI: [{run_id, scenario_id, created, n_checks_passed, data_version, outdated, ...}] z runs/*/meta.json (nejnovější první)."""
    metas = []
    for meta_path in config.RUNS_DIR.glob("*/meta.json"):
        if meta_path.parent.name.startswith("."):
            continue
        try:
            metas.append(with_version(json.loads(meta_path.read_text(encoding="utf-8"))))
        except (OSError, json.JSONDecodeError):
            continue  # rozbitý/rozepsaný běh UI neshodí
    return sorted(metas, key=lambda m: m.get("created", ""), reverse=True)
