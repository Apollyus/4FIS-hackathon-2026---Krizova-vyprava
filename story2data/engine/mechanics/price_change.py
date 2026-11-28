"""Změna naší prodejní ceny (sleva, výprodej, zdražení).

Drivery (prodejny × produkty v rozsahu):
  price_mult *= 1 + change_pct/100                      – skokem, náběh se ignoruje (ceny jsou diskrétní,
                                                          v datech musí sedět s tabulkou price_changes)
  propensity_mult *= (1 + change_pct/100) ** (−elasticita)   – elasticita podle cenové citlivosti kategorie
Očekávaná stopa: sleva = víc kusů, nižší cena na účtence, tržby podle elasticity; zdražení naopak.
"""
from __future__ import annotations

import numpy as np

from story2data.engine.base import DayDrivers
from story2data.engine.mechanics.scope import product_mask, store_mask
from story2data.scenario import Event
from story2data.types import Baseline

ELASTICITY = {"high": 2.0, "medium": 1.2, "low": 0.5}     # |cenová elasticita poptávky|


class PriceChange:
    event_type = "price_change"

    def apply(self, event: Event, day: int, intensity: float, drivers: DayDrivers, baseline: Baseline) -> None:
        factor = max(0.1, 1.0 + event.params["change_pct"] / 100.0)
        stores, products = store_mask(event, baseline), product_mask(event, baseline)
        cat_el = dict(zip(baseline.categories["category_id"],
                          baseline.categories["price_sensitivity"].map(ELASTICITY).fillna(1.0)))
        el = baseline.products["category_id"].map(cat_el).to_numpy(dtype=float)[products]
        idx = np.ix_(stores, products)
        drivers.price_mult[idx] *= factor
        drivers.propensity_mult[idx] *= factor ** (-el)[None, :]
