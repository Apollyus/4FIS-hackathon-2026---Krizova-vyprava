"""Testy kontraktu. Musí procházet vždy (před každým pushem: pytest -q)."""
import glob
import sqlite3

import numpy as np
import pytest

from story2data import rng, schema
from story2data.scenario import Scenario


def test_company_context_is_optional_and_validated():
    s = Scenario.load("contracts/examples/supplier_delay.json")
    assert s.run_id() == "supplier_delay-s42-273ce216"       # nevyplněný kontext nemění run_id (cache)
    data = s.model_dump(mode="json")
    data["company"]["regions"] = [{"name": "Praha", "store_cities": ["Praha"]}]
    assert Scenario.model_validate(data).run_id() != s.run_id()
    data["company"]["regions"] = [{"name": f"R{i}", "store_cities": []} for i in range(5)]   # n_regions = 4
    with pytest.raises(ValueError):
        Scenario.model_validate(data)


@pytest.mark.parametrize("path", sorted(glob.glob("contracts/examples/*.json")))
def test_examples_validate(path):
    s = Scenario.load(path)
    assert s.run_id().startswith(s.scenario_id)
    cf = s.counterfactual()
    assert all(e.role != "cause" for e in cf.events)
    assert cf.seed == s.seed


def test_rng_is_deterministic_and_independent():
    a = rng.gen(42, "demand", 10).normal(size=5)
    b = rng.gen(42, "demand", 10).normal(size=5)
    c = rng.gen(42, "traffic", 10).normal(size=5)
    d = rng.gen(42, "demand", 11).normal(size=5)
    assert np.array_equal(a, b)
    assert not np.array_equal(a, c)
    assert not np.array_equal(a, d)


def test_intensity_ramp():
    s = Scenario.load("contracts/examples/supplier_delay.json")
    e = s.events[0]
    assert e.intensity(e.start_day - 1) == 0
    assert 0 < e.intensity(e.start_day) < 1
    assert e.intensity(e.start_day + e.ramp_days) == 1


def test_schema_ddl_valid_sqlite():
    conn = sqlite3.connect(":memory:")
    for name in schema.TABLES:
        conn.execute(schema.ddl(name))
    for name, t in schema.TABLES.items():
        for col, ref in t["fks"].items():
            rt, rc = ref.split(".")
            assert rt in schema.TABLES and rc in schema.TABLES[rt]["columns"], (name, col, ref)
    assert len(schema.tables(priority="MUST", layer=None)) - len(schema.tables(layer="dim")) == 13


@pytest.mark.skip(reason="zapnout po milníku M1 (pipeline.run funguje)")
def test_end_to_end_demo_is_fast_and_consistent():
    import time
    from story2data.pipeline import run
    t = time.time()
    res = run(Scenario.load("contracts/examples/supplier_delay.json"), force=True)
    assert time.time() - t < 10
    assert all(c.passed for c in res.checks)


def test_data_version_keeps_old_runs_and_marks_them(monkeypatch):
    """Změna generátoru: stejný scénář -> nové run_id (starý běh se nepřepíše) a starší běh je `outdated`."""
    from story2data import config
    from story2data.pipeline import with_version
    s = Scenario.load("contracts/examples/supplier_delay.json")
    old_id = s.run_id()
    assert with_version({"run_id": old_id})["outdated"] is False          # dnešní běhy bez verze = verze 1
    monkeypatch.setattr(config, "DATA_VERSION", 2)
    assert s.run_id() != old_id
    old = with_version({"run_id": old_id})
    assert old["outdated"] is True and old["data_version"] == 1 and old["current_data_version"] == 2
    assert with_version({"run_id": s.run_id(), "data_version": 2})["outdated"] is False


def test_scale_does_not_split_one_world_into_two_run_ids():
    """Měřítko data nemění, takže demo a full jsou stejný svět se stejným run_id."""
    s = Scenario.load("contracts/examples/supplier_delay.json")
    assert s.model_copy(update={"scale": "full"}).run_id() == s.run_id() == "supplier_delay-s42-273ce216"
