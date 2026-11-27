"""Cenová válka konkurenta.  Vlastník: Michael.  MUST.

Drivery (jen region params.region_id):
  competitor_index[r, :] klesne o price_cut_pct * intensity u cenově citlivých kategorií (high plně, medium napůl, low ~0)
  traffic_mult[stores v regionu] *= (1 - elasticita_návštěvnosti * cut)      – část zákazníků odejde
  propensity_mult[stores v regionu, produkty citlivých kategorií] *= (1 - elasticita_nákupu * cut)
Očekávaná stopa: návštěvnost v regionu klesá, konverze celkově ~drží, v citlivých kategoriích klesá mírně
(záměrný překryv se supplier_delay, aby test nebyl volba ze dvou možností).
"""
import numpy as np

from story2data.engine.base import DayDrivers
from story2data.scenario import Event
from story2data.types import Baseline

# ladicí konstanty
SENSITIVITY_WEIGHT = {"high": 1.0, "medium": 0.5, "low": 0.1}
TRAFFIC_ELASTICITY = 0.8      # sleva 15 % -> o 12 % méně návštěvníků
PURCHASE_ELASTICITY = 0.5     # sleva 15 % -> o 7,5 % menší nákup v citlivých kategoriích


class CompetitorPriceWar:
    event_type = "competitor_price_war"

    def apply(self, event: Event, day: int, intensity: float, drivers: DayDrivers, baseline: Baseline) -> None:
        region = event.params["region_id"]
        r = np.nonzero((baseline.regions["region_id"] == region).to_numpy())[0]
        if not len(r):
            raise ValueError(f"event {event.event_id}: region {region} neexistuje")
        cut = event.params["price_cut_pct"] / 100.0 * intensity
        weight = baseline.categories["price_sensitivity"].map(SENSITIVITY_WEIGHT).to_numpy(dtype=float)
        category_weight = dict(zip(baseline.categories["category_id"], weight))
        product_weight = baseline.products["category_id"].map(category_weight).to_numpy(dtype=float)
        stores = (baseline.stores["region_id"] == region).to_numpy()

        drivers.competitor_index[r[0], :] *= 1.0 - cut * weight
        drivers.traffic_mult[stores] *= 1.0 - TRAFFIC_ELASTICITY * cut
        drivers.propensity_mult[stores] *= 1.0 - PURCHASE_ELASTICITY * cut * product_weight
