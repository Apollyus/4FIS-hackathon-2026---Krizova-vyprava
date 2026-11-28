"""Ground truth.  Vlastník: Vojta.  MUST.

Z (scenario, sim, sim_cf, baseline) poskládá GroundTruth:
  events:       event_id, type, role, start_date, ramp_end_date, end_date, entity (supplier/region),
                affected_categories, affected_stores, params
  propagation:  pro každý cause event a metriku (delivery_delay, stockout_rate, conversion, visitors,
                revenue, complaints) první den, kdy se sim a sim_cf liší nad prahem -> first_effect_date, lag_days
  counterfactual: revenue_actual vs revenue_cf celkem, po regionech a kategoriích, gap_abs, gap_pct;
                denní řady uložit do _truth/counterfactual_daily.csv
Ukládá do runs/<id>/_truth/ground_truth.json.

Díky common random numbers (rng.gen) je `sim − sim_cf` čistý efekt kauzálních událostí: před prvním
cause eventem jsou oba běhy identické (`verify_crn`).  Propagace se měří uvnitř rozsahu události
(její prodejny / kategorie / dodavatel), ať se u kombinace více příčin nepletou.

Metrika `conversion` je zde proxy „prodané kusy na návštěvníka“ (SimResult nezná účtenky);
pro porovnání sim vs sim_cf stačí – účtenky vznikají až v datové vrstvě z týchž agregátů.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from story2data.scenario import Event, Scenario
from story2data.types import Baseline, GroundTruth, SimResult

PERSISTENCE_DAYS = 3  # efekt musí držet aspoň tolik dní po sobě (neberou se jednodenní výkyvy)

# metrika -> (tabulka, práh, druh prahu); "rel" = relativní odchylka od sim_cf, "abs" = absolutní rozdíl
PROPAGATION_METRICS: dict[str, tuple[str, float, str]] = {
    "delivery_delay": ("deliveries", 0.5, "abs"),        # dny
    "stockout_rate": ("inventory_daily", 0.01, "abs"),   # podíl store×product s nulovou zásobou
    "visitors": ("store_visits_daily", 0.02, "rel"),
    "conversion": ("transactions", 0.02, "rel"),
    "revenue": ("transactions", 0.02, "rel"),
    "complaints": ("complaints", 0.10, "rel"),
}


# ----------------------------------------------------------------------------- rozsah událostí

def _event_entity(e: Event) -> str | None:
    # obecné mechaniky: nejužší cíl (kategorie, jinak region; obojí None = celá síť)
    return e.params.get("supplier_id") or e.params.get("category_id") or e.params.get("region_id")


def _event_scope(e: Event, baseline: Baseline) -> dict:
    """Dotčené prodejny, kategorie a (u dodavatele) produkty."""
    stores, products, cats = baseline.stores, baseline.products, baseline.categories
    all_stores = list(stores["store_id"])
    all_cats = list(cats["category_id"])
    supplier = None
    if e.type == "supplier_delay":
        supplier = e.params["supplier_id"]
        affected_cats = sorted(products.loc[products["supplier_id"] == supplier, "category_id"].unique())
        affected_stores = all_stores
    elif e.type == "competitor_price_war":
        region = e.params["region_id"]
        affected_stores = list(stores.loc[stores["region_id"] == region, "store_id"])
        sensitive = list(cats.loc[cats["price_sensitivity"] == "high", "category_id"])
        affected_cats = sorted(sensitive or list(cats.loc[cats["price_sensitivity"] == "medium", "category_id"]))
    else:  # marketing_campaign, demand_shift, price_change: volitelně region a kategorie
        region, category = e.params.get("region_id"), e.params.get("category_id")
        affected_stores = (list(stores.loc[stores["region_id"] == region, "store_id"]) if region else all_stores)
        affected_cats = [category] if category else all_cats
    prod_ids = list(products.loc[products["category_id"].isin(affected_cats), "product_id"])
    supplier_prods = (list(products.loc[products["supplier_id"] == supplier, "product_id"])
                      if supplier else prod_ids)
    return {"stores": affected_stores, "categories": affected_cats, "products": prod_ids,
            "supplier": supplier, "supplier_products": supplier_prods}


def _build_events(scenario: Scenario, baseline: Baseline) -> list[dict]:
    d = scenario.period.day_to_date
    out = []
    for e in scenario.events:
        scope = _event_scope(e, baseline)
        end_date = None if e.duration_days is None else d(e.start_day + e.duration_days - 1)
        out.append({
            "event_id": e.event_id, "type": e.type, "role": e.role,
            "start_date": d(e.start_day).isoformat(),
            "ramp_end_date": d(e.start_day + max(e.ramp_days - 1, 0)).isoformat(),
            "end_date": end_date.isoformat() if end_date else None,
            "entity": _event_entity(e),
            "affected_categories": scope["categories"],
            "affected_stores": scope["stores"],
            "params": e.params,
        })
    return out


# ----------------------------------------------------------------------------- CRN a propagace

def verify_crn(scenario: Scenario, sim: SimResult, sim_cf: SimResult) -> bool:
    """Před prvním cause eventem musí být sim a sim_cf bit po bitu stejné (jinak je rozdíl zašuměný)."""
    causes = [e.start_day for e in scenario.events if e.role == "cause"]
    if not causes:
        return bool(sim.store_product_daily.equals(sim_cf.store_product_daily))
    first = min(causes)
    cols = ["day", "store_id", "product_id", "sold", "stock_close", "revenue"]
    a = sim.store_product_daily
    b = sim_cf.store_product_daily
    a, b = a[a["day"] < first][cols], b[b["day"] < first][cols]
    va = sim.store_daily[sim.store_daily["day"] < first]
    vb = sim_cf.store_daily[sim_cf.store_daily["day"] < first]
    return bool(a.reset_index(drop=True).equals(b.reset_index(drop=True))
                and va.reset_index(drop=True).equals(vb.reset_index(drop=True)))


def _metric_series(sim: SimResult, metric: str, scope: dict, n_days: int) -> pd.Series:
    """Denní řada metriky v rozsahu události; index = den, chybějící dny NaN."""
    days = pd.RangeIndex(n_days, name="day")
    sp, sd = sim.store_product_daily, sim.store_daily
    if metric in ("revenue", "conversion", "stockout_rate"):
        prods = scope["supplier_products"] if metric == "stockout_rate" else scope["products"]
        part = sp[sp["store_id"].isin(scope["stores"]) & sp["product_id"].isin(prods)]
        g = part.groupby("day")
        if metric == "revenue":
            s = g["revenue"].sum()
        elif metric == "stockout_rate":
            s = g["stock_close"].apply(lambda x: float((x == 0).mean()))
        else:
            vis = sd[sd["store_id"].isin(scope["stores"])].groupby("day")["visitors"].sum()
            s = g["sold"].sum() / vis.replace(0, np.nan)
    elif metric == "visitors":
        s = sd[sd["store_id"].isin(scope["stores"])].groupby("day")["visitors"].sum()
    elif metric == "delivery_delay":
        po, dl = sim.purchase_orders, sim.deliveries
        j = dl.merge(po[["po_id", "promised_day", "supplier_id", "store_id"]], on="po_id")
        j = j[j["store_id"].isin(scope["stores"])]
        if scope["supplier"]:
            j = j[j["supplier_id"] == scope["supplier"]]
        s = (j["delivered_day"] - j["promised_day"]).groupby(j["delivered_day"]).mean()
    elif metric == "complaints":
        c = sim.complaints_daily
        s = c[c["store_id"].isin(scope["stores"])].groupby("day")["count"].sum()
    else:
        raise ValueError(metric)
    return s.reindex(days)


def _first_effect_day(actual: pd.Series, cf: pd.Series, threshold: float, kind: str) -> int | None:
    diff = (actual - cf).abs()
    if kind == "rel":
        exceed = diff > threshold * cf.abs().where(cf.abs() > 1e-12)
        # nulový kontrafaktuál: jakýkoli nenulový rozdíl je změna
        exceed = exceed.where(cf.abs() > 1e-12, diff > 1e-12)
    else:
        exceed = diff > threshold
    ok = exceed.fillna(False).to_numpy()
    n = len(ok)
    for i in range(n):
        need = min(PERSISTENCE_DAYS, n - i)
        if ok[i] and ok[i:i + need].all():
            return i
    return None


def _build_propagation(scenario: Scenario, baseline: Baseline, sim: SimResult, sim_cf: SimResult) -> list[dict]:
    n_days = scenario.period.days
    rows = []
    for e in scenario.events:
        if e.role != "cause":
            continue  # decoy je v sim i sim_cf, jejich rozdíl o něm nic neřekne
        scope = _event_scope(e, baseline)
        for metric, (table, thr, kind) in PROPAGATION_METRICS.items():
            if metric == "delivery_delay" and e.type != "supplier_delay":
                continue
            a = _metric_series(sim, metric, scope, n_days)
            c = _metric_series(sim_cf, metric, scope, n_days)
            day = _first_effect_day(a, c, thr, kind)
            rows.append({
                "event_id": e.event_id, "table": table, "metric": metric,
                "first_effect_date": None if day is None else scenario.period.day_to_date(day).isoformat(),
                "lag_days": None if day is None else int(day - e.start_day),
            })
    return rows


# ----------------------------------------------------------------------------- kontrafaktuál

def counterfactual_daily(scenario: Scenario, baseline: Baseline, sim: SimResult, sim_cf: SimResult) -> pd.DataFrame:
    """Dlouhý formát [by, date, group, revenue_actual, revenue_cf, gap_abs, gap_pct]; by ∈ total|region|category|store."""
    st = baseline.stores[["store_id", "region_id"]]
    pr = baseline.products[["product_id", "category_id"]]

    def prep(sim_: SimResult) -> pd.DataFrame:
        return (sim_.store_product_daily[["day", "store_id", "product_id", "revenue"]]
                .merge(st, on="store_id").merge(pr, on="product_id"))

    a, c = prep(sim), prep(sim_cf)
    frames = []
    for by, key in (("total", None), ("region", "region_id"), ("category", "category_id"), ("store", "store_id")):
        keys = ["day"] + ([key] if key else [])
        ga = a.groupby(keys, as_index=False)["revenue"].sum().rename(columns={"revenue": "revenue_actual"})
        gc = c.groupby(keys, as_index=False)["revenue"].sum().rename(columns={"revenue": "revenue_cf"})
        g = ga.merge(gc, on=keys, how="outer").fillna(0.0)
        g["group"] = "total" if key is None else g[key]
        g["by"] = by
        frames.append(g[["by", "day", "group", "revenue_actual", "revenue_cf"]])
    df = pd.concat(frames, ignore_index=True)
    df["date"] = df["day"].map(lambda d: scenario.period.day_to_date(int(d)).isoformat())
    df["gap_abs"] = df["revenue_actual"] - df["revenue_cf"]
    df["gap_pct"] = np.where(df["revenue_cf"] > 0, df["gap_abs"] / df["revenue_cf"].where(df["revenue_cf"] > 0) * 100.0, 0.0)
    return df[["by", "date", "group", "revenue_actual", "revenue_cf", "gap_abs", "gap_pct"]].sort_values(
        ["by", "group", "date"]).reset_index(drop=True)


def _gap_summary(daily: pd.DataFrame, by: str) -> dict | list:
    d = daily[daily["by"] == by]
    g = d.groupby("group")[["revenue_actual", "revenue_cf"]].sum()
    g["gap_abs"] = g["revenue_actual"] - g["revenue_cf"]
    g["gap_pct"] = np.where(g["revenue_cf"] > 0, g["gap_abs"] / g["revenue_cf"].where(g["revenue_cf"] > 0) * 100, 0.0)
    return {k: {m: round(float(v), 2) for m, v in row.items()} for k, row in g.to_dict("index").items()}


def _build_counterfactual(daily: pd.DataFrame) -> dict:
    total = _gap_summary(daily, "total")["total"]
    return {**total, "by_region": _gap_summary(daily, "region"), "by_category": _gap_summary(daily, "category")}


# ----------------------------------------------------------------------------- veřejné API

def build_ground_truth(scenario: Scenario, baseline: Baseline, sim: SimResult, sim_cf: SimResult,
                       daily: pd.DataFrame | None = None) -> GroundTruth:
    if daily is None:
        daily = counterfactual_daily(scenario, baseline, sim, sim_cf)
    cf = _build_counterfactual(daily)
    cf["crn_verified"] = verify_crn(scenario, sim, sim_cf)
    return GroundTruth(
        events=_build_events(scenario, baseline),
        propagation=_build_propagation(scenario, baseline, sim, sim_cf),
        counterfactual=cf,
    )


def write_ground_truth(truth_dir: Path, scenario: Scenario, baseline: Baseline,
                       sim: SimResult, sim_cf: SimResult) -> GroundTruth:
    """Poskládá a uloží `ground_truth.json` + `counterfactual_daily.csv` do `truth_dir` (= runs/<id>/_truth/)."""
    import dataclasses

    truth_dir.mkdir(parents=True, exist_ok=True)
    daily = counterfactual_daily(scenario, baseline, sim, sim_cf)
    truth = build_ground_truth(scenario, baseline, sim, sim_cf, daily)
    payload = dataclasses.asdict(truth)
    if scenario.data_issues and scenario.data_issues.any():     # co přesně je v datech pokažené
        from story2data.data.quality import describe_issues
        payload["data_issues"] = describe_issues(
            scenario, {t: getattr(baseline, t) for t in ("customers", "stores", "products")})
    (truth_dir / "ground_truth.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    daily.to_csv(truth_dir / "counterfactual_daily.csv", index=False)
    return truth
