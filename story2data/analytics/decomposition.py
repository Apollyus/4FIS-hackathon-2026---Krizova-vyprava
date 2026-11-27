"""Rozklad tržeb – obecná vrstva důkazu, nezávislá na příběhu.  Vlastník: Vojta.  MUST.

  revenue = visitors × conversion × avg_basket
  conversion  = n_transactions / visitors
  avg_basket  = revenue / n_transactions
Po kategoriích:  revenue_c = visitors × (transactions_with_c / visitors) × (revenue_c / transactions_with_c)
Granularita: den nebo týden (default týden – méně šumu), skupiny: total | region | store | category | region×category.

Čte JEN dataset.sqlite (nikdy _truth/).  Týdny jsou pondělí–neděle; neúplné týdny na okrajích
období (období nezačíná v pondělí) se zahazují, jinak by vypadaly jako propad.
Kategorie: `transactions` = počet účtenek obsahujících kategorii, `revenue` = součet řádků té kategorie,
`visitors` = návštěvnost celé sítě (resp. regionu u region×category) – součin tak dává tržby kategorie.
"""
from __future__ import annotations

import sqlite3
from typing import Literal

import pandas as pd

GroupBy = Literal["total", "region", "store", "category", "region_category"]

_COLUMNS = ["period", "group", "revenue", "visitors", "transactions", "conversion", "avg_basket"]


def _daily_store_frame(conn: sqlite3.Connection) -> pd.DataFrame:
    """date, store_id, region_id, visitors, transactions, revenue (po prodejně a dni)."""
    visits = pd.read_sql_query(
        "SELECT v.date AS date, v.store_id AS store_id, s.region_id AS region_id, v.visitors AS visitors "
        "FROM store_visits_daily v JOIN stores s USING (store_id)", conn)
    tx = pd.read_sql_query(
        "SELECT date, store_id, COUNT(*) AS transactions, SUM(total_amount) AS revenue "
        "FROM transactions GROUP BY date, store_id", conn)
    df = visits.merge(tx, on=["date", "store_id"], how="left")
    df[["transactions", "revenue"]] = df[["transactions", "revenue"]].fillna(0.0)
    return df


def _daily_category_frame(conn: sqlite3.Connection) -> pd.DataFrame:
    """date, store_id, region_id, category_id, transactions (s kategorií), revenue (řádky kategorie)."""
    return pd.read_sql_query(
        "SELECT t.date AS date, t.store_id AS store_id, s.region_id AS region_id, p.category_id AS category_id, "
        "       COUNT(DISTINCT t.transaction_id) AS transactions, SUM(i.line_amount) AS revenue "
        "FROM transaction_items i "
        "JOIN transactions t ON t.transaction_id = i.transaction_id "
        "JOIN products p ON p.product_id = i.product_id "
        "JOIN stores s ON s.store_id = t.store_id "
        "GROUP BY t.date, t.store_id, p.category_id", conn)


def _with_period(df: pd.DataFrame, freq: str) -> pd.DataFrame:
    d = pd.to_datetime(df["date"])
    out = df.copy()
    if freq == "D":
        out["period"] = d.dt.strftime("%Y-%m-%d")
    else:  # pondělí daného týdne
        out["period"] = (d - pd.to_timedelta(d.dt.day_of_week, unit="D")).dt.strftime("%Y-%m-%d")
    return out


def _complete_periods(visits_daily: pd.DataFrame, freq: str) -> set[str]:
    """Období, která mají všechny dny (u 'W' 7 různých dat), podle návštěvnosti sítě."""
    v = _with_period(visits_daily[["date"]].drop_duplicates(), freq)
    if freq == "D":
        return set(v["period"])
    counts = v.groupby("period")["date"].nunique()
    return set(counts[counts == 7].index)


def complete_weeks(conn: sqlite3.Connection) -> set[str]:
    """Pondělky úplných týdnů (7 dnů dat) – ať stejnou definici týdne používají i ostatní řady (investigate)."""
    visits = pd.read_sql_query("SELECT DISTINCT date FROM store_visits_daily", conn)
    return _complete_periods(visits, "W")


def week_start(dates: pd.Series) -> pd.Series:
    """ISO datum -> ISO datum pondělí daného týdne."""
    d = pd.to_datetime(dates)
    return (d - pd.to_timedelta(d.dt.day_of_week, unit="D")).dt.strftime("%Y-%m-%d")


def _finish(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    tx = df["transactions"].where(df["transactions"] > 0)
    vis = df["visitors"].where(df["visitors"] > 0)
    df["conversion"] = (df["transactions"] / vis).fillna(0.0)
    df["avg_basket"] = (df["revenue"] / tx).fillna(0.0)
    df["visitors"] = df["visitors"].astype(int)
    df["transactions"] = df["transactions"].astype(int)
    return df[_COLUMNS].sort_values(["group", "period"]).reset_index(drop=True)


def decompose(conn: sqlite3.Connection, by: GroupBy = "total", freq: Literal["D", "W"] = "W") -> pd.DataFrame:
    """-> DataFrame [period, group, revenue, visitors, transactions, conversion, avg_basket]"""
    if by not in ("total", "region", "store", "category", "region_category"):
        raise ValueError(f"neznámé by={by!r}")
    if freq not in ("D", "W"):
        raise ValueError(f"neznámé freq={freq!r}")

    stores_daily = _daily_store_frame(conn)
    keep = _complete_periods(stores_daily, freq)
    sd = _with_period(stores_daily, freq)
    sd = sd[sd["period"].isin(keep)]
    num = ["visitors", "transactions", "revenue"]

    if by in ("total", "region", "store"):
        key = {"total": None, "region": "region_id", "store": "store_id"}[by]
        if key is None:
            g = sd.groupby("period", as_index=False)[num].sum()
            g["group"] = "total"
        else:
            g = sd.groupby(["period", key], as_index=False)[num].sum().rename(columns={key: "group"})
        return _finish(g)

    # kategorie: návštěvnost bereme z nadřazeného celku (síť / region), tržby a účtenky z řádků kategorie
    cd = _with_period(_daily_category_frame(conn), freq)
    cd = cd[cd["period"].isin(keep)]
    cats = sorted(pd.read_sql_query("SELECT category_id FROM categories", conn)["category_id"])

    if by == "category":
        vis = sd.groupby("period", as_index=False)["visitors"].sum()
        agg = cd.groupby(["period", "category_id"], as_index=False)[["transactions", "revenue"]].sum()
        grid = pd.MultiIndex.from_product([sorted(keep), cats], names=["period", "category_id"]).to_frame(index=False)
        g = grid.merge(agg, how="left", on=["period", "category_id"]).merge(vis, on="period")
        g["group"] = g["category_id"]
    else:  # region_category
        regions = sorted(sd["region_id"].unique())
        vis = sd.groupby(["period", "region_id"], as_index=False)["visitors"].sum()
        agg = cd.groupby(["period", "region_id", "category_id"], as_index=False)[["transactions", "revenue"]].sum()
        grid = pd.MultiIndex.from_product(
            [sorted(keep), regions, cats], names=["period", "region_id", "category_id"]).to_frame(index=False)
        g = grid.merge(agg, how="left", on=["period", "region_id", "category_id"]).merge(
            vis, on=["period", "region_id"])
        g["group"] = g["region_id"] + "|" + g["category_id"]
    g[["transactions", "revenue"]] = g[["transactions", "revenue"]].fillna(0.0)
    return _finish(g)
