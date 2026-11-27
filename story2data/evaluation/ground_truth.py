"""Ground truth.  Vlastník: Vojta.  MUST.

Z (scenario, sim, sim_cf, baseline) poskládá GroundTruth:
  events:       event_id, type, role, start_date, ramp_end_date, end_date, entity (supplier/region),
                affected_categories, affected_stores, params
  propagation:  pro každý cause event a metriku (delivery_delay, stockout_rate, conversion, visitors,
                revenue, complaints) první den, kdy se sim a sim_cf liší nad prahem -> first_effect_date, lag_days
  counterfactual: revenue_actual vs revenue_cf celkem, po regionech a kategoriích, gap_abs, gap_pct;
                denní řady uložit do _truth/counterfactual_daily.csv
Ukládá do runs/<id>/_truth/ground_truth.json.
"""
from __future__ import annotations

from story2data.scenario import Scenario
from story2data.types import Baseline, GroundTruth, SimResult


def build_ground_truth(scenario: Scenario, baseline: Baseline, sim: SimResult, sim_cf: SimResult) -> GroundTruth:
    raise NotImplementedError
