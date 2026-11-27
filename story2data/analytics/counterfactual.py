"""Kontrafaktuální srovnání ("odhalení pravdy").  Vlastník: Vojta.  MUST.

Čte runs/<id>/_truth/ground_truth.json -> counterfactual. Zobrazuje se až po vyšetřování.
Formulace v UI: "Ve světě, který jsme vytvořili, způsobila událost X pokles o Y % oproti
stejnému světu bez ní." (nikdy netvrdit, že jde o skutečnou firmu)

Jediný modul analytiky, který smí číst `_truth/` – a to jen `counterfactual_daily.csv`, který
vyrobil `evaluation.ground_truth.write_ground_truth`.  `investigate` a MCP ho nikdy nevolají.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from story2data.config import TRUTH_SUBDIR

_COLUMNS = ["date", "group", "revenue_actual", "revenue_cf", "gap_abs", "gap_pct"]
_BY = ("total", "region", "category", "store")


def counterfactual_series(run_dir: Path, by: str = "total") -> pd.DataFrame:
    """-> [date, group, revenue_actual, revenue_cf, gap_abs, gap_pct]"""
    if by not in _BY:
        raise ValueError(f"neznámé by={by!r}, povoleno: {', '.join(_BY)}")
    path = Path(run_dir) / TRUTH_SUBDIR / "counterfactual_daily.csv"
    if not path.exists():
        raise FileNotFoundError(f"{path} neexistuje – běh nemá kontrafaktuál (spusť pipeline.run)")
    df = pd.read_csv(path)
    return df[df["by"] == by][_COLUMNS].reset_index(drop=True)
