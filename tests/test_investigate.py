"""Testy investigate + compare nad syntetickými světy (engine a data vrstva jsou zatím stuby).  Vlastník: Vojta.

Svět: REG1 (ST01, ST02), REG2 (ST03, ST04); CAT01..CAT04 po jednom produktu; SUP01 zásobuje CAT01+CAT02,
SUP02 zásobuje CAT03+CAT04.  Událost (pokud je) začíná dne 45 z 98.  Náhoda jen přes story2data.rng.gen.
"""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta

import pandas as pd
import pytest

from story2data import schema
from story2data.analytics.compare import compare_runs
from story2data.analytics.investigate import investigate
from story2data.rng import gen

START, DAYS, EVENT_DAY = date(2026, 1, 1), 98, 45
STORES = {"ST01": "REG1", "ST02": "REG1", "ST03": "REG2", "ST04": "REG2"}
CATS = ["CAT01", "CAT02", "CAT03", "CAT04"]
PROB = {"CAT01": 0.20, "CAT02": 0.15, "CAT03": 0.15, "CAT04": 0.10}
SUPPLIER = {"CAT01": "SUP01", "CAT02": "SUP01", "CAT03": "SUP02", "CAT04": "SUP02"}
PRODUCT = {c: f"P{i}" for i, c in enumerate(CATS, 1)}
PRICE = {"CAT01": 10.0, "CAT02": 20.0, "CAT03": 15.0, "CAT04": 30.0}


def build_world(supplier_delay=False, price_war=False, campaign=None) -> sqlite3.Connection:
    """campaign = (start_day, end_day) nebo None."""
    conn = sqlite3.connect(":memory:")
    for name in schema.TABLES:
        conn.execute(schema.ddl(name))
    tables = {
        "regions": pd.DataFrame({"region_id": ["REG1", "REG2"], "name": "r"}),
        "categories": pd.DataFrame({"category_id": CATS, "name": "c", "price_sensitivity": "high"}),
        "stores": pd.DataFrame({"store_id": list(STORES), "name": "s", "region_id": list(STORES.values()),
                                "city": "c", "size_m2": 100, "opened_date": "2020-01-01"}),
        "products": pd.DataFrame({"product_id": [PRODUCT[c] for c in CATS], "name": "p", "category_id": CATS,
                                  "supplier_id": [SUPPLIER[c] for c in CATS],
                                  "unit_price": [PRICE[c] for c in CATS], "unit_cost": 5.0}),
    }
    visits, txs, items, inv, pos, dls, comp, checks = [], [], [], [], [], [], [], []
    tid = k = cid = 0
    for d in range(DAYS):
        day = (START + timedelta(days=d)).isoformat()
        after = d >= EVENT_DAY
        for s, reg in STORES.items():
            rng = gen(42, "test_investigate", d, int(s[-2:]))
            mult = 1.0
            if price_war and after and reg == "REG2":
                mult *= 0.8
            if campaign and campaign[0] <= d <= campaign[1]:
                mult *= 1.15
            visitors = int(rng.integers(185, 215) * mult)
            visits.append((day, s, visitors))
            u = rng.random((visitors, 4))
            buys = {}
            for j, c in enumerate(CATS):
                p = PROB[c] * (0.5 if (supplier_delay and after and SUPPLIER[c] == "SUP02") else 1.0)
                buys[c] = u[:, j] < p
            for i in range(visitors):
                lines = [c for c in CATS if buys[c][i]]
                if not lines:
                    continue
                tid += 1
                txs.append((f"T{tid}", day, s, None, sum(PRICE[c] for c in lines), len(lines)))
                items += [(f"T{tid}", n, PRODUCT[c], 1, PRICE[c], PRICE[c]) for n, c in enumerate(lines, 1)]
            for c in CATS:
                out = supplier_delay and after and SUPPLIER[c] == "SUP02"
                inv.append((day, s, PRODUCT[c], 20, 0, 5, 0 if out else 15))
            for sup in ("SUP01", "SUP02"):
                k += 1
                late = 4 if (supplier_delay and after and sup == "SUP02") else 0
                delay = late + int(rng.integers(0, 2))
                promised = START + timedelta(days=d + 2)
                pos.append((f"PO{k}", sup, s, "P1" if sup == "SUP01" else "P3", day, promised.isoformat(), 5))
                dls.append((f"D{k}", f"PO{k}", (promised + timedelta(days=delay)).isoformat(), 5))
            reasons = ["service"] + (["out_of_stock"] * 3 if (supplier_delay and after) else []) + \
                      (["price"] * 3 if (price_war and after and reg == "REG2") else [])
            for r in reasons:
                cid += 1
                comp.append((f"C{cid}", day, s, None, None, r, "t"))
        if d % 7 == 0:
            for reg in ("REG1", "REG2"):
                for c in CATS:
                    idx = 0.85 if (price_war and after and reg == "REG2") else 1.0
                    checks.append((day, reg, c, idx + float(gen(42, "test_cmp", d, int(reg[-1]), int(c[-1])).normal(0, 0.005))))
    tables.update({
        "store_visits_daily": pd.DataFrame(visits, columns=["date", "store_id", "visitors"]),
        "transactions": pd.DataFrame(txs, columns=["transaction_id", "date", "store_id", "customer_id", "total_amount", "n_items"]),
        "transaction_items": pd.DataFrame(items, columns=["transaction_id", "line_no", "product_id", "qty", "unit_price", "line_amount"]),
        "inventory_daily": pd.DataFrame(inv, columns=["date", "store_id", "product_id", "stock_open", "received", "sold", "stock_close"]),
        "purchase_orders": pd.DataFrame(pos, columns=["po_id", "supplier_id", "store_id", "product_id", "order_date", "promised_date", "qty_ordered"]),
        "deliveries": pd.DataFrame(dls, columns=["delivery_id", "po_id", "delivered_date", "qty_delivered"]),
        "complaints": pd.DataFrame(comp, columns=["complaint_id", "date", "store_id", "customer_id", "product_id", "reason", "text"]),
        "competitor_price_checks": pd.DataFrame(checks, columns=["check_date", "region_id", "category_id", "competitor_price_index"]),
    })
    if campaign:
        tables["marketing_campaigns"] = pd.DataFrame([("MK1", "Jarní akce", None,
                                                        (START + timedelta(days=campaign[0])).isoformat(),
                                                        (START + timedelta(days=campaign[1])).isoformat(), "web", 50000.0)],
                                                      columns=["campaign_id", "name", "region_id", "start_date", "end_date", "channel", "budget_czk"])
    for name, df in tables.items():
        df.to_sql(name, conn, if_exists="append", index=False)
    return conn


