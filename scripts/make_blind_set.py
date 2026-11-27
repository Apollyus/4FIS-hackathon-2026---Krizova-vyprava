"""Sada scénářů naslepo pro test agenta.  Vlastník: Vojta.  SHOULD.

Vygeneruje runs/blind/B1..B4 (jiné seedy, jiné entity a data než demo!):
  supplier_delay, competitor_price_war, no_event, combo – v náhodném pořadí.
Štítky jen do runs/blind/_labels.json. Agent dostane jen cestu k B?/dataset.sqlite přes MCP.

Použití:  python scripts/make_blind_set.py [--seed 2026] [--force]
Pořadí B1..B4 je zamíchané (B1 není vždy supplier_delay); `scenario_id` je jen "B1".."B4", takže ani
název běhu (`B1-s<seed>-<hash>`) nic neprozradí.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # kořen repa na sys.path

from story2data.rng import gen
from story2data.scenario import Event, Scenario

DEMO_SEED = 42
KINDS = ("supplier_delay", "competitor_price_war", "no_event", "combo")


def _scenario(sid: str, seed: int, events: list[Event]) -> Scenario:
    return Scenario(scenario_id=sid, seed=seed, events=events)


def _supplier(eid, rng, **kw) -> Event:
    # jiný dodavatel než demo (SUP03/SUP05), start jiný než v příkladech
    return Event(event_id=eid, type="supplier_delay", role="cause", start_day=int(rng.integers(50, 75)),
                 ramp_days=int(rng.integers(10, 22)),
                 params={"supplier_id": str(rng.choice(["SUP02", "SUP04", "SUP06", "SUP07"])),
                         "max_delay_days": int(rng.integers(4, 8))}, **kw)


def _price_war(eid, rng, region=None) -> Event:
    return Event(event_id=eid, type="competitor_price_war", role="cause", start_day=int(rng.integers(60, 95)),
                 ramp_days=int(rng.integers(5, 12)), duration_days=int(rng.integers(45, 70)),
                 params={"region_id": region or str(rng.choice(["REG1", "REG3", "REG4"])),
                         "price_cut_pct": int(rng.integers(10, 18))})


def _campaign(eid, rng, near_day: int, region=None) -> Event:
    return Event(event_id=eid, type="marketing_campaign", role="decoy", start_day=max(0, near_day - int(rng.integers(5, 12))),
                 duration_days=int(rng.integers(10, 21)),
                 params={"region_id": region, "traffic_uplift_pct": int(rng.integers(6, 13))})


def make_scenarios(master_seed: int = 2026) -> tuple[dict[str, Scenario], dict[str, dict]]:
    """-> ({"B1": Scenario, …}, {"B1": label, …}); deterministické z master_seed."""
    rng = gen(master_seed, "blind_set")
    order = list(rng.permutation(KINDS))
    scenarios: dict[str, Scenario] = {}
    labels: dict[str, dict] = {}
    for i, kind in enumerate(order, 1):
        sid, seed = f"B{i}", int(rng.integers(1000, 99999))
        assert seed != DEMO_SEED
        r = gen(master_seed, "blind_event", i)
        if kind == "supplier_delay":
            sup = _supplier("E1", r)
            events = [sup, _campaign("E2", r, sup.start_day)]
        elif kind == "competitor_price_war":
            war = _price_war("E1", r)
            events = [war, _campaign("E2", r, war.start_day, region=war.params["region_id"])]
        elif kind == "no_event":
            events = [_campaign("E1", r, int(r.integers(40, 100)))]
        else:  # combo: dodavatel + později cenová válka v jiném regionu
            sup = _supplier("E1", r)
            war = _price_war("E2", r)
            war.start_day = max(war.start_day, sup.start_day + 30)
            events = [sup, war, _campaign("E3", r, sup.start_day)]
        sc = _scenario(sid, seed, events)
        scenarios[sid] = sc
        causes = [e for e in events if e.role == "cause"]
        labels[sid] = {
            "kind": kind, "seed": seed,
            "causes": [{"type": e.type, "entity": e.params.get("supplier_id") or e.params.get("region_id"),
                        "start_day": e.start_day,
                        "start_date": sc.period.day_to_date(e.start_day).isoformat()} for e in causes],
            "decoys": [{"type": e.type, "start_day": e.start_day} for e in events if e.role == "decoy"],
        }
    return scenarios, labels


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    from story2data import config
    from story2data.pipeline import run

    config.RUNS_DIR = config.RUNS_DIR / "blind"           # pipeline si RUNS_DIR čte při každém volání
    scenarios, labels = make_scenarios(args.seed)
    config.RUNS_DIR.mkdir(parents=True, exist_ok=True)
    for sid, sc in scenarios.items():
        res = run(sc, force=args.force)
        labels[sid]["run_id"] = res.run_id
        print(sid, res.run_id, f"{sum(c.passed for c in res.checks)}/{len(res.checks)} kontrol OK")
    (config.RUNS_DIR / "_labels.json").write_text(json.dumps(labels, indent=2, ensure_ascii=False), encoding="utf-8")
    print("Štítky:", config.RUNS_DIR / "_labels.json", "(NEukazovat agentovi)")


if __name__ == "__main__":
    main()
