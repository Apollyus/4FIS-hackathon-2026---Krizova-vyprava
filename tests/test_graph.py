"""Testy mapy datasetu (data/graph.py + GET /runs/{id}/graph)."""
from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient

from story2data.api import main
from story2data.data.graph import build_graph


def _dataset(path):
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE regions (region_id TEXT, name TEXT);
        CREATE TABLE categories (category_id TEXT, name TEXT);
        CREATE TABLE suppliers (supplier_id TEXT, name TEXT);
        CREATE TABLE stores (store_id TEXT, name TEXT, region_id TEXT);
        CREATE TABLE products (product_id TEXT, name TEXT, category_id TEXT, supplier_id TEXT, unit_price REAL);
        CREATE TABLE inventory_daily (date TEXT, store_id TEXT, product_id TEXT, sold INTEGER);
        INSERT INTO regions VALUES ('REG1', 'Praha'), ('REG2', 'Brno');
        INSERT INTO categories VALUES ('CAT01', 'Nápoje'), ('CAT02', 'Pečivo');
        INSERT INTO suppliers VALUES ('SUP01', 'Alfa');
        INSERT INTO stores VALUES ('ST01', 'Smíchov', 'REG1'), ('ST02', 'Střed', 'REG2');
        INSERT INTO products VALUES ('P1', 'Voda', 'CAT01', 'SUP01', 10), ('P2', 'Rohlík', 'CAT02', 'SUP01', 3);
        INSERT INTO inventory_daily VALUES
            ('2026-01-01', 'ST01', 'P1', 5), ('2026-01-02', 'ST01', 'P1', 5), ('2026-01-01', 'ST01', 'P2', 10),
            ('2026-01-01', 'ST02', 'P1', 1);
    """)
    conn.commit()
    return conn


def test_graph_nodes_links_and_revenue(tmp_path):
    conn = _dataset(tmp_path / "dataset.sqlite")
    graph = build_graph(conn)
    conn.close()
    nodes = {n["id"]: n for n in graph["nodes"]}
    assert len(nodes) == 2 + 2 + 2 + 1 + 2
    assert (nodes["P1"]["revenue"], nodes["P2"]["revenue"]) == (110, 30)
    assert (nodes["CAT01"]["revenue"], nodes["SUP01"]["revenue"], nodes["ST01"]["revenue"]) == (110, 140, 130)
    assert (nodes["REG1"]["revenue"], nodes["REG2"]["revenue"]) == (130, 10)
    assert nodes["P1"]["category"] == "CAT01" and nodes["ST01"]["category"] is None
    # každá vazba vede mezi existujícími uzly a prodeje prodejen sedí s jejími tržbami
    assert all(link["source"] in nodes and link["target"] in nodes for link in graph["links"])
    sold = {(l["source"], l["target"]): l["revenue"] for l in graph["links"] if l["type"] == "store_category"}
    assert sold == {("ST01", "CAT01"): 100, ("ST01", "CAT02"): 30, ("ST02", "CAT01"): 10}


def test_graph_endpoint(tmp_path, monkeypatch):
    run = tmp_path / "demo-s1-abc"
    run.mkdir()
    (run / "meta.json").write_text("{}", encoding="utf-8")
    _dataset(run / "dataset.sqlite").close()
    monkeypatch.setattr("story2data.config.RUNS_DIR", tmp_path)
    client = TestClient(main.app)
    response = client.get("/api/runs/demo-s1-abc/graph")
    assert response.status_code == 200
    assert {n["type"] for n in response.json()["nodes"]} == {"region", "store", "category", "supplier", "product"}
    assert client.get("/api/runs/neni/graph").status_code == 404


def test_graph_never_reads_truth():
    from inspect import getsource

    from story2data.data import graph

    assert "_truth" not in getsource(graph.build_graph) + graph._SALES


if __name__ == "__main__":
    pytest.main([__file__])
