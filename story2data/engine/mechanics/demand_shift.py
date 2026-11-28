"""Obecný posun poptávky (sezónnost, Black Friday, svátky, počasí, móda…).

Drivery:
  bez category_id: traffic_mult[prodejny v rozsahu] *= 1 + change_pct/100 * intensity
                   (chodí víc/méně lidí, koš se nemění)
  s category_id:   propensity_mult[prodejny, produkty kategorie] *= 1 + change_pct/100 * intensity
                   (lidé chodí stejně, ale tu kategorii kupují víc/méně)
Očekávaná stopa: bez kategorie se hýbe návštěvnost a s ní tržby, konverze drží; s kategorií
se hýbou prodeje kategorie, při velkém nárůstu dojdou zásoby (výpadky vzniknou z pravidel).
"""
from __future__ import annotations

import numpy as np

from story2data.engine.base import DayDrivers
from story2data.engine.mechanics.scope import product_mask, store_mask
from story2data.scenario import Event
from story2data.types import Baseline


class DemandShift:
    event_type = "demand_shift"

    def apply(self, event: Event, day: int, intensity: float, drivers: DayDrivers, baseline: Baseline) -> None:
        factor = max(0.05, 1.0 + event.params["change_pct"] / 100.0 * intensity)
        stores = store_mask(event, baseline)
        if not event.params.get("category_id"):
            drivers.traffic_mult[stores] *= factor
            return
        products = product_mask(event, baseline)
        drivers.propensity_mult[np.ix_(stores, products)] *= factor
