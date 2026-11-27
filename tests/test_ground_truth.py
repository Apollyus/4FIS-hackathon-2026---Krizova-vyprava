"""Testy ground truth a kontrafaktuálu nad ručně vyrobenými SimResult.  Vlastník: Vojta.

Syntetický svět: 3 prodejny (REG1, REG1, REG2), 2 kategorie (CAT01/SUP01, CAT02/SUP02), 60 dní.
Příčina: SUP02 od dne 30 zpožďuje, tržby CAT02 klesnou na polovinu. Kampaň (decoy) je v obou bězích stejná.
"""
from __future__ import annotations

import glob
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from story2data.analytics.counterfactual import counterfactual_series
from story2data.evaluation.ground_truth import build_ground_truth, verify_crn, write_ground_truth
from story2data.rng import gen
from story2data.scenario import Event, Scenario
from story2data.types import SimResult

DAYS, CAUSE_DAY = 60, 30
STORES = ["ST01", "ST02", "ST03"]
PRODUCTS = {"P1": "CAT01", "P2": "CAT02"}


def _baseline():
    return SimpleNamespace(
        stores=pd.DataFrame({"store_id": STORES, "region_id": ["REG1", "REG1", "REG2"]}),
        categories=pd.DataFrame({"category_id": ["CAT01", "CAT02"], "price_sensitivity": ["low", "high"]}),
        products=pd.DataFrame({"product_id": list(PRODUCTS), "category_id": list(PRODUCTS.values()),
                               "supplier_id": ["SUP01", "SUP02"]}),
    )


def _scenario(with_cause: bool = True) -> Scenario:
    events = [Event(event_id="E2", type="marketing_campaign", role="decoy", start_day=10, duration_days=5,
                    params={"traffic_uplift_pct": 8})]
    if with_cause:
        events.insert(0, Event(event_id="E1", type="supplier_delay", role="cause", start_day=CAUSE_DAY,
                               params={"supplier_id": "SUP02", "max_delay_days": 6}))
    return Scenario(scenario_id="t", period={"start": "2026-01-01", "days": DAYS}, events=events)


def _sim(effect: bool) -> SimResult:
    rows, visits, pos, dls, comp = [], [], [], [], []
    k = 0
    for d in range(DAYS):
        hit = effect and d >= CAUSE_DAY
        for s in STORES:
            rng = gen(42, "test_gt", d, int(s[-2:]))
            vis, noise = int(rng.integers(180, 220)), rng.random(2)
            visits.append((d, s, vis))
            for i, p in enumerate(PRODUCTS):
                sold = 10.0 + 4 * noise[i]
                price = 10.0 * (i + 1)
                if p == "P2" and hit:
                    sold *= 0.5
                stock_close = 0 if (p == "P2" and effect and d >= CAUSE_DAY + 3) else 20
                rows.append((d, s, p, sold, sold, 0.0, 0.0, 20, 0, stock_close, price, sold * price))
            k += 1
            promised = d + 2
            delay = 3 if (effect and d >= CAUSE_DAY) else 0
            pos.append((f"PO{k}", "SUP02", s, "P2", d, promised, 5))
            dls.append((f"D{k}", f"PO{k}", promised + delay, 5))
            comp.append((d, s, None, "out_of_stock", 2 + (3 if hit else 0)))
    sp = pd.DataFrame(rows, columns=["day", "store_id", "product_id", "demand", "sold", "lost", "substituted_in",
                                     "stock_open", "received", "stock_close", "unit_price", "revenue"])
    return SimResult(
        store_product_daily=sp,
        store_daily=pd.DataFrame(visits, columns=["day", "store_id", "visitors"]),
        purchase_orders=pd.DataFrame(pos, columns=["po_id", "supplier_id", "store_id", "product_id", "order_day",
                                                   "promised_day", "qty_ordered"]),
        deliveries=pd.DataFrame(dls, columns=["delivery_id", "po_id", "delivered_day", "qty_delivered"]),
        competitor_prices=pd.DataFrame(columns=["day", "region_id", "category_id", "competitor_price_index"]),
        complaints_daily=pd.DataFrame(comp, columns=["day", "store_id", "product_id", "reason", "count"]),
        drivers=pd.DataFrame(columns=["day", "entity_type", "entity_id", "driver", "value"]),
    )


