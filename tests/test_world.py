"""Obecný svět (story2data/world): spec, generátor, pipeline, převod textu, API."""
from __future__ import annotations

import datetime as dt
import json

import pytest

from story2data.world import interpret
from story2data.world.generate import generate
from story2data.world.pipeline import run, run_path
from story2data.world.spec import WorldSpec


def _load(name: str) -> WorldSpec:
    return WorldSpec.model_validate_json((interpret.WORLDS_DIR / f"{name}.json").read_text(encoding="utf-8"))


@pytest.fixture
def runs(tmp_path, monkeypatch):
    from story2data import config
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path)
    return tmp_path


@pytest.mark.parametrize("name", ["posilovna", "eshop"])
def test_examples_are_valid_and_pass_all_checks(name, runs):
    spec = _load(name)
    assert spec.problems() == []
    r = run(spec, force=True)
    failed = [c for c in r["checks"] if not c["passed"]]
    assert not failed, failed
    truth = json.loads((run_path(r["meta"]["run_id"]) / "_truth" / "ground_truth.json").read_text())
    assert truth["causes"] and truth["counterfactual"]


def test_counterfactual_shares_randomness_until_cause():
    spec = _load("posilovna")
    a = generate(spec).tables["visits"]
    b = generate(spec.counterfactual(), bound_spec=spec).tables["visits"]
    cut = dt.date(2026, 9, 1)
    assert a[a.date < cut].reset_index(drop=True).equals(b[b.date < cut].reset_index(drop=True))
    assert len(a[a.date >= cut]) < len(b[b.date >= cut])          # studenti po zdražení chodí méně


def test_entity_validity_window_blocks_facts():
    v = generate(_load("posilovna")).tables["visits"]
    assert v[v.branch_id == "BR0004"].date.min() >= dt.date(2026, 5, 1)    # Olomouc otevřena až v květnu


def test_child_facts_inherit_parent_date_and_effects_hit_subset():
    g = generate(_load("eshop")).tables
    orders, items = g["orders"], g["order_items"]
    joined = items.merge(orders[["order_id", "date", "time"]], on="order_id", suffixes=("", "_o"))
    assert len(joined) == len(items) and (joined.date == joined.date_o).all() and (joined.time == joined.time_o).all()
    ret = items.groupby("category")["returned"].mean()
    assert ret["mlýnky"] > 0.08 and ret.drop("mlýnky").max() < 0.05
    bf = orders.groupby("date").size()
    assert bf[dt.date(2026, 11, 27)] > 3 * bf.median()


def test_problems_explain_bad_specs():
    spec = _load("eshop")
    bad = json.loads(spec.model_dump_json())
    bad["tables"][2]["columns"][0]["ref_table"] = "neexistuje"
    bad["effects"][0]["where"][0]["column"] = "customer_id.nic"
    bad["data_issues"].append({"table": "orders", "column": "customer_id", "kind": "missing", "pct": 5})
    msgs = " ".join(WorldSpec.model_validate(bad).problems())
    assert "'neexistuje' musí být entita" in msgs and "customer_id.nic" in msgs and "klíč" in msgs


def test_formula_rejects_code():
    from story2data.world.spec import formula_names
    with pytest.raises(ValueError):
        formula_names("__import__('os').system('x')")
    assert formula_names("quantity * unit_price") == ["quantity", "unit_price"]


def test_interpret_parses_llm_json_and_retries(monkeypatch):
    good = _load("eshop").model_dump(mode="json", exclude={"source_text"})
    broken = dict(good, tables=[])
    answers = [{"world_json": json.dumps(broken)}, {"world_json": json.dumps(good)}]
    seen = []
    monkeypatch.setattr(interpret, "complete_json", lambda s, u, j, **kw: (seen.append(u), answers.pop(0))[1])
    spec = interpret.world_from_text("e-shop s kávou")
    assert spec.name == "Zrnko" and spec.source_text == "e-shop s kávou"
    assert len(seen) == 2 and "Byla neplatná" in seen[1]


def test_interpret_without_llm_falls_back_to_closest_example(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "none")
    spec = interpret.world_from_text("Síť posiloven s trenéry a permanentkami")
    assert spec.world_id == "posilovna" and "LLM není k dispozici" in spec.notes[0]


def test_world_api_end_to_end(runs):
    from fastapi.testclient import TestClient

    from story2data.api.main import app
    c = TestClient(app)
    ex = c.get("/api/world/examples").json()
    spec = next(s for s in ex if s["world_id"] == "eshop")
    assert c.post("/api/world/validate", json={"spec": spec}).json()["problems"] == []
    r = c.post("/api/world/runs", json={"spec": spec}).json()
    rid = r["meta"]["run_id"]
    assert [x["run_id"] for x in c.get("/api/world/runs").json()] == [rid]
    tables = {t["name"]: t for t in c.get(f"/api/world/runs/{rid}/tables").json()}
    assert tables["order_items"]["parent"] == "orders" and tables["customers"]["rows"] > 2000
    assert tables["orders"]["layer"] == "event" and tables["customers"]["layer"] == "master"
    schema = c.get(f"/api/world/runs/{rid}/schema").json()        # stejný tvar jako /api/schema (stránka Data)
    assert schema["order_items"]["fks"]["order_id"] == "orders.order_id" and schema["orders"]["pk"] == ["order_id"]
    rows = c.get(f"/api/world/runs/{rid}/tables/orders?limit=5").json()
    assert len(rows) == 5 and {"order_id", "date", "time", "carrier"} <= set(rows[0])
    q = c.post(f"/api/world/runs/{rid}/sql", json={"query": "SELECT carrier, COUNT(*) FROM orders GROUP BY carrier"}).json()
    assert len(q["rows"]) == 3
    assert c.post(f"/api/world/runs/{rid}/sql", json={"query": "DELETE FROM orders"}).status_code == 422
    truth = c.get(f"/api/world/runs/{rid}/truth").json()
    assert truth["weekly"] and truth["causes"] == ["ppl_outage_switch", "ppl_outage_cancel"]
    assert c.get(f"/api/world/runs/{rid}/export.zip").status_code == 200
    assert c.get("/api/world/runs/../../etc/tables").status_code == 404


