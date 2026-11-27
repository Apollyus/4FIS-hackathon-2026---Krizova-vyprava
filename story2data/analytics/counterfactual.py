"""Kontrafaktuální srovnání ("odhalení pravdy").  Vlastník: Vojta.  MUST.

Čte runs/<id>/_truth/ground_truth.json -> counterfactual. Zobrazuje se až po vyšetřování.
Formulace v UI: "Ve světě, který jsme vytvořili, způsobila událost X pokles o Y % oproti
stejnému světu bez ní." (nikdy netvrdit, že jde o skutečnou firmu)
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd


def counterfactual_series(run_dir: Path, by: str = "total") -> pd.DataFrame:
    """-> [date, group, revenue_actual, revenue_cf, gap_abs, gap_pct]"""
    raise NotImplementedError
