"""Společný výběr rozsahu obecných mechanik: region a kategorie (None = vše)."""
from __future__ import annotations

import numpy as np

from story2data.scenario import Event
from story2data.types import Baseline


def store_mask(event: Event, baseline: Baseline) -> np.ndarray:
    region = event.params.get("region_id")
    if not region:
        return np.ones(len(baseline.stores), dtype=bool)
    mask = (baseline.stores["region_id"] == region).to_numpy()
    if not mask.any():
        raise ValueError(f"event {event.event_id}: v regionu {region} nejsou prodejny")
    return mask


def product_mask(event: Event, baseline: Baseline) -> np.ndarray:
    category = event.params.get("category_id")
    if not category:
        return np.ones(len(baseline.products), dtype=bool)
    mask = (baseline.products["category_id"] == category).to_numpy()
    if not mask.any():
        raise ValueError(f"event {event.event_id}: kategorie {category} nemá produkty")
    return mask