@pytest.mark.parametrize("text, retail", [
    ("Síť 20 prodejen v 5 regionech, od května dodavatel mléka dodává pozdě.", True),
    ("12 prodejen ve 4 regionech, od března konkurence v Brně zlevní o 15 %.", True),
    ("Síť posiloven ve 4 městech, od září zdražila permanentka.", False),
    ("E-shop s elektronikou, od října se prodloužila doprava zásilek.", False),
])
def test_classify_without_llm(text, retail, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "none")
    assert interpret.classify(text)["retail"] is retail


def test_world_analysis_has_retail_shapes_and_finds_cause(runs):
    """Průzkum dat a Mapa u světa: stejné tvary jako u sítě prodejen; e-shop: výpadek PPL v dubnu."""
    from fastapi.testclient import TestClient

    from story2data.api.main import app
    c = TestClient(app)
    rid = run(_load("eshop"), force=True)["meta"]["run_id"]
    base = f"/api/world/runs/{rid}"
    labels = c.get(f"{base}/labels").json()
    assert labels["groups"] and labels["metric"]
    inv = c.get(f"{base}/investigate").json()
    assert set(inv) == {"symptom", "localized", "mechanisms", "hypotheses", "series"}
    assert all({"cause", "entity", "support", "against", "score"} <= set(h) for h in inv["hypotheses"])
    dec = c.get(f"{base}/decompose", params={"by": labels["groups"][0]["value"]}).json()
    assert dec and {"period", "group", "revenue", "visitors", "conversion", "avg_basket"} <= set(dec[0])
    assert c.get(f"{base}/decompose", params={"by": "nic"}).status_code == 422
    truth = c.get(f"{base}/truth").json()
    assert {e["event_id"] for e in truth["events"] if e["role"] == "cause"} == set(truth["causes"])
    cf = c.get(f"{base}/counterfactual").json()
    assert cf and {"date", "revenue_actual", "revenue_cf"} <= set(cf[0])
    graph = c.get(f"{base}/graph").json()
    assert graph["nodes"] and {n["type"] for n in graph["nodes"]} <= {"region", "store", "category", "supplier", "product"}
    views = c.get(f"{base}/views/overview").json()
    assert views and not any(v["error"] for v in views)
    assert c.get(f"{base}/names").json()


def test_world_analysis_does_not_read_effects():
    """Analýza (bez truth/counterfactual) nesmí záviset na efektech: stejná data, jiné popisky efektů -> stejný výsledek."""
    import sqlite3
    import tempfile
    from pathlib import Path

    from story2data.world import analytics
    from story2data.world.pipeline import _write_sqlite
    spec = _load("posilovna")
    tables = generate(spec).tables
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "x.sqlite"
        _write_sqlite(path, tables)
        conn = sqlite3.connect(path)
        a = analytics.investigate(spec, conn)
        hidden = spec.model_copy(update={"effects": []})
        b = analytics.investigate(hidden, conn)
        conn.close()
    assert a == b


def test_world_agent_runs_with_world_tools_and_scores(runs):
    """Agent nad světem: nástroje vidí tabulky světa, odpověď se skóruje proti příčinám světa."""
    from types import SimpleNamespace

    from story2data import agent as base
    from story2data.world import agent as world_agent

    rid = run(_load("eshop"), force=True)["meta"]["run_id"]
    run_dir = run_path(rid)
    answer = {"primary_cause": {"type": "change", "description": "výpadek dopravce PPL", "entity": "PPL"},
              "start_date": "2026-04-06", "affected": {"groups": ["PPL"]}, "impact_estimate_pct": 3.0,
              "evidence": [{"claim": "objednávky", "sql": "SELECT COUNT(*) FROM orders"}], "alternatives_rejected": [], "confidence": 0.7}
    usage = SimpleNamespace(input_tokens=10, output_tokens=5, cache_creation_input_tokens=0, cache_read_input_tokens=0)
    tool = lambda i, n, a: SimpleNamespace(type="tool_use", id=i, name=n, input=a)            # noqa: E731
    replies = iter([SimpleNamespace(content=[tool("1", "list_tables", {})], stop_reason="tool_use", usage=usage),
                    SimpleNamespace(content=[tool("2", "submit_answer", {"answer": answer})], stop_reason="tool_use", usage=usage)])
    seen = []
    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(
        create=lambda **kw: (seen.append(kw), next(replies))[1])))
    model, status = base._prepare(run_dir)
    out = base._execute(run_dir, model, status, client, world_agent.mode(run_dir))
    assert out["state"] == "done", out
    assert "e-shop" in seen[0]["system"].lower() or "káv" in seen[0]["system"].lower()
    log = (run_dir / "agent_log.jsonl").read_text(encoding="utf-8")
    assert "orders" in log and "store_visits_daily" not in log
    res = world_agent.result(run_dir)
    assert res["answer"]["primary_cause"]["description"] == "výpadek dopravce PPL"
    assert set(res["score"]["breakdown"]) == {"cause_type", "entity", "timing", "scope", "evidence"}
    assert res["score"]["breakdown"]["cause_type"] == 30.0 and res["score"]["breakdown"]["evidence"] == 5.0