@pytest.fixture(scope="module")
def worlds():
    return {
        "none": build_world(),
        "supplier": build_world(supplier_delay=True, campaign=(38, 51)),
        "price": build_world(price_war=True, campaign=(38, 51)),
        "campaign": build_world(campaign=(38, 51)),
    }


def top(f):
    return f.hypotheses[0]


def by_cause(f, cause):
    return [h for h in f.hypotheses if h["cause"] == cause]


def test_supplier_delay_world_is_localized_and_explained(worlds):
    f = investigate(worlds["supplier"])
    assert f.symptom and f.symptom.direction == "down" and f.symptom.metric == "revenue"
    assert abs((pd.Timestamp(f.symptom.date) - pd.Timestamp("2026-02-12")).days) <= 14
    cats = {c.group for c in f.localized if c.metric == "conversion" and c.direction == "down" and c.group.startswith("CAT")}
    assert cats == {"CAT03", "CAT04"}
    assert {(m.metric, m.group) for m in f.mechanisms} >= {("delivery_delay", "SUP02"), ("stockout_share", "SUP02")}
    assert top(f)["cause"] == "supplier_delay" and top(f)["entity"] == "SUP02" and top(f)["score"] >= 0.8
    assert [h["entity"] for h in by_cause(f, "supplier_delay")] == ["SUP02"]
    assert not by_cause(f, "competitor_price_war")
    camp = by_cause(f, "marketing_campaign")[0]
    assert camp["score"] < top(f)["score"] and any("nevysvětluje" in a for a in camp["against"])
    assert "delivery_delay|SUP02" in f.series and {"date", "value"} == set(f.series["delivery_delay|SUP02"][0])


def test_price_war_world_finds_region_and_price_index(worlds):
    f = investigate(worlds["price"])
    assert f.symptom and f.symptom.direction == "down"
    assert ("visitors", "REG2") in {(c.metric, c.group) for c in f.localized if c.direction == "down"}
    assert ("competitor_price_index", "REG2") in {(m.metric, m.group) for m in f.mechanisms}
    assert top(f)["cause"] == "competitor_price_war" and top(f)["entity"] == "REG2" and top(f)["score"] >= 0.8
    assert not by_cause(f, "supplier_delay")


def test_campaign_alone_is_not_blamed_for_a_drop(worlds):
    f = investigate(worlds["campaign"])
    assert f.symptom is None or f.symptom.direction == "up"
    assert not by_cause(f, "supplier_delay") and not by_cause(f, "competitor_price_war")
    assert top(f)["cause"] in {"marketing_campaign", "none"}
    assert not f.mechanisms


def test_world_without_event_finds_nothing(worlds):
    f = investigate(worlds["none"])
    assert f.symptom is None and f.localized == [] and f.mechanisms == []
    assert [h["cause"] for h in f.hypotheses] == ["none"] and top(f)["score"] >= 0.8


def test_findings_are_json_serialisable(worlds):
    import dataclasses, json
    json.dumps(dataclasses.asdict(investigate(worlds["supplier"])))


def test_compare_runs_shows_clean_effect(worlds):
    res = compare_runs(worlds["campaign"], worlds["supplier"])  # liší se jen zpožděním SUP02
    m = {x["name"]: x for x in res["metrics"]}
    assert set(m) == {"Tržby celkem", "Návštěvnost", "Konverze", "Průměrný košík",
                      "Dny bez zásob (store×produkt×den)", "Průměrné zpoždění dodávek (dny)", "Počet stížností"}
    assert m["Tržby celkem"]["diff"] < 0 and m["Tržby celkem"]["diff_pct"] < -5
    assert m["Návštěvnost"]["diff"] == 0 and m["Návštěvnost"]["diff_pct"] == 0   # supplier_delay návštěvnost nemění
    assert m["Průměrné zpoždění dodávek (dny)"]["diff"] > 0 and m["Dny bez zásob (store×produkt×den)"]["diff"] > 0
    assert m["Počet stížností"]["diff"] > 0
    assert [r["period"] for r in res["revenue"]] == sorted(r["period"] for r in res["revenue"])
    assert res["revenue"][0]["a"] == res["revenue"][0]["b"]                      # před událostí identické (CRN)
    assert res["revenue"][-1]["b"] < res["revenue"][-1]["a"]
    import json; json.dumps(res)


def test_false_alarm_rate_on_pure_noise_is_low():
    import numpy as np
    from story2data.analytics.changepoint import detect
    idx = pd.date_range("2026-01-05", periods=24, freq="7D")
    hits = sum(detect(pd.Series(100 + gen(1, "fp", i).normal(0, 5, 24), index=idx), "m", "g") is not None
               for i in range(300))
    assert hits / 300 < 0.05
