"""Sestavení exportovaného datasetu.  Vlastník: Michal.  MUST."""
from __future__ import annotations

from story2data.scenario import Scenario
from story2data.types import Baseline, Dataset, SimResult


def build_dataset(scenario: Scenario, baseline: Baseline, sim: SimResult) -> Dataset:
    """Všechny tabulky z schema.TABLES (MUST povinně, SHOULD pokud hotové).
    Převod day -> date (scenario.period.day_to_date). Sloupce přesně dle schématu.
    competitor_price_checks jen 1× týdně (pondělí). marketing_campaigns z eventů typu marketing_campaign.
    Latentní sloupce (demand, lost, substituted_in) se NEEXPORTUJÍ."""
    raise NotImplementedError
