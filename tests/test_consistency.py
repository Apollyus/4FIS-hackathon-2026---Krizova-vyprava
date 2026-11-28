"""Jeden ukazatel = jedno číslo, ať se počítá kdekoli.

Tržby, návštěvnost, konverze, košík, výpadky zásob a stížnosti se počítají na několika místech
(Lab = analytics/compare, Vyšetřování = analytics/decomposition, pohledy rolí = SQL nad zásobami,
„svět bez příčin“ = _truth/counterfactual_daily.csv, Křivka dopadu = data/experiments.sim_metrics nad
simulací). Dnes sedí do haléře; kdo změní jednu definici a ne ostatní, tenhle test spadne.
"""
from __future__ import annotations

import sqlite3

import pytest

from story2data import config
from story2data.analytics.compare import _metrics
from story2data.analytics.counterfactual import counterfactual_series
from story2data.analytics.decomposition import decompose
from story2data.data import experiments
from story2data.data.baseline import build_baseline
from story2data.pipeline import run
from story2data.scenario import Scenario

SAME = {"rel": 1e-9, "abs": 0.01}


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    runs_dir = tmp_path_factory.mktemp("runs")
    old, config.RUNS_DIR = config.RUNS_DIR, runs_dir
    try:
        sc = Scenario.load("contracts/examples/combo.json")           # 2 příčiny + falešná stopa
        result = run(sc)
        run_dir = runs_dir / result.run_id
        conn = sqlite3.connect(run_dir / "dataset.sqlite")
        sim = experiments.sim_metrics(experiments.simulate(sc, build_baseline(sc)))   # co počítá Křivka dopadu
        yield conn, run_dir, _metrics(conn), sim
        conn.close()
    finally:
        config.RUNS_DIR = old


def test_revenue_is_one_number_everywhere(world):
    conn, run_dir, lab, sim = world
    q = lambda sql: conn.execute(sql).fetchone()[0]
    revenue = lab["Tržby celkem"]                                                   # Lab (transactions)
    assert q("SELECT SUM(line_amount) FROM transaction_items") == pytest.approx(revenue, **SAME)   # položky účtenek
    assert q("SELECT SUM(i.sold * p.unit_price) FROM inventory_daily i JOIN products p USING(product_id)") \
        == pytest.approx(revenue, **SAME)                                           # pohledy rolí, mapa dat, AI grafy
    assert decompose(conn, "total", "D")["revenue"].sum() == pytest.approx(revenue, **SAME)   # Vyšetřování
    assert counterfactual_series(run_dir)["revenue_actual"].sum() == pytest.approx(revenue, **SAME)   # Odhalit pravdu
    assert sim["revenue"] == pytest.approx(revenue, **SAME)                         # Křivka dopadu


def test_traffic_conversion_stockouts_complaints_agree(world):
    conn, _, lab, sim = world
    assert sim["visitors"] == pytest.approx(lab["Návštěvnost"], **SAME)
    assert sim["conversion"] == pytest.approx(lab["Konverze"], **SAME)        # pravidlo počtu účtenek: expand vs experiments
    assert sim["avg_basket"] == pytest.approx(lab["Průměrný košík"], **SAME)
    assert sim["stockout_days"] == pytest.approx(lab["Dny bez zásob (store×produkt×den)"], **SAME)
    assert sim["complaints"] == pytest.approx(lab["Počet stížností"], **SAME)
    daily = decompose(conn, "total", "D")
    assert daily["visitors"].sum() == pytest.approx(lab["Návštěvnost"], **SAME)
