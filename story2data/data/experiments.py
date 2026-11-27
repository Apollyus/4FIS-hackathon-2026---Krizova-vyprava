"""Experimenty v Labu: křivka dopadu (sweep) a nejistota (Monte Carlo).  Vlastník: Michal.

Křivka dopadu: jednu páku jedné události (síla, začátek, náběh, délka) projede v řadě hodnot
a pro každou spočítá, o kolik se změní tržby proti světu bez příčin (kontrafaktuál, stejná náhoda).
Nejistota: stejný výpočet zopakuje s jinou náhodou nad STEJNOU firmou (baseline se staví jednou
z původního seedu, simulace dostane jiný seed) -> pásmo p10–p90 kolem mediánu.

Rychlost: počítá se jen simulace (~0,3 s), ne celý dataset s účtenkami (~10 s). Metriky jdou
přímo z SimResult, počet účtenek stejným pravidlem jako data/expand.py (round(kusy / 3), min 1).
Výsledek je analýza simulace (Lab), ne dataset pro analytika – latentní veličiny se nepoužívají.
"""
from __future__ import annotations

import numpy as np

from story2data.data.baseline import _MEAN_BASKET_UNITS, build_baseline
from story2data.engine.simulate import simulate
from story2data.scenario import EVENT_PARAMS, Scenario
from story2data.types import Baseline, SimResult

MAX_VALUES = 12
MAX_SEEDS = 10
MAX_SIMULATIONS = 80
TIMING_FIELDS = ("start_day", "ramp_days", "duration_days")


def sim_metrics(sim: SimResult) -> dict[str, float]:
    """Souhrnné metriky jednoho běhu simulace (stejné ukazatele jako srovnání A/B)."""
    spd, sd = sim.store_product_daily, sim.store_daily
    units = spd.groupby(["day", "store_id"])["sold"].sum()
    visitors = sd.set_index(["day", "store_id"])["visitors"].reindex(units.index).fillna(0).to_numpy()
    receipts = np.where(units.to_numpy() > 0,
                        np.minimum(np.maximum(np.round(units.to_numpy() / _MEAN_BASKET_UNITS), 1), np.maximum(visitors, 1)), 0)
    revenue = float(spd["revenue"].sum())
    n_tx = float(receipts.sum())
    n_visitors = float(sd["visitors"].sum())
    return {
        "revenue": revenue,
        "visitors": n_visitors,
        "conversion": n_tx / n_visitors if n_visitors else 0.0,
        "avg_basket": revenue / n_tx if n_tx else 0.0,
        "stockout_days": float((spd["stock_close"] == 0).sum()),
        "complaints": float(sim.complaints_daily["count"].sum()) if len(sim.complaints_daily) else 0.0,
    }


def _with_value(scenario: Scenario, event_id: str, field: str, value: float) -> Scenario:
    """Kopie scénáře s jednou změněnou pákou. field = název parametru události nebo start_day/ramp_days/duration_days."""
    data = scenario.model_dump(mode="json")
    for ev in data["events"]:
        if ev["event_id"] != event_id:
            continue
        if field in TIMING_FIELDS:
            v = int(round(value))
            ev[field] = (v if v > 0 else None) if field == "duration_days" else v
        else:
            ev["params"][field] = float(value)
        break
    else:
        raise ValueError(f"událost {event_id} ve scénáři není")
    return Scenario.model_validate(data)


def _check(scenario: Scenario, event_id: str, field: str, values: list[float], seeds: int) -> None:
    event = next((e for e in scenario.events if e.event_id == event_id), None)
    if event is None:
        raise ValueError(f"událost {event_id} ve scénáři není")
    numeric = [k for k, t in EVENT_PARAMS[event.type].items() if t != str]
    if field not in TIMING_FIELDS and field not in numeric:
        raise ValueError(f"pákou může být {', '.join([*numeric, *TIMING_FIELDS])}, ne {field}")
    if not 2 <= len(values) <= MAX_VALUES:
        raise ValueError(f"zadejte 2 až {MAX_VALUES} hodnot")
    if not 1 <= seeds <= MAX_SEEDS:
        raise ValueError(f"počet opakování musí být 1 až {MAX_SEEDS}")
    if len(values) * seeds > MAX_SIMULATIONS:
        raise ValueError(f"příliš mnoho simulací ({len(values) * seeds}), maximum je {MAX_SIMULATIONS}")


def sweep(scenario: Scenario, event_id: str, field: str, values: list[float], seeds: int = 1,
          baseline: Baseline | None = None) -> dict:
    """Křivka dopadu jedné páky. Vrací pro každou hodnotu medián metrik a dopad na tržby proti
    stejnému světu BEZ TÉTO UDÁLOSTI (ostatní události zůstávají), p10/p50/p90 přes opakování
    s jinou náhodou. Tak se izoluje efekt právě měněné páky – i u falešné stopy nebo kombinace."""
    _check(scenario, event_id, field, values, seeds)
    baseline = baseline or build_baseline(scenario)                  # jedna firma pro všechny simulace
    seed_list = [scenario.seed + 7919 * k for k in range(seeds)]      # k = 0 je původní náhoda běhu
    event = next(e for e in scenario.events if e.event_id == event_id)

    # referenční svět: bez měněné události -> nezávisí na hodnotě, stačí jednou na seed
    without = scenario.model_copy(update={"events": [e for e in scenario.events if e.event_id != event_id]})
    ref = {s: sim_metrics(simulate(without.model_copy(update={"seed": s}), baseline))["revenue"] for s in seed_list}

    points = []
    for value in values:
        variant = _with_value(scenario, event_id, field, value)
        runs, impacts = [], []
        for s in seed_list:
            m = sim_metrics(simulate(variant.model_copy(update={"seed": s}), baseline))
            runs.append(m)
            impacts.append(100.0 * (m["revenue"] - ref[s]) / ref[s] if ref[s] else 0.0)
        q10, q50, q90 = np.percentile(impacts, [10, 50, 90])
        points.append({
            "value": value,
            "impact_pct": {"p10": round(float(q10), 2), "p50": round(float(q50), 2), "p90": round(float(q90), 2)},
            "metrics": {k: float(np.median([r[k] for r in runs])) for k in runs[0]},
        })

    original = getattr(event, field) if field in TIMING_FIELDS else event.params.get(field)
    return {"event_id": event_id, "field": field, "original": original, "seeds": seeds, "points": points}
