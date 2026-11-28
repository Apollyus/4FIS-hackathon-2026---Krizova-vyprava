from fastapi.testclient import TestClient

from story2data.api import main


client = TestClient(main.app)


def test_examples_returns_valid_scenarios():
    response = client.get("/api/examples")
    assert response.status_code == 200
    assert {scenario["scenario_id"] for scenario in response.json()} >= {
        "supplier_delay", "price_war", "no_event", "combo"
    }


def test_schema_returns_tables():
    response = client.get("/api/schema")
    assert response.status_code == 200
    assert "inventory_daily" in response.json()


def test_runs_delegates_to_pipeline(monkeypatch):
    monkeypatch.setattr("story2data.pipeline.list_runs", lambda: [{"run_id": "demo-s42-test"}])
    response = client.get("/api/runs")
    assert response.status_code == 200
    assert response.json() == [{"run_id": "demo-s42-test"}]


def test_export_zip_contains_all_tables(tmp_path, monkeypatch):
    import io
    import sqlite3
    import zipfile

    from story2data.schema import TABLES

    run = tmp_path / "demo-s1-abc"
    run.mkdir()
    (run / "meta.json").write_text("{}", encoding="utf-8")
    with sqlite3.connect(run / "dataset.sqlite") as connection:
        for name in TABLES:
            connection.execute(f'CREATE TABLE "{name}" (id TEXT)')
        connection.execute("INSERT INTO regions VALUES ('Západní Čechy')")
    connection.close()
    monkeypatch.setattr("story2data.config.RUNS_DIR", tmp_path)

    response = client.get("/api/runs/demo-s1-abc/export.zip")
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert sorted(archive.namelist()) == sorted(f"{name}.csv" for name in TABLES)
        assert "Západní Čechy" in archive.read("regions.csv").decode("utf-8")
    # v běhu nezůstanou rozbalené CSV ani dočasné soubory
    assert sorted(path.name for path in run.iterdir()) == ["dataset.sqlite", "dataset_csv.zip", "meta.json"]


def test_export_zip_of_unknown_run_is_404(tmp_path, monkeypatch):
    monkeypatch.setattr("story2data.config.RUNS_DIR", tmp_path)
    assert client.get("/api/runs/neexistuje/export.zip").status_code == 404


def _fake_run(root, name):
    directory = root / name
    (directory / "_truth").mkdir(parents=True)
    (directory / "meta.json").write_text("{}", encoding="utf-8")
    (directory / "dataset.sqlite").write_bytes(b"x" * 1000)
    return directory


def test_delete_runs_keeps_blind_and_unfinished_runs(tmp_path, monkeypatch):
    monkeypatch.setattr("story2data.config.RUNS_DIR", tmp_path)
    monkeypatch.delenv("S2D_ALLOW_DELETE", raising=False)
    _fake_run(tmp_path, "a-s1-aaa")
    _fake_run(tmp_path, "b-s1-bbb")
    blind = _fake_run(tmp_path / "blind", "B1-s1-ccc")
    unfinished = _fake_run(tmp_path, ".c-s1-ddd.tmp")
    (tmp_path / "notes").mkdir()                 # cizí složka bez meta.json

    local = TestClient(main.app, client=("127.0.0.1", 5000))
    response = local.delete("/api/runs")
    assert response.status_code == 200
    assert response.json() == {"deleted": 2, "failed": [], "freed_bytes": 2004}
    assert blind.exists() and unfinished.exists()
    assert sorted(path.name for path in tmp_path.iterdir()) == [".c-s1-ddd.tmp", "blind", "notes"]


def test_delete_runs_is_refused_from_another_computer(tmp_path, monkeypatch):
    monkeypatch.setattr("story2data.config.RUNS_DIR", tmp_path)
    monkeypatch.delenv("S2D_ALLOW_DELETE", raising=False)
    run = _fake_run(tmp_path, "a-s1-aaa")
    remote = TestClient(main.app, client=("172.18.0.1", 5000))

    assert remote.delete("/api/runs").status_code == 403
    assert run.exists()
    monkeypatch.setenv("S2D_ALLOW_DELETE", "1")
    assert remote.delete("/api/runs").json()["deleted"] == 1
    assert not run.exists()


def test_unknown_table_is_rejected_before_sql():
    response = client.get("/api/runs/demo/tables/inventory_daily%3B%20DROP%20TABLE%20stores")
    assert response.status_code == 404


def test_run_path_cannot_escape_runs_directory():
    try:
        main.run_dir("../../outside")
    except main.HTTPException as exc:
        assert exc.status_code == 400
    else:
        raise AssertionError("path traversal was accepted")


