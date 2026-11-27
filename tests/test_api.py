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
    assert client.get("/api/runs/blind%2FB1-s1-abc/agent").json() == {"log": [], "answer": None, "score": None}
    assert client.get("/api/runs/blind%2FB1-s1-abc/truth").status_code == 200
    assert client.get("/api/runs/blind%2F..%2F..%2Fetc/agent").status_code in (400, 404)
