"""Sestavení exportovaného datasetu.  Vlastník: Michal.  MUST."""
from __future__ import annotations

import pandas as pd

from story2data import schema
from story2data.data.derived import build_nps_surveys, build_supplier_invoices
from story2data.data.expand import expand_complaints, expand_transactions, to_dates
from story2data.rng import gen
from story2data.scenario import Scenario
from story2data.types import Baseline, Dataset, SimResult

_MASTER = ("regions", "categories", "stores", "suppliers", "products", "customers")
# témata kampaní podle měsíce začátku (1..12) + celoroční
_CAMPAIGN_THEMES = {1: ["Novoroční slevy", "Zimní výprodej"], 2: ["Zimní výprodej", "Masopustní nabídka"],
                    3: ["Jarní slevy", "Velký jarní úklid"], 4: ["Velikonoční nabídka", "Jarní slevy"],
                    5: ["Grilovací sezóna", "Májové slevy"], 6: ["Grilovací sezóna", "Letní osvěžení"],
                    7: ["Letní osvěžení", "Prázdninové slevy"], 8: ["Prázdninové slevy", "Zpátky do školy"],
                    9: ["Zpátky do školy", "Podzimní sklizeň"], 10: ["Podzimní sklizeň", "Podzimní výprodej"],
                    11: ["Podzimní výprodej", "Předvánoční slevy"], 12: ["Vánoční nabídka", "Předvánoční slevy"]}
_CAMPAIGN_ALL_YEAR = ["Týden čerstvosti", "Rodinný nákup", "Týden regionálních potravin"]
_CAMPAIGN_CHANNELS = ["leták", "online", "rádio", "billboardy", "TV"]
_CAMPAIGN_KEY = 1_000_000          # klíč streamu "texts" pro kampaně (mimo rozsah dnů)


def _cols(table: str, df: pd.DataFrame) -> pd.DataFrame:
    return df[list(schema.TABLES[table]["columns"])].reset_index(drop=True)


def _marketing_campaigns(scenario: Scenario, baseline: Baseline) -> pd.DataFrame:
    """Jedna kampaň za každý event typu marketing_campaign (cause i decoy – v datech vypadají stejně).
    Název, kanál a rozpočet jsou vymyšlené deterministicky ze seedu."""
    region_name = dict(zip(baseline.regions["region_id"], baseline.regions["name"]))
    n_stores_in = baseline.stores["region_id"].value_counts().to_dict()
    last_day = scenario.period.days - 1
    rows = []
    for i, e in enumerate(sorted((e for e in scenario.events if e.type == "marketing_campaign"),
                                 key=lambda e: e.event_id)):
        g = gen(scenario.seed, "texts", _CAMPAIGN_KEY, i)
        region = e.params.get("region_id")
        end = last_day if e.duration_days is None else min(e.start_day + e.duration_days - 1, last_day)
        n_st = n_stores_in.get(region, 0) if region else len(baseline.stores)
        budget = float(e.params["traffic_uplift_pct"]) * (end - e.start_day + 1) * max(n_st, 1) * g.uniform(800, 1200)
        themes = _CAMPAIGN_THEMES[scenario.period.day_to_date(e.start_day).month] + _CAMPAIGN_ALL_YEAR
        theme = themes[int(g.integers(len(themes)))]
        rows.append({
            "campaign_id": f"CMP{i + 1:04d}",
            "name": f"{theme} – {region_name.get(region, 'celá síť')}",
            "region_id": region,
            "start_date": scenario.period.day_to_date(e.start_day),
            "end_date": scenario.period.day_to_date(end),
            "channel": _CAMPAIGN_CHANNELS[int(g.integers(len(_CAMPAIGN_CHANNELS)))],
            "budget_czk": round(budget, -3),
        })
    cols = list(schema.TABLES["marketing_campaigns"]["columns"])
    return pd.DataFrame(rows, columns=cols)


def _price_changes(scenario: Scenario, baseline: Baseline) -> pd.DataFrame:
    """Jeden řádek za každý event typu price_change – firma o svých slevách a zdraženích ví."""
    region_name = dict(zip(baseline.regions["region_id"], baseline.regions["name"]))
    cat_name = dict(zip(baseline.categories["category_id"], baseline.categories["name"]))
    last_day = scenario.period.days - 1
    rows = []
    for i, e in enumerate(sorted((e for e in scenario.events if e.type == "price_change"), key=lambda e: e.event_id)):
        pct = float(e.params["change_pct"])
        end = last_day if e.duration_days is None else min(e.start_day + e.duration_days - 1, last_day)
        what = cat_name.get(e.params.get("category_id"), "celý sortiment")
        where = region_name.get(e.params.get("region_id"), "celá síť")
        rows.append({
            "price_change_id": f"PC{i + 1:04d}",
            "name": f"{'Sleva' if pct < 0 else 'Zdražení'} {abs(pct):g} % – {what}, {where}",
            "region_id": e.params.get("region_id"), "category_id": e.params.get("category_id"),
            "start_date": scenario.period.day_to_date(e.start_day), "end_date": scenario.period.day_to_date(end),
            "change_pct": pct,
        })
    return pd.DataFrame(rows, columns=list(schema.TABLES["price_changes"]["columns"]))


def build_dataset(scenario: Scenario, baseline: Baseline, sim: SimResult) -> Dataset:
    """Všechny tabulky z schema.TABLES (MUST povinně, SHOULD pokud hotové).
    Převod day -> date (scenario.period.day_to_date). Sloupce přesně dle schématu.
    competitor_price_checks jen 1× týdně (pondělí). marketing_campaigns z eventů typu marketing_campaign.
    Latentní sloupce (demand, lost, substituted_in) se NEEXPORTUJÍ."""
    t: dict[str, pd.DataFrame] = {name: getattr(baseline, name) for name in _MASTER}

    sd = sim.store_daily
    t["store_visits_daily"] = _cols("store_visits_daily", sd.assign(date=to_dates(scenario, sd["day"])))

    # výběr sloupců zahodí latentní demand / lost / substituted_in
    spd = sim.store_product_daily
    t["inventory_daily"] = _cols("inventory_daily", spd.assign(date=to_dates(scenario, spd["day"])))

    po = sim.purchase_orders
    t["purchase_orders"] = _cols("purchase_orders", po.assign(
        order_date=to_dates(scenario, po["order_day"]), promised_date=to_dates(scenario, po["promised_day"])))
    dl = sim.deliveries
    t["deliveries"] = _cols("deliveries", dl.assign(delivered_date=to_dates(scenario, dl["delivered_day"])))

    t["transactions"], t["transaction_items"] = expand_transactions(scenario, baseline, sim)
    t["complaints"] = expand_complaints(scenario, baseline, sim)

    # průzkum cen konkurence jen v pondělí (weekday 0)
    cp = sim.competitor_prices
    monday = (scenario.period.start.weekday() + cp["day"]) % 7 == 0
    cp = cp[monday]
    t["competitor_price_checks"] = _cols("competitor_price_checks", cp.assign(
        check_date=to_dates(scenario, cp["day"]), competitor_price_index=cp["competitor_price_index"].round(3)))

    t["marketing_campaigns"] = _marketing_campaigns(scenario, baseline)
    t["price_changes"] = _price_changes(scenario, baseline)
    t["supplier_invoices"] = build_supplier_invoices(scenario, baseline, sim)
    t["nps_surveys"] = build_nps_surveys(scenario, baseline, sim, t["transactions"])
    if scenario.data_issues and scenario.data_issues.any():
        from story2data.data.quality import apply_data_issues
        t = apply_data_issues(t, scenario)
    return Dataset(tables=t)
