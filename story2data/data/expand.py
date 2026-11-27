"""Rozpad denních agregátů na účtenky a záznamy.  Vlastník: Michal.  MUST.

transactions + transaction_items z sim.store_product_daily (sold) a sim.store_daily:
  n_receipts[s,d] = round(sum_p sold[s,p,d] / mean_basket_units)   (mean_basket_units ≈ 3, pevné)
  -> konverze = n_receipts / visitors klesá při výpadcích zásob a drží při poklesu návštěvnosti.
  Kusy rozdělit mezi účtenky náhodně (stream "receipts"), součty MUSÍ sedět s sold přesně.
  ~40 % účtenek má customer_id (věrnostní zákazník z daného store), zbytek NULL.
complaints: z sim.complaints_daily, texty ze šablon data/complaint_templates.json
  ({product_name}, {store_name}, {days}), 15–20 variant na důvod.
Vektorizovat (pandas/numpy). Demo scale: celý rozpad < 2 s.
"""
from __future__ import annotations

import pandas as pd

from story2data.scenario import Scenario
from story2data.types import Baseline, SimResult


def expand_transactions(scenario: Scenario, baseline: Baseline, sim: SimResult) -> tuple[pd.DataFrame, pd.DataFrame]:
    """-> (transactions, transaction_items)"""
    raise NotImplementedError


def expand_complaints(scenario: Scenario, baseline: Baseline, sim: SimResult) -> pd.DataFrame:
    raise NotImplementedError
