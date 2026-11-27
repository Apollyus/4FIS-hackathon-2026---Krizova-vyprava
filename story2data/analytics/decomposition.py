"""Rozklad tržeb – obecná vrstva důkazu, nezávislá na příběhu.  Vlastník: Vojta.  MUST.

  revenue = visitors × conversion × avg_basket
  conversion  = n_transactions / visitors
  avg_basket  = revenue / n_transactions
Po kategoriích:  revenue_c = visitors × (transactions_with_c / visitors) × (revenue_c / transactions_with_c)
Granularita: den nebo týden (default týden – méně šumu), skupiny: total | region | store | category | region×category.
"""
from __future__ import annotations

import sqlite3
from typing import Literal

import pandas as pd

GroupBy = Literal["total", "region", "store", "category", "region_category"]


def decompose(conn: sqlite3.Connection, by: GroupBy = "total", freq: Literal["D", "W"] = "W") -> pd.DataFrame:
    """-> DataFrame [period, group, revenue, visitors, transactions, conversion, avg_basket]"""
    raise NotImplementedError
