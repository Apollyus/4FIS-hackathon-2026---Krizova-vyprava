"""Hodnocení odpovědi agenta (nebo studenta) vůči ground truth.  Vlastník: Vojta.  SHOULD.

Formát odpovědi agenta (KONTRAKT, viz docs/CONTRACT.md §8):
{
  "primary_cause": {"type": "supplier_delay" | "competitor_price_war" | "none" | "other", "entity": "SUP03"},
  "start_date": "2026-03-02",
  "affected": {"categories": ["CAT02"], "regions": [], "stores": []},
  "impact_estimate_pct": 12.5,
  "evidence": [{"claim": "…", "sql": "SELECT …"}],
  "alternatives_rejected": [{"hypothesis": "marketing_campaign", "reason": "…"}],
  "confidence": 0.8
}
Váhy: typ příčiny 30, entita 20, načasování (±7 dní = plně, ±14 = půl) 15, rozsah (Jaccard) 20,
důkazy 15 (SQL se spustí read-only nad dataset.sqlite a musí vrátit řádky).
Scénář "no_event": správně = type "none".
"""
from __future__ import annotations

from pathlib import Path


def score(answer: dict, run_dir: Path) -> dict:
    """-> {"total": 0..100, "breakdown": {...}, "notes": [...]}"""
    raise NotImplementedError
