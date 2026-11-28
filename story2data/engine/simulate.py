"""Hlavní smyčka simulace.  Vlastník: Michael.  Zadání: docs/tasks/01_michael_engine.md"""
from __future__ import annotations

import time

import numpy as np
import pandas as pd

from story2data import rng
from story2data.engine import rules
from story2data.engine.base import DayDrivers
from story2data.engine.mechanics import MECHANICS
from story2data.scenario import Scenario
from story2data.types import Baseline, SimResult


def _index_of(ids: pd.Series, values: pd.Series) -> np.ndarray:
    idx = pd.Index(ids).get_indexer(values)
    if (idx < 0).any():
        raise ValueError(f"neznámá ID v baseline: {sorted(set(values[idx < 0]))}")
    return idx


class _DriverLog:
    """Zapisuje jen hodnoty, které mechaniky skutečně změnily (pro ground truth)."""

    def __init__(self, baseline: Baseline, product_category: np.ndarray):
        stores = baseline.stores["store_id"].tolist()
        cats = baseline.categories["category_id"].tolist()
        self.suppliers = baseline.suppliers["supplier_id"].tolist()
        self.stores = stores
        self.region_cat = [f"{r}|{c}" for r in baseline.regions["region_id"] for c in cats]
        self.store_cat = [f"{s}|{c}" for s in stores for c in cats]
        # one-hot produkt -> kategorie, pro průměr propensity_mult po kategoriích
        onehot = np.eye(len(cats))[product_category]                       # [P, C]
        self.category_mean = onehot / np.maximum(onehot.sum(axis=0), 1)
        self.rows: list[tuple] = []

    def add(self, day: int, d: DayDrivers) -> None:
        for entity_type, ids, driver, values, neutral in (
            ("supplier", self.suppliers, "lead_time_extra", d.lead_time_extra, 0.0),
            ("store", self.stores, "traffic_mult", d.traffic_mult, 1.0),
            ("region_category", self.region_cat, "competitor_index", d.competitor_index.ravel(), 1.0),
        ):
            for i in np.nonzero(~np.isclose(values, neutral))[0]:
                self.rows.append((day, entity_type, ids[i], driver, float(values[i])))
        for driver, values in (("propensity_mult", d.propensity_mult), ("price_mult", d.price_mult)):
            if (values != 1.0).any():
                by_cat = ((values - 1.0) @ self.category_mean).ravel() + 1.0
                for i in np.nonzero(~np.isclose(by_cat, 1.0))[0]:
                    self.rows.append((day, "store_category", self.store_cat[i], driver, float(by_cat[i])))

    def frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.rows, columns=["day", "entity_type", "entity_id", "driver", "value"])


