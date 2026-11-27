"""Srovnání dvou běhů (Lab).  Vlastník: Vojta.  MUST.

compare_runs(conn_a, conn_b) -> {"metrics": [{name, a, b, diff, diff_pct}], "revenue": [{period, a, b}]}
Metriky: tržby celkem, návštěvnost, konverze, průměrný košík, dny bez zásob (inventory_daily stock_close=0),
průměrné zpoždění dodávek, počet stížností. Díky CRN je rozdíl čistý efekt změny parametru.
"""
from __future__ import annotations

import sqlite3


def compare_runs(conn_a: sqlite3.Connection, conn_b: sqlite3.Connection) -> dict:
    raise NotImplementedError
