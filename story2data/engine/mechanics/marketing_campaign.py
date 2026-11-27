"""Marketingová kampaň (typicky falešná stopa).  Vlastník: Michael.  MUST (jednoduchá).

Driver: traffic_mult[stores v regionu nebo všech] *= 1 + traffic_uplift_pct/100 * intensity
Data vrstva z eventu vyrobí řádek v marketing_campaigns.
"""
from story2data.engine.base import DayDrivers
from story2data.scenario import Event
from story2data.types import Baseline


class MarketingCampaign:
    event_type = "marketing_campaign"

    def apply(self, event: Event, day: int, intensity: float, drivers: DayDrivers, baseline: Baseline) -> None:
        raise NotImplementedError
