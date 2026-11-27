"""Testy analytiky nad ručně vyrobeným SQLite (ostatní moduly jsou zatím stuby).  Vlastník: Vojta.

Syntetický svět: 2 regiony, 3 prodejny, 2 kategorie; od dne 42 klesne šance koupit CAT02 na polovinu
(simuluje výpadek dodavatele). Náhoda jen přes story2data.rng.gen.
"""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from story2data import schema
from story2data.analytics.changepoint import detect
from story2data.analytics.decomposition import decompose
from story2data.rng import gen

START = date(2026, 1, 1)  # čtvrtek -> první i poslední týden jsou neúplné
DAYS = 77                 # 11 týdnů
DROP_DAY = 42


def _build_db(drop: bool = True) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    for name in schema.TABLES:
        conn.execute(schema.ddl(name))
    stores = pd.DataFrame({"store_id": ["ST01", "ST02", "ST03"], "name": "s", "region_id": ["REG1", "REG1", "REG2"],
                           "city": "c", "size_m2": 100, "opened_date": "2020-01-01"})
    cats = pd.DataFrame({"category_id": ["CAT01", "CAT02"], "name": "c", "price_sensitivity": "low"})
    regions = pd.DataFrame({"region_id": ["REG1", "REG2"], "name": "r"})
    products = pd.DataFrame({"product_id": ["P1", "P2"], "name": "p", "category_id": ["CAT01", "CAT02"],
                             "supplier_id": "SUP01", "unit_price": [10.0, 20.0], "unit_cost": 5.0})
    for n, df in [("regions", regions), ("categories", cats), ("stores", stores), ("products", products)]:
        df.to_sql(n, conn, if_exists="append", index=False)

    visits, txs, items = [], [], []
    tid = 0
    for d in range(DAYS):
        day = (START + timedelta(days=d)).isoformat()
        for s in stores["store_id"]:
            rng = gen(42, "test_analytics", d, int(s[-2:]))
            visitors = int(rng.integers(180, 220))
            visits.append((day, s, visitors))
            u = rng.random((visitors, 2))
            p2 = 0.15 * (0.5 if (drop and d >= DROP_DAY) else 1.0)
            buys1, buys2 = u[:, 0] < 0.30, u[:, 1] < p2
            for b1, b2 in zip(buys1, buys2):
                if not (b1 or b2):
                    continue
                tid += 1
                lines = [("P1", 10.0)] * int(b1) + [("P2", 20.0)] * int(b2)
                txs.append((f"T{tid}", day, s, None, float(sum(a for _, a in lines)), len(lines)))
                for n, (p, a) in enumerate(lines, 1):
                    items.append((f"T{tid}", n, p, 1, a, a))
    pd.DataFrame(visits, columns=["date", "store_id", "visitors"]).to_sql("store_visits_daily", conn, if_exists="append", index=False)
    pd.DataFrame(txs, columns=["transaction_id", "date", "store_id", "customer_id", "total_amount", "n_items"]).to_sql(
        "transactions", conn, if_exists="append", index=False)
    pd.DataFrame(items, columns=["transaction_id", "line_no", "product_id", "qty", "unit_price", "line_amount"]).to_sql(
        "transaction_items", conn, if_exists="append", index=False)
    return conn


@pytest.fixture(scope="module")
def conn():
    return _build_db()


# ---------------- decompose ----------------

@pytest.mark.parametrize("by", ["total", "region", "store", "category", "region_category"])
def test_identity_revenue_equals_visitors_x_conversion_x_basket(conn, by):
    df = decompose(conn, by, "W")
    assert list(df.columns) == ["period", "group", "revenue", "visitors", "transactions", "conversion", "avg_basket"]
    assert len(df) > 0
    np.testing.assert_allclose(df["revenue"], df["visitors"] * df["conversion"] * df["avg_basket"], rtol=1e-9)


