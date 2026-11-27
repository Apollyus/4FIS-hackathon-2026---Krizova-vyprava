"""Detekce bodu zlomu z dat.  Vlastník: Vojta.  MUST.

Jednoduše a vysvětlitelně: baseline = prvních N týdnů (nebo klouzavé okno), z-score odchylky
+ CUSUM. Žádné těžké knihovny. Parametry pevné pro všechny scénáře (NEladit podle ground truth!).
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass
class Changepoint:
    metric: str            # revenue | visitors | conversion | avg_basket | stock_availability | delivery_delay …
    group: str             # "total", "REG2", "CAT03", …
    date: str              # ISO datum začátku změny
    direction: str         # "down" | "up"
    magnitude_pct: float   # průměrná změna po zlomu vs. před ním
    score: float           # síla signálu (pro řazení)


def detect(series: pd.Series, metric: str, group: str) -> Changepoint | None:
    """series: index = datum/týden, hodnoty = metrika. Vrátí nejvýraznější zlom nebo None."""
    raise NotImplementedError
