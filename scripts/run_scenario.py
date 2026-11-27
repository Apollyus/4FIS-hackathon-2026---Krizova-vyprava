"""CLI: python scripts/run_scenario.py contracts/examples/supplier_delay.json [--force]
Vlastník: Vojta. Vypíše run_id, časy, výsledky kontrol."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # kořen repa na sys.path

from story2data.pipeline import run
from story2data.scenario import Scenario

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        sys.exit("Použití: python scripts/run_scenario.py <scenario.json> [--force]")
    res = run(Scenario.load(args[0]), force="--force" in sys.argv)
    print(res.run_id, res.timings)
    for c in res.checks:
        print(("OK  " if c.passed else "FAIL"), c.name, c.detail)
    n_ok = sum(c.passed for c in res.checks)
    print(f"{n_ok}/{len(res.checks)} kontrol OK")
    sys.exit(0 if n_ok == len(res.checks) else 1)
