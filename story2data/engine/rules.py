"""Sdílená obchodní pravidla (následky driverů).  Vlastník: Michael.

Tady je veškerá kauzalita. Mechaniky jen mění drivery (engine/base.py).
Detailní specifikace pravidel: docs/tasks/01_michael_engine.md, sekce "Obchodní pravidla".
"""
from __future__ import annotations

# Doporučené funkce (vektorizované, numpy, bez for cyklů přes store/product):
#   traffic(day, drivers, baseline, rng) -> visitors[S]
#   demand(visitors, drivers, baseline, rng) -> demand[S,P]
#   sell(demand, available, baseline, rng) -> sold[S,P], lost[S,P], substituted_in[S,P]
#   replenish(day, stock_position, drivers, baseline, rng) -> nové objednávky + plán příjmů
#   complaints(day, lost, visitors, rng) -> počty [S] po důvodech (se zpožděním)
#   competitor_prices(day, drivers, rng) -> index[R,C]
