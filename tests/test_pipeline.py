"""Testy pipeline nad mocky ostatních modulů (ty jsou zatím stuby). Vlastník: Vojta."""
from __future__ import annotations

import json
import sqlite3
from types import SimpleNamespace

import pandas as pd
import pytest

from story2data import config, pipeline
from story2data.scenario import Scenario
from story2data.types import CheckResult, Dataset


@pytest.fixture
def fake_modules(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    calls = {"simulate": [], "build": 0}

    monkeypatch.setattr(pipeline, "build_baseline", lambda s: "baseline")

    def fake_sim(scenario, baseline):
        calls["simulate"].append(scenario.scenario_id)
        return SimpleNamespace(timings={})

    monkeypatch.setattr(pipeline, "simulate", fake_sim)

    def fake_build(scenario, baseline, sim):
        calls["build"] += 1
        return Dataset(tables={"stores": pd.DataFrame({"store_id": ["ST01", "ST02"]})})

    monkeypatch.setattr(pipeline, "build_dataset", fake_build)

    def fake_write(run_dir, ds):
        conn = sqlite3.connect(run_dir / "dataset.sqlite")
        ds.tables["stores"].to_sql("stores", conn, index=False)
        conn.close()

    monkeypatch.setattr(pipeline, "write_dataset", fake_write)
    monkeypatch.setattr(pipeline, "open_dataset", lambda d: sqlite3.connect(d / "dataset.sqlite"))
    def fake_truth(truth_dir, *a):
        truth_dir.mkdir(parents=True, exist_ok=True)
        (truth_dir / "ground_truth.json").write_text(json.dumps(
            {"events": [], "propagation": [], "counterfactual": {"gap_abs": 0}}))
        (truth_dir / "counterfactual_daily.csv").write_text("by,date,group\n")

    monkeypatch.setattr(pipeline, "write_ground_truth", fake_truth)
    monkeypatch.setattr(pipeline, "run_checks", lambda conn: [CheckResult("pk", True), CheckResult("fk", True)])
    return calls


def _scenario() -> Scenario:
    return Scenario.load("contracts/examples/supplier_delay.json")


def test_run_writes_layout_and_runs_counterfactual(fake_modules):
    res = pipeline.run(_scenario())
    assert fake_modules["simulate"] == ["supplier_delay", "supplier_delay__cf"]
    d = config.RUNS_DIR / res.run_id
    for f in ["scenario.json", "meta.json", "checks.json", "dataset.sqlite", "_truth/ground_truth.json", "_truth/counterfactual_daily.csv"]:
        assert (d / f).exists(), f
    meta = json.loads((d / "meta.json").read_text())
    assert meta["row_counts"] == {"stores": 2} and meta["n_checks_passed"] == 2
    assert {"baseline", "sim", "sim_cf", "dataset", "checks", "total"} <= set(meta["timings"])
    assert not list(config.RUNS_DIR.glob(".*.tmp"))


def test_cache_hit_skips_work_and_force_recomputes(fake_modules):
    s = _scenario()
    a = pipeline.run(s)
    b = pipeline.run(s)
    assert fake_modules["build"] == 1 and a.run_id == b.run_id and len(b.checks) == 2
    pipeline.run(s, force=True)
    assert fake_modules["build"] == 2


def test_failed_run_leaves_no_half_finished_run(fake_modules, monkeypatch):
    def boom(*a):
        raise RuntimeError("x")

    monkeypatch.setattr(pipeline, "run_checks", boom)
    with pytest.raises(RuntimeError):
        pipeline.run(_scenario())
    assert pipeline.list_runs() == []
    assert not list(config.RUNS_DIR.glob(".*.tmp"))


def test_list_runs(fake_modules):
    pipeline.run(_scenario())
    runs = pipeline.list_runs()
    assert len(runs) == 1 and runs[0]["scenario_id"] == "supplier_delay"