def test_blind_runs_and_agent_with_slash_id(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(main.config, "RUNS_DIR", tmp_path)
    run = tmp_path / "blind" / "B1-s1-abc"
    (run / "_truth").mkdir(parents=True)
    (run / "meta.json").write_text(json.dumps({"run_id": "B1-s1-abc", "scenario_id": "B1"}))
    (run / "_truth" / "ground_truth.json").write_text(json.dumps({"events": [], "propagation": [], "counterfactual": {}}))
    blind = client.get("/api/blind").json()
    assert [(b["run_id"], b["has_answer"]) for b in blind] == [("blind/B1-s1-abc", False)]
    assert client.get("/api/runs/blind%2FB1-s1-abc/agent").json() == {"log": [], "answer": None, "score": None, "status": {"state": "idle"}}
    assert client.get("/api/runs/blind%2FB1-s1-abc/truth").status_code == 200
    assert client.get("/api/runs/blind%2F..%2F..%2Fetc/agent").status_code in (400, 404)


# ---------------------------------------------------------------- grafy na míru
def _mini_run(tmp_path, monkeypatch):
    """Malý skutečný dataset (baseline bez simulace) – stačí na ověření, že SQL pohledů běží."""
    import json
    import pandas as pd
    from story2data.data.baseline import build_baseline
    from story2data.data.store import write_dataset
    from story2data.scenario import Scenario
    from story2data.types import Dataset

    monkeypatch.setattr(main.config, "RUNS_DIR", tmp_path)
    b = build_baseline(Scenario(scenario_id="t"))
    st, pr = b.stores["store_id"].iloc[0], b.products["product_id"].iloc[0]
    tables = {t: getattr(b, t) for t in ("regions", "categories", "stores", "suppliers", "products", "customers")}
    tables["inventory_daily"] = pd.DataFrame({"date": ["2026-01-01", "2026-01-05"], "store_id": [st, st], "product_id": [pr, pr],
                                              "stock_open": [5, 3], "received": [0, 0], "sold": [2, 3], "stock_close": [3, 0]})
    tables["store_visits_daily"] = pd.DataFrame({"date": ["2026-01-01", "2026-01-05"], "store_id": [st, st], "visitors": [100, 90]})
    run = tmp_path / "r1"
    write_dataset(run, Dataset(tables=tables))
    (run / "meta.json").write_text(json.dumps({"run_id": "r1"}))
    return "r1"


def test_views_list_has_four_roles():
    roles = client.get("/api/views").json()
    assert [r["role"] for r in roles] == ["sales", "logistics", "care", "management"]
    assert all(r["charts"] for r in roles)


def test_every_role_view_runs_its_sql(tmp_path, monkeypatch):
    rid = _mini_run(tmp_path, monkeypatch)
    for role in ("sales", "logistics", "care", "management"):
        charts = client.get(f"/api/runs/{rid}/views/{role}").json()
        assert charts and all(c["error"] is None for c in charts), [(c["id"], c["error"]) for c in charts]
    rev = client.get(f"/api/runs/{rid}/views/management").json()[0]
    assert rev["rows"][0]["trzby"] > 0
    assert client.get(f"/api/runs/{rid}/views/hr").status_code == 404


def test_ai_chart_without_llm_is_503(tmp_path, monkeypatch):
    rid = _mini_run(tmp_path, monkeypatch)
    monkeypatch.setenv("LLM_PROVIDER", "none")
    r = client.post(f"/api/runs/{rid}/chart", json={"question": "tržby po týdnech"})
    assert r.status_code == 503 and "přednastavené" in r.json()["detail"]


def test_ai_chart_runs_llm_sql_and_repairs_once(tmp_path, monkeypatch):
    rid = _mini_run(tmp_path, monkeypatch)
    answers = [
        {"title": "x", "description": "", "chart_type": "bar", "sql": "DELETE FROM regions", "x": "a", "y": ["b"], "series": None, "y_label": ""},
        {"title": "Tržby", "description": "", "chart_type": "bar", "sql": "SELECT name AS a, 1 AS b FROM regions",
         "x": "a", "y": ["b"], "series": None, "y_label": "Kč"},
    ]
    seen = []
    monkeypatch.setattr("story2data.llm.charts.complete_json", lambda s, u, j: (seen.append(u), answers.pop(0))[1])
    r = client.post(f"/api/runs/{rid}/chart", json={"question": "graf"})
    assert r.status_code == 200 and r.json()["title"] == "Tržby" and len(r.json()["rows"]) == 4
    assert "není povolený" in seen[1] or "SELECT" in seen[1]       # druhý pokus dostal chybu prvního


def test_sweep_endpoint(tmp_path, monkeypatch):
    import json
    from story2data.config import EXAMPLES_DIR
    monkeypatch.setattr(main.config, "RUNS_DIR", tmp_path)
    run = tmp_path / "sd"
    run.mkdir()
    sc = json.loads((EXAMPLES_DIR / "supplier_delay.json").read_text())
    sc["period"]["days"] = 60
    sc["events"][0]["start_day"] = 10
    (run / "scenario.json").write_text(json.dumps(sc))
    (run / "meta.json").write_text(json.dumps({"run_id": "sd"}))
    r = client.post("/api/runs/sd/sweep", json={"event_id": "E1", "field": "max_delay_days", "values": [0, 8], "seeds": 2})
    assert r.status_code == 200, r.text
    pts = r.json()["points"]
    assert pts[0]["impact_pct"]["p50"] == 0 and pts[1]["impact_pct"]["p50"] < 0        # bez zpoždění žádný dopad
    assert pts[1]["metrics"]["stockout_days"] > pts[0]["metrics"]["stockout_days"]
    bad = client.post("/api/runs/sd/sweep", json={"event_id": "E1", "field": "supplier_id", "values": [1, 2]})
    assert bad.status_code == 422


def test_demo_endpoints(tmp_path, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(main.config, "RUNS_DIR", tmp_path)
    info = client.get("/api/demo").json()
    assert info["run_id"].startswith("supplier_delay-") and info["ready"] is False
    seen = []
    def fake_run(scenario, force=False):
        seen.append(scenario.scenario_id)
        (tmp_path / scenario.run_id()).mkdir()
        (tmp_path / scenario.run_id() / "meta.json").write_text("{}")
        return SimpleNamespace(run_id=scenario.run_id())
    monkeypatch.setattr("story2data.pipeline.run", fake_run)
    opened = client.post("/api/demo").json()
    assert opened == {"run_id": info["run_id"], "ready": True} and seen == ["supplier_delay"]
    assert client.get("/api/demo").json()["ready"] is True


def test_scenario_from_text_and_edit_without_llm(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "none")
    r = client.post("/api/scenario/from-text", json={"text": "Síť 20 prodejen v 5 regionech. Od května konkurence v Brně zlevní o 15 %."})
    assert r.status_code == 200, r.text
    sc = r.json()
    assert sc["company"]["n_stores"] == 20 and sc["events"][0]["type"] == "competitor_price_war"
    r = client.post("/api/scenario/edit", json={"instruction": "Přidej reklamní kampaň v červnu.", "scenario": sc})
    assert r.status_code == 200, r.text
    assert [e["type"] for e in r.json()["events"]] == ["competitor_price_war", "marketing_campaign"]
    assert client.post("/api/scenario/edit", json={"instruction": " ", "scenario": sc}).status_code == 422


def test_same_text_same_scenario_on_every_endpoint(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "none")
    text = {"text": "Síť 12 prodejen. Od května dodavatel mléka dodává pozdě."}
    a = client.post("/api/interpret", json=text).json()
    b = client.post("/api/scenario/from-text", json=text).json()
    for key in ("seed", "difficulty", "company", "period", "events"):
        assert a[key] == b[key], key


def test_unsimulable_scenario_is_422_not_500(monkeypatch):
    def boom(scenario, force=False):
        raise ValueError("v regionu REG3 nejsou prodejny")
    monkeypatch.setattr("story2data.pipeline.run", boom)
    examples = client.get("/api/examples").json()
    r = client.post("/api/runs", json={"scenario": examples[0]})
    assert r.status_code == 422 and "REG3" in r.json()["detail"]


def test_own_text_or_edit_is_own_story_not_the_example(monkeypatch):
    """Formulář vyšel ze vzoru „Nic se nestalo“, uživatel napsal vlastní text: běh se nesmí jmenovat podle vzoru."""
    monkeypatch.setenv("LLM_PROVIDER", "none")
    example = next(e for e in client.get("/api/examples").json() if e["scenario_id"] == "no_event")
    sc = client.post("/api/scenario/from-text", json={"text": "Síť 6 prodejen. Od dubna dodavatel mléka dodává pozdě.", "base": example}).json()
    assert sc["scenario_id"] == "pribeh"
    edited = client.post("/api/scenario/edit", json={"instruction": "30 prodejen", "scenario": example}).json()
    assert edited["scenario_id"] == "pribeh"
