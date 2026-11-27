"""CLI: python scripts/run_scenario.py contracts/examples/supplier_delay.json [--force]
Vlastník: Vojta. Vypíše run_id, časy, výsledky kontrol."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # kořen repa na sys.path

from story2data.pipeline import run
from story2data.scenario import Scenario

if __name__ == "__main__":
    res = run(Scenario.load(sys.argv[1]), force="--force" in sys.argv)
    print(res.run_id, res.timings)
    for c in res.checks:
        print(("OK  " if c.passed else "FAIL"), c.name, c.detail)
