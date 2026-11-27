"""Zpoždění dodavatele.  Vlastník: Michael.  MUST.

Driver: lead_time_extra[k(supplier_id)] += intensity * max_delay_days
Očekávaná stopa (vznikne z pravidel, ne odsud!): delší lhůty u SUP -> nuly na skladě u jeho produktů
-> nižší konverze v jeho kategoriích, návštěvnost ~stabilní -> substituce -> stížnosti se zpožděním.
"""
from story2data.engine.base import DayDrivers
from story2data.scenario import Event
from story2data.types import Baseline


class SupplierDelay:
    event_type = "supplier_delay"

    def apply(self, event: Event, day: int, intensity: float, drivers: DayDrivers, baseline: Baseline) -> None:
        raise NotImplementedError
