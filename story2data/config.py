"""Cesty a nastavení. Vlastník: Vojta (integrace)."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNS_DIR = Path(os.getenv("S2D_RUNS_DIR", ROOT / "runs"))
EXAMPLES_DIR = ROOT / "contracts" / "examples"
DATA_DIR = ROOT / "data"                 # statická data (šablony textů stížností, jména…)

TRUTH_SUBDIR = "_truth"                  # NIKDY nezpřístupňovat analytice ani MCP agentovi

# Měřítka: demo musí celé (2 běhy + rozpad na účtenky) doběhnout do ~5 s.
SCALES = {
    "demo": {"max_receipts_per_store_day": 400},
    "full": {"max_receipts_per_store_day": 2000},
}

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "anthropic")      # anthropic | openai | none
LLM_MODEL = os.getenv("LLM_MODEL", "")                     # prázdné = default poskytovatele v llm/client.py
