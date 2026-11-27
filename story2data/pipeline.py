"""Integrace celého běhu.  Vlastník: Vojta.  MUST.

run(scenario):
  1. baseline = build_baseline(scenario)
  2. sim      = simulate(scenario, baseline)
  3. sim_cf   = simulate(scenario.counterfactual(), baseline)       (stejný seed -> CRN)
  4. dataset  = build_dataset(scenario, baseline, sim) -> write_dataset(run_dir)
  5. truth    = build_ground_truth(scenario, baseline, sim, sim_cf) -> run_dir/_truth/
  6. checks   = run_checks(open_dataset(run_dir)) -> run_dir/checks.json
  7. run_dir/scenario.json, run_dir/meta.json (timings, row counts, seed, scale)
Cache: run_id = scenario.run_id(); pokud runs/<run_id>/meta.json existuje a force=False, vrátit hotový run.
Cíl: demo scale celý run < 5 s.
"""
from __future__ import annotations

from story2data.scenario import Scenario
from story2data.types import RunResult


def run(scenario: Scenario, force: bool = False) -> RunResult:
    raise NotImplementedError


def list_runs() -> list[dict]:
    """Pro UI: [{run_id, scenario_id, created, n_checks_passed, ...}] z runs/*/meta.json"""
    raise NotImplementedError
