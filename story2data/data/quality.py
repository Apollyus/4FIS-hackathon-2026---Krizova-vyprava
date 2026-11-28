"""Záměrné chyby v exportovaných datech (Scenario.data_issues) – na úlohy typu „vyčisti data“.

Aplikuje se až na hotové tabulky (po simulaci), na kopie – baseline ani ground truth se nemění.
Chyby nesmí rozbít integritu, kterou hlídají kontroly (validate.py): primární a cizí klíče zůstávají,
duplicitní zákazník dostane nové ID a nikdo na něj neodkazuje, prázdné jsou jen popisné sloupce.

  duplicate_customers_pct – kopie zákazníka s novým ID (stejný domovský obchod a segment, posunuté datum registrace)
  missing_values_pct      – prázdné hodnoty v customers.segment, stores.city
  typos_pct               – překlepy (prohozená/vynechaná/zdvojená písmena) v products.name a stores.city

Co se kde pokazilo, vrací `describe_issues` – jde do ground truth (_truth/), ne do datasetu.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from story2data.rng import gen
from story2data.scenario import Scenario

_KEY_DUP, _KEY_MISSING, _KEY_TYPO = 1, 2, 3
MISSING_COLUMNS = {"customers": ["segment"], "stores": ["city"]}
TYPO_COLUMNS = {"products": ["name"], "stores": ["city"]}


def _pick(g: np.random.Generator, n: int, pct: float) -> np.ndarray:
    """Indexy řádků k pokažení: zaokrouhlený podíl, aspoň 1 když pct > 0 a tabulka není prázdná."""
    k = min(n, max(1, round(n * pct / 100))) if pct > 0 and n else 0
    return np.sort(g.choice(n, size=k, replace=False)) if k else np.array([], dtype=int)


def _typo(word: str, g: np.random.Generator) -> str:
    letters = [i for i, c in enumerate(word) if c.isalpha()]
    if len(letters) < 3:
        return word
    i = letters[int(g.integers(1, len(letters) - 1))]      # ne první písmeno, ať jde poznat původ
    kind = int(g.integers(3))
    if kind == 0 and i + 1 < len(word):                     # prohození sousedních písmen
        return word[:i] + word[i + 1] + word[i] + word[i + 2:]
    if kind == 1:                                           # vynechané písmeno
        return word[:i] + word[i + 1:]
    return word[:i] + word[i] + word[i:]                    # zdvojené písmeno


def apply_data_issues(tables: dict[str, pd.DataFrame], scenario: Scenario) -> dict[str, pd.DataFrame]:
    issues = scenario.data_issues
    if issues is None or not issues.any():
        return tables
    out = dict(tables)
    seed = scenario.seed

    if issues.duplicate_customers_pct and "customers" in out:
        cust = out["customers"]
        g = gen(seed, "data_issues", _KEY_DUP)
        rows = _pick(g, len(cust), issues.duplicate_customers_pct)
        dup = cust.iloc[rows].copy()
        width = max(len(str(x)) for x in cust["customer_id"]) - 1
        start = len(cust) + 1
        dup["customer_id"] = [f"C{start + i:0{width}d}" for i in range(len(dup))]
        if "joined_date" in dup:                            # registrace podruhé, o pár dní později
            shift = pd.to_timedelta(g.integers(1, 120, size=len(dup)), unit="D")
            dup["joined_date"] = (pd.to_datetime(dup["joined_date"]) + shift).dt.date
        out["customers"] = pd.concat([cust, dup], ignore_index=True)

    if issues.missing_values_pct:
        for t, cols in MISSING_COLUMNS.items():
            if t not in out:
                continue
            df = out[t].copy()
            for j, col in enumerate(cols):
                g = gen(seed, "data_issues", _KEY_MISSING, j, len(t))
                rows = _pick(g, len(df), issues.missing_values_pct)
                df[col] = df[col].astype(object)
                df.loc[df.index[rows], col] = None
            out[t] = df

    if issues.typos_pct:
        for t, cols in TYPO_COLUMNS.items():
            if t not in out:
                continue
            df = out[t].copy()
            for j, col in enumerate(cols):
                g = gen(seed, "data_issues", _KEY_TYPO, j, len(t))
                rows = _pick(g, len(df), issues.typos_pct)
                vals = df[col].to_numpy(dtype=object).copy()
                for r in rows:
                    if isinstance(vals[r], str):
                        vals[r] = _typo(vals[r], g)
                df[col] = vals
            out[t] = df
    return out


def describe_issues(scenario: Scenario, tables_before: dict[str, pd.DataFrame]) -> dict | None:
    """Pro ground truth: kolik řádků čeho bylo pokaženo (z čistých tabulek, stejná náhoda jako apply)."""
    issues = scenario.data_issues
    if issues is None or not issues.any():
        return None
    after = apply_data_issues(tables_before, scenario)
    out: dict = {"settings": issues.model_dump()}
    if "customers" in tables_before:
        n0 = len(tables_before["customers"])
        out["duplicate_customer_ids"] = list(after["customers"]["customer_id"].iloc[n0:])
    missing, typos = {}, {}
    for t, cols in MISSING_COLUMNS.items():
        for col in cols:
            if t in after:
                missing[f"{t}.{col}"] = int(after[t][col].isna().sum() - tables_before[t][col].isna().sum())
    for t, cols in TYPO_COLUMNS.items():
        for col in cols:
            if t in after:
                a, b = after[t][col].astype(str), tables_before[t][col].astype(str)
                typos[f"{t}.{col}"] = int(((a != b) & after[t][col].notna()).sum())
    out["missing_values"], out["typos"] = missing, typos
    return out
