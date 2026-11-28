"""Rozhraní mechanik.  KONTRAKT (vlastník: Michael).

Zásada: mechanika NIKDY nezapisuje do tabulek ani přímo neubírá tržby. Mění jen "drivery"
(exogenní vstupy) pro daný den. Následky (zásoby, prodeje, stížnosti…) počítají sdílená
obchodní pravidla v engine/rules.py. Díky tomu se mechaniky dají kombinovat a každá nová
mechanika je jen nová úprava driverů, ne nová logika.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np

from story2data.scenario import Event
from story2data.types import Baseline


@dataclass
class DayDrivers:
    """Drivery pro jeden den. Engine je každý den vytvoří s neutrálními hodnotami (1.0 / 0.0)
    a pak na ně postupně pustí všechny aktivní mechaniky."""
    traffic_mult: np.ndarray        # [S]     násobič návštěvnosti
    propensity_mult: np.ndarray     # [S, P]  násobič chuti koupit (na návštěvníka)
    lead_time_extra: np.ndarray     # [K]     dny navíc k dodací lhůtě dodavatele (K = počet dodavatelů)
    competitor_index: np.ndarray    # [R, C]  cenový index konkurence (1.0 = stejně drahá, 0.85 = o 15 % levnější)
    price_mult: np.ndarray = None   # [S, P]  násobič NAŠÍ prodejní ceny (1.0 = ceník); reakci poptávky řeší mechanika

    @classmethod
    def neutral(cls, n_stores: int, n_products: int, n_suppliers: int, n_regions: int, n_categories: int) -> "DayDrivers":
        return cls(
            traffic_mult=np.ones(n_stores),
            propensity_mult=np.ones((n_stores, n_products)),
            lead_time_extra=np.zeros(n_suppliers),
            competitor_index=np.ones((n_regions, n_categories)),
            price_mult=np.ones((n_stores, n_products)),
        )


class Mechanic(Protocol):
    event_type: str

    def apply(self, event: Event, day: int, intensity: float, drivers: DayDrivers, baseline: Baseline) -> None:
        """Uprav `drivers` in-place podle eventu. `intensity` je 0..1 (Event.intensity(day)).
        Volá se jen pro dny, kdy intensity > 0."""
        ...
