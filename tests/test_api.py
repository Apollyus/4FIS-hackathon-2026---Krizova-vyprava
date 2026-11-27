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