@pytest.fixture(scope="module")
def truth():
    return build_ground_truth(_scenario(), _baseline(), _sim(True), _sim(False))


def test_crn_verified_and_detects_broken_crn():
    assert verify_crn(_scenario(), _sim(True), _sim(False)) is True
    broken = _sim(False)
    broken.store_product_daily.loc[0, "sold"] += 1.0                       # rozdíl před příčinou
    assert verify_crn(_scenario(), _sim(True), broken) is False


def test_events_describe_scope_without_cheating(truth):
    e1, e2 = truth.events
    assert e1["event_id"] == "E1" and e1["role"] == "cause" and e1["entity"] == "SUP02"
    assert e1["start_date"] == "2026-01-31" and e1["end_date"] is None
    assert e1["affected_categories"] == ["CAT02"] and len(e1["affected_stores"]) == 3
    assert e2["role"] == "decoy" and e2["end_date"] == "2026-01-15"


def test_propagation_first_effect_dates_and_lags(truth):
    by_metric = {p["metric"]: p for p in truth.propagation}
    assert set(by_metric) == {"delivery_delay", "stockout_rate", "visitors", "conversion", "revenue", "complaints"}
    assert by_metric["revenue"]["first_effect_date"] == "2026-01-31" and by_metric["revenue"]["lag_days"] == 0
    assert by_metric["delivery_delay"]["lag_days"] == 5                     # objednávka dne 30 (slib den 32) dorazí den 35
    assert by_metric["stockout_rate"]["lag_days"] == 3
    assert by_metric["complaints"]["lag_days"] == 0
    assert by_metric["visitors"]["first_effect_date"] is None               # návštěvnost se nezměnila


def test_counterfactual_gap_is_clean_effect(truth):
    cf = truth.counterfactual
    assert cf["crn_verified"] is True
    assert cf["gap_abs"] < 0 and cf["revenue_actual"] < cf["revenue_cf"]
    assert cf["by_category"]["CAT01"]["gap_abs"] == pytest.approx(0.0)
    assert cf["by_category"]["CAT02"]["gap_pct"] == pytest.approx(-25.0, abs=2.0)   # půlka období, tržby poloviční
    assert sum(r["gap_abs"] for r in cf["by_region"].values()) == pytest.approx(cf["gap_abs"], abs=0.05)
    assert sum(r["gap_abs"] for r in cf["by_category"].values()) == pytest.approx(cf["gap_abs"], abs=0.05)


def test_no_cause_means_zero_gap_and_no_propagation():
    t = build_ground_truth(_scenario(False), _baseline(), _sim(False), _sim(False))
    assert t.propagation == [] and t.counterfactual["gap_abs"] == 0 and t.counterfactual["crn_verified"] is True


def test_write_and_read_back(tmp_path: Path):
    write_ground_truth(tmp_path / "_truth", _scenario(), _baseline(), _sim(True), _sim(False))
    assert (tmp_path / "_truth" / "ground_truth.json").exists()
    reg = counterfactual_series(tmp_path, "region")
    assert list(reg.columns) == ["date", "group", "revenue_actual", "revenue_cf", "gap_abs", "gap_pct"]
    assert set(reg["group"]) == {"REG1", "REG2"} and len(reg) == 2 * DAYS
    tot = counterfactual_series(tmp_path, "total")
    assert len(tot) == DAYS and (tot[tot["date"] < "2026-01-31"]["gap_abs"].abs() < 1e-9).all()  # CRN: před příčinou nulový rozdíl
    assert tot["gap_abs"].iloc[-1] < 0
    with pytest.raises(ValueError):
        counterfactual_series(tmp_path, "bogus")
    with pytest.raises(FileNotFoundError):
        counterfactual_series(tmp_path / "nope", "total")


def test_analytics_never_reads_truth():
    """Jen counterfactual.py smí sáhnout na _truth/; zbytek analytiky ani MCP nesmí ani importovat evaluation."""
    allowed = {"counterfactual.py"}
    for f in glob.glob("story2data/analytics/*.py") + ["story2data/mcp_server.py"]:
        if Path(f).name in allowed:
            continue
        src = Path(f).read_text(encoding="utf-8")
        for needle in ("TRUTH_SUBDIR", '"_truth"', "'_truth'", "story2data.evaluation", "ground_truth.json"):
            assert needle not in src, (f, needle)
