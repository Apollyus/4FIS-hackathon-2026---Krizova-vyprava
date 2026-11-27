"""Srovnání dvou běhů (Lab).  Vlastník: Vojta.  MUST.

compare_runs(conn_a, conn_b) -> {"metrics": [{name, a, b, diff, diff_pct}], "revenue": [{period, a, b}]}
Metriky: tržby celkem, návštěvnost, konverze, průměrný košík, dny bez zásob (inventory_daily stock_close=0),
průměrné zpoždění dodávek, počet stížností. Díky CRN je rozdíl čistý efekt změny parametru.

diff = b − a, diff_pct = diff / a × 100 (0, když a == 0 – JSON nesnáší inf).
`revenue` = týdenní tržby obou běhů (úplné týdny; týden, který jeden běh nemá, se bere jako 0).
"""
from __future__ import annotations

import sqlite3

import pandas as pd

from story2data.analytics.decomposition import decompose


def _scalar(conn: sqlite3.Connection, sql: str) -> float:
    v = conn.execute(sql).fetchone()[0]
    return float(v) if v is not None else 0.0


def _metrics(conn: sqlite3.Connection) -> dict[str, float]:
    revenue = _scalar(conn, "SELECT SUM(total_amount) FROM transactions")
    visitors = _scalar(conn, "SELECT SUM(visitors) FROM store_visits_daily")
    n_tx = _scalar(conn, "SELECT COUNT(*) FROM transactions")
    return {
        "Tržby celkem": revenue,
        "Návštěvnost": visitors,
        "Konverze": n_tx / visitors if visitors else 0.0,
        "Průměrný košík": revenue / n_tx if n_tx else 0.0,
        "Dny bez zásob (store×produkt×den)": _scalar(conn, "SELECT COUNT(*) FROM inventory_daily WHERE stock_close = 0"),
        "Průměrné zpoždění dodávek (dny)": _scalar(
            conn, "SELECT AVG(julianday(d.delivered_date) - julianday(o.promised_date)) "
                  "FROM deliveries d JOIN purchase_orders o ON o.po_id = d.po_id"),
        "Počet stížností": _scalar(conn, "SELECT COUNT(*) FROM complaints"),
    }


def compare_runs(conn_a: sqlite3.Connection, conn_b: sqlite3.Connection) -> dict:
    ma, mb = _metrics(conn_a), _metrics(conn_b)
    metrics = []
    for name in ma:
        a, b = ma[name], mb[name]
        diff = b - a
        metrics.append({"name": name, "a": round(a, 4), "b": round(b, 4), "diff": round(diff, 4),
                        "diff_pct": round(diff / a * 100.0, 2) if a else 0.0})

    ra = decompose(conn_a, "total", "W").set_index("period")["revenue"]
    rb = decompose(conn_b, "total", "W").set_index("period")["revenue"]
    both = pd.concat([ra.rename("a"), rb.rename("b")], axis=1).sort_index().fillna(0.0)
    revenue = [{"period": str(p), "a": round(float(r.a), 2), "b": round(float(r.b), 2)} for p, r in both.iterrows()]
    return {"metrics": metrics, "revenue": revenue}