def test_total_matches_sql_and_drops_partial_weeks(conn):
    df = decompose(conn, "total", "W")
    assert df["period"].iloc[0] == "2026-01-05"             # první neúplný týden (1.–4. 1.) vypadl
    assert len(df) == 10                                     # 11 týdnů dat, 1. a poslední neúplný -> 10 (viz DAYS)
    first, last = df["period"].iloc[0], df["period"].iloc[-1]
    end = (pd.Timestamp(last) + pd.Timedelta(days=6)).strftime("%Y-%m-%d")
    sql = conn.execute("SELECT SUM(total_amount) FROM transactions WHERE date BETWEEN ? AND ?", (first, end)).fetchone()[0]
    assert df["revenue"].sum() == pytest.approx(sql)


def test_category_and_region_slices_add_up_to_total(conn):
    total = decompose(conn, "total", "W").set_index("period")["revenue"]
    for by in ("region", "store", "category"):
        s = decompose(conn, by, "W").groupby("period")["revenue"].sum()
        pd.testing.assert_series_equal(s, total, check_names=False, rtol=1e-9)
    rc = decompose(conn, "region_category", "W").groupby("period")["revenue"].sum()
    pd.testing.assert_series_equal(rc, total, check_names=False, rtol=1e-9)
    assert set(decompose(conn, "region_category", "W")["group"]) == {f"{r}|{c}" for r in ("REG1", "REG2") for c in ("CAT01", "CAT02")}


def test_daily_frequency_keeps_all_days(conn):
    assert len(decompose(conn, "total", "D")) == DAYS


def test_invalid_args(conn):
    with pytest.raises(ValueError):
        decompose(conn, "nope")  # type: ignore[arg-type]


# ---------------- detect ----------------

def _weekly(values) -> pd.Series:
    return pd.Series(values, index=pd.date_range("2026-01-05", periods=len(values), freq="7D"))


def test_detect_finds_conversion_drop_in_affected_category_only(conn):
    cat = decompose(conn, "category", "W")
    hit = detect(cat[cat["group"] == "CAT02"].set_index("period")["conversion"], "conversion", "CAT02")
    assert hit is not None and hit.direction == "down" and hit.group == "CAT02"
    assert abs((pd.Timestamp(hit.date) - pd.Timestamp("2026-02-12")).days) <= 7
    assert -60 < hit.magnitude_pct < -35                      # skutečný pokles je ~50 %
    assert detect(cat[cat["group"] == "CAT01"].set_index("period")["conversion"], "conversion", "CAT01") is None


def test_detect_finds_nothing_in_world_without_event():
    c = _build_db(drop=False)
    for by in ("total", "category", "region"):
        df = decompose(c, by, "W")
        for g, part in df.groupby("group"):
            for metric in ("revenue", "visitors", "conversion", "avg_basket"):
                assert detect(part.set_index("period")[metric], metric, g) is None, (by, g, metric)


def test_detect_up_and_down_and_flat_and_short():
    rng = gen(42, "test_detect", 1)
    noise = rng.normal(0, 1.0, 24)
    base = 100 + noise
    up = base.copy(); up[12:] += 20
    down = base.copy(); down[12:] -= 20
    r_up, r_down = detect(_weekly(up), "revenue", "total"), detect(_weekly(down), "revenue", "total")
    assert r_up and r_up.direction == "up" and abs((pd.Timestamp(r_up.date) - _weekly(up).index[12]).days) <= 14
    assert r_down and r_down.direction == "down"
    assert detect(_weekly(base), "revenue", "total") is None
    assert detect(_weekly(base[:7]), "revenue", "total") is None


def test_detect_transient_bump_is_reported_with_its_own_magnitude():
    x = np.full(24, 100.0); x += gen(42, "test_detect", 2).normal(0, 1.0, 24)
    x[10:12] += 15                                            # krátká kampaň, pak návrat
    r = detect(_weekly(x), "visitors", "total")
    assert r and r.direction == "up" and 8 < r.magnitude_pct < 20


def test_detect_zero_baseline_does_not_blow_up():
    x = np.zeros(20); x[12:] = 0.3                            # podíl nulových zásob 0 -> 30 %
    r = detect(_weekly(x), "stockout_share", "SUP03")
    assert r and r.direction == "up" and np.isfinite(r.magnitude_pct)
