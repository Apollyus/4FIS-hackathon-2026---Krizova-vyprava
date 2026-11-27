"""Cenová válka konkurenta.  Vlastník: Michael.  MUST.

Drivery (jen region params.region_id):
  competitor_index[r, :] klesne o price_cut_pct * intensity u cenově citlivých kategorií (high plně, medium napůl, low ~0)
  traffic_mult[stores v regionu] *= (1 - elasticita_návštěvnosti * cut)      – část zákazníků odejde
  propensity_mult[stores v regionu, produkty citlivých kategorií] *= (1 - elasticita_nákupu * cut)
Očekávaná stopa: návštěvnost v regionu klesá, konverze celkově ~drží, v citlivých kategoriích klesá mírně
(záměrný překryv se supplier_delay, aby test nebyl volba ze dvou možností).
"""
from story2data.engine.base import DayDrivers
from story2data.scenario import Event
from story2data.types import Baseline


class CompetitorPriceWar:
    event_type = "competitor_price_war"

    def apply(self, event: Event, day: int, intensity: float, drivers: DayDrivers, baseline: Baseline) -> None:
        raise NotImplementedError