def simulate(scenario: Scenario, baseline: Baseline) -> SimResult:
    """Odsimuluje firmu den po dni (vektorizovaně přes store × product).

    Pro každý den d:
      1. drivers = DayDrivers.neutral(...)
      2. pro každý event s intensity(d) > 0: MECHANICS[event.type].apply(event, d, intensity, drivers, baseline)
      3. pravidla z rules.py: návštěvnost, poptávka, prodej, ztráty, substituce, objednávky,
         příjmy dodávek, stížnosti, ceny konkurence.
    Náhoda VÝHRADNĚ přes story2data.rng.gen(seed, stream, day) s pevným tvarem polí.

    Platí: simulate(s, b) dvakrát za sebou dá identický výsledek;
    simulate(s.counterfactual(), b) se liší jen tam, kde působily kauzální eventy.

    Objednávky se zadávají večer; v `deliveries` jsou jen dodávky doručené v simulovaném období.
    """
    t_start = time.perf_counter()
    seed, n_days = scenario.seed, scenario.period.days
    noise = rules.NOISE[scenario.difficulty]

    store_ids = baseline.stores["store_id"].to_numpy(dtype=object)
    product_ids = baseline.products["product_id"].to_numpy(dtype=object)
    supplier_ids = baseline.suppliers["supplier_id"].to_numpy(dtype=object)
    region_ids = baseline.regions["region_id"].to_numpy(dtype=object)
    category_ids = baseline.categories["category_id"].to_numpy(dtype=object)
    n_s, n_p, n_r, n_c = len(store_ids), len(product_ids), len(region_ids), len(category_ids)

    supplier_of = _index_of(baseline.suppliers["supplier_id"], baseline.products["supplier_id"])
    category_of = _index_of(baseline.categories["category_id"], baseline.products["category_id"])
    region_of = _index_of(baseline.regions["region_id"], baseline.stores["region_id"])
    base_lead = baseline.suppliers["base_lead_time_days"].to_numpy(dtype=np.int64)[supplier_of]
    reliability = (baseline.suppliers["reliability_rating"].to_numpy(dtype=float)[supplier_of]
                   if "reliability_rating" in baseline.suppliers else None)
    size_m2 = (baseline.stores["size_m2"].to_numpy(dtype=float) if "size_m2" in baseline.stores
               else np.zeros(len(baseline.stores)))       # bez velikosti -> svátky neřešíme
    # objednávací bod se přizpůsobuje poptávce: klouzavý průměr chtěných kusů vůči baseline
    base_daily = np.maximum(baseline.store_base_visitors[:, None] * baseline.propensity, 1e-6)   # [S,P]
    demand_ema = base_daily.copy()
    price = baseline.products["unit_price"].to_numpy(dtype=float)
    subs = rules.Substitution.build(baseline.substitute_of)
    # váha kategorií v nákupech prodejny – jak moc zákazníci vnímají cenový rozdíl
    category_weight = np.zeros((n_s, n_c))
    np.add.at(category_weight, (np.arange(n_s)[:, None], category_of[None, :]), baseline.propensity)
    category_weight /= category_weight.sum(axis=1, keepdims=True)

    events = sorted(scenario.events, key=lambda e: e.event_id)

    # ---------- stav ----------
    stock = baseline.initial_stock.astype(np.int64).copy()
    on_order = np.zeros((n_s, n_p), dtype=np.int64)
    arrivals = np.zeros((n_days, n_s, n_p), dtype=np.int32)
    oos_pending = np.zeros((n_days, n_s, n_p), dtype=np.int32)
    churn = np.ones(n_s)
    lost_memory = np.zeros(n_s)

    # ---------- výstupy ----------
    shape = (n_days, n_s, n_p)
    out = {name: np.zeros(shape, dtype=np.int64)
           for name in ("demand", "sold", "lost", "substituted_in", "stock_open", "received", "stock_close")}
    visitors_all = np.zeros((n_days, n_s), dtype=np.int64)
    price_all = np.empty(shape)                 # skutečná prodejní cena (ceník × price_mult), na haléře
    competitor_all = np.zeros((n_days, n_r, n_c))
    order_parts: list[tuple[np.ndarray, ...]] = []
    complaint_parts: list[tuple[np.ndarray, ...]] = []      # (day, store, product | -1, reason, count)
    driver_log = _DriverLog(baseline, category_of)

    for d in range(n_days):
        drivers = DayDrivers.neutral(n_s, n_p, len(supplier_ids), n_r, n_c)
        for event in events:
            intensity = event.intensity(d)
            if intensity > 0:
                MECHANICS[event.type].apply(event, d, intensity, drivers, baseline)
        driver_log.add(d, drivers)

        today = scenario.period.day_to_date(d)
        dow = baseline.dow_profile[today.weekday()]
        visitors = rules.traffic(baseline.store_base_visitors, dow, drivers, churn,
                                 noise["traffic"], rng.gen(seed, "traffic", d))
        visitors = np.round(visitors * rules.holiday_traffic(today, size_m2)).astype(np.int64)
        wanted = rules.demand(visitors, baseline.propensity, drivers, noise["demand"],
                              rng.gen(seed, "demand", d))

        received = arrivals[d].astype(np.int64)
        on_order -= received
        stock_open = stock
        available = stock_open + received
        sold, lost, substituted_in = rules.sell(wanted, available, subs, rng.gen(seed, "substitution", d))
        stock = available - sold

        if visitors.sum() > 0:      # zavřený sváteční den průměr nekazí
            demand_ema += (wanted - demand_ema) / rules.REORDER_MEMORY_DAYS
        scale = np.clip(demand_ema / base_daily, rules.REORDER_SCALE[0], rules.REORDER_SCALE[1])
        reorder_point = np.maximum(np.ceil(baseline.reorder_point * scale), 1).astype(np.int64)
        order_up_to = np.maximum(np.ceil(baseline.order_up_to * scale), reorder_point + 1).astype(np.int64)
        s, p, qty, lead = rules.replenish(stock + on_order, reorder_point, order_up_to,
                                          base_lead, drivers.lead_time_extra[supplier_of], noise,
                                          rng.gen(seed, "leadtime", d), reliability=reliability)
        on_order[s, p] += qty
        arrive = d + lead
        inside = arrive < n_days
        np.add.at(arrivals, (arrive[inside], s[inside], p[inside]), qty[inside])
        order_parts.append((np.full(len(s), d), s, p, d + base_lead[p], arrive, qty))

        lost_memory, churn = rules.update_churn(lost_memory, churn, lost, wanted)

        # stížnosti na výpadky přicházejí se zpožděním
        counts, lag = rules.stockout_complaints(lost, rng.gen(seed, "complaints", d, 0))
        cs, cp = np.nonzero((counts > 0) & (d + lag < n_days))
        np.add.at(oos_pending, (d + lag[cs, cp], cs, cp), counts[cs, cp])
        cs, cp = np.nonzero(oos_pending[d])
        complaint_parts.append((np.full(len(cs), d), cs, cp,
                                np.full(len(cs), "out_of_stock", dtype=object), oos_pending[d, cs, cp]))
        price_gap = np.maximum(1.0 - (category_weight * drivers.competitor_index[region_of]).sum(axis=1), 0)
        for reason, count in rules.store_complaints(visitors, price_gap,
                                                    rng.gen(seed, "complaints", d, 1)).items():
            cs = np.nonzero(count)[0]
            complaint_parts.append((np.full(len(cs), d), cs, np.full(len(cs), -1),
                                    np.full(len(cs), reason, dtype=object), count[cs]))

        competitor_all[d] = rules.competitor_prices(drivers, noise["competitor"],
                                                    rng.gen(seed, "competitor", d))
        visitors_all[d] = visitors
        price_all[d] = price[None, :] if (drivers.price_mult == 1.0).all() else np.round(price[None, :] * drivers.price_mult, 2)
        for name, values in (("demand", wanted), ("sold", sold), ("lost", lost),
                             ("substituted_in", substituted_in), ("stock_open", stock_open),
                             ("received", received), ("stock_close", stock)):
            out[name][d] = values

    t_loop = time.perf_counter()
    days = np.arange(n_days)

    unit_price = price_all.ravel()
    sold_flat = out["sold"].ravel()
    store_product_daily = pd.DataFrame({
        "day": np.repeat(days, n_s * n_p),
        "store_id": np.tile(np.repeat(store_ids, n_p), n_days),
        "product_id": np.tile(product_ids, n_days * n_s),
        **{name: values.ravel() for name, values in out.items()},
        "unit_price": unit_price,
        "revenue": np.round(sold_flat * unit_price, 2),
    })
    store_daily = pd.DataFrame({"day": np.repeat(days, n_s), "store_id": np.tile(store_ids, n_days),
                                "visitors": visitors_all.ravel()})

    o_day, o_s, o_p, o_promised, o_arrive, o_qty = (np.concatenate(x) for x in zip(*order_parts))
    numbers = range(1, len(o_day) + 1)
    po_ids = np.array([f"PO{i:06d}" for i in numbers], dtype=object)
    purchase_orders = pd.DataFrame({
        "po_id": po_ids, "supplier_id": supplier_ids[supplier_of[o_p]], "store_id": store_ids[o_s],
        "product_id": product_ids[o_p], "order_day": o_day, "promised_day": o_promised,
        "qty_ordered": o_qty,
    })
    done = o_arrive < n_days
    deliveries = pd.DataFrame({
        "delivery_id": np.array([f"D{i:06d}" for i in numbers], dtype=object)[done],
        "po_id": po_ids[done], "delivered_day": o_arrive[done], "qty_delivered": o_qty[done],
    })

    c_day, c_s, c_p, c_reason, c_count = (np.concatenate(x) for x in zip(*complaint_parts))
    complaint_product = np.full(len(c_p), None, dtype=object)
    complaint_product[c_p >= 0] = product_ids[c_p[c_p >= 0].astype(int)]
    complaints_daily = pd.DataFrame({
        "day": c_day.astype(np.int64), "store_id": store_ids[c_s.astype(int)],
        "product_id": pd.Series(complaint_product, dtype=object), "reason": c_reason,
        "count": c_count.astype(np.int64),
    })

    competitor = pd.DataFrame({
        "day": np.repeat(days, n_r * n_c),
        "region_id": np.tile(np.repeat(region_ids, n_c), n_days),
        "category_id": np.tile(category_ids, n_days * n_r),
        "competitor_price_index": competitor_all.ravel(),
    })

    return SimResult(
        store_product_daily=store_product_daily, store_daily=store_daily,
        purchase_orders=purchase_orders, deliveries=deliveries, competitor_prices=competitor,
        complaints_daily=complaints_daily, drivers=driver_log.frame(),
        timings={"loop": t_loop - t_start, "total": time.perf_counter() - t_start},
    )
