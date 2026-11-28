"""Testy enginu (vlastník: Michael).

Používají vlastní fake Baseline (12 prodejen × 120 produktů, 8 dodavatelů, 4 regiony),
takže nezávisí na datové vrstvě.
"""
import time

import numpy as np
import pandas as pd
import pytest

from story2data.engine import rules
from story2data.engine.simulate import simulate
from story2data.scenario import Scenario
from story2data.types import Baseline

FRAMES = ("store_product_daily", "store_daily", "purchase_orders", "deliveries",
          "competitor_prices", "complaints_daily", "drivers")


def fake_baseline(n_s=12, n_p=120, n_r=4, n_k=8, n_c=8, visitors=150) -> Baseline:
    g = np.random.default_rng(0)
    regions = pd.DataFrame({"region_id": [f"REG{i + 1}" for i in range(n_r)]})
    categories = pd.DataFrame({
        "category_id": [f"CAT{i + 1:02d}" for i in range(n_c)],
        "price_sensitivity": [["high", "high", "medium", "low"][i % 4] for i in range(n_c)]})
    stores = pd.DataFrame({"store_id": [f"ST{i + 1:02d}" for i in range(n_s)],
                           "region_id": [f"REG{i % n_r + 1}" for i in range(n_s)]})
    suppliers = pd.DataFrame({"supplier_id": [f"SUP{i + 1:02d}" for i in range(n_k)],
                              "base_lead_time_days": g.integers(2, 6, n_k)})
    cat = np.arange(n_p) % n_c
    # v každé kategorii se střídají dva dodavatelé (k-2, k-1) -> SUP03 = CAT01 + CAT02
    sup = (cat + 1 + (np.arange(n_p) // n_c) % 2) % n_k
    products = pd.DataFrame({
        "product_id": [f"P{i + 1:04d}" for i in range(n_p)],
        "category_id": categories["category_id"].to_numpy()[cat],
        "supplier_id": suppliers["supplier_id"].to_numpy()[sup],
        "unit_price": np.round(g.uniform(15, 120, n_p), 1)})
    substitute = np.full(n_p, -1)
    for i in range(n_p):
        other = np.nonzero((cat == cat[i]) & (sup != sup[i]))[0]
        if len(other):
            substitute[i] = other[i % len(other)]

    base_visitors = np.full(n_s, float(visitors))
    weights = g.lognormal(0, 0.5, (n_s, n_p))
    propensity = 1.95 * weights / weights.sum(axis=1, keepdims=True)
    daily = base_visitors[:, None] * propensity
    lead = suppliers["base_lead_time_days"].to_numpy()[sup]
    reorder = np.ceil(daily * (lead + 2) + np.sqrt(daily * (lead + 2)) + 1).astype(int)
    return Baseline(
        regions=regions, categories=categories, stores=stores, suppliers=suppliers, products=products,
        customers=pd.DataFrame(), store_base_visitors=base_visitors, propensity=propensity,
        substitute_of=substitute, reorder_point=reorder,
        order_up_to=reorder + np.maximum(np.ceil(daily * 4), 3).astype(int),
        initial_stock=np.maximum(np.ceil(daily * 6).astype(int), reorder),
        dow_profile=np.array([0.9, 0.9, 0.95, 1.0, 1.1, 1.25, 0.9]))


def load(name: str) -> Scenario:
    return Scenario.load(f"contracts/examples/{name}.json")


@pytest.fixture(scope="module")
def base():
    return fake_baseline()


@pytest.fixture(scope="module")
def runs(base):
    """name -> (scénář, skutečný běh, kontrafaktuál)"""
    out = {}
    for name in ("supplier_delay", "price_war", "no_event", "combo"):
        s = load(name)
        out[name] = (s, simulate(s, base), simulate(s.counterfactual(), base))
    return out


def joined(base, sim) -> pd.DataFrame:
    return sim.store_product_daily.merge(base.products[["product_id", "category_id", "supplier_id"]],
                                         on="product_id").merge(base.stores, on="store_id")


def test_deterministic(base, runs):
    s, sim, _ = runs["combo"]
    again = simulate(s, base)
    for name in FRAMES:
        pd.testing.assert_frame_equal(getattr(sim, name), getattr(again, name))


def test_does_not_mutate_baseline():
    b = fake_baseline()
    before = b.initial_stock.copy(), b.propensity.copy()
    simulate(load("combo"), b)
    assert np.array_equal(before[0], b.initial_stock) and np.array_equal(before[1], b.propensity)


@pytest.mark.parametrize("name", ["supplier_delay", "price_war", "combo"])
def test_crn_identical_before_first_cause(runs, name):
    s, sim, cf = runs[name]
    start = min(e.start_day for e in s.events if e.role == "cause")
    for frame in ("store_product_daily", "store_daily", "competitor_prices", "complaints_daily"):
        a, b = getattr(sim, frame), getattr(cf, frame)
        pd.testing.assert_frame_equal(a[a["day"] < start].reset_index(drop=True),
                                      b[b["day"] < start].reset_index(drop=True))
    assert not sim.store_product_daily["sold"].equals(cf.store_product_daily["sold"])


def test_no_event_equals_counterfactual(runs):
    _, sim, cf = runs["no_event"]
    for name in FRAMES:
        pd.testing.assert_frame_equal(getattr(sim, name), getattr(cf, name))


@pytest.mark.parametrize("name", ["supplier_delay", "price_war", "combo", "no_event"])
def test_inventory_balance_and_consistency(base, runs, name):
    s, sim, _ = runs[name]
    d = sim.store_product_daily
    assert (d["stock_close"] == d["stock_open"] + d["received"] - d["sold"]).all()
    for col in ("demand", "sold", "lost", "substituted_in", "stock_open", "received", "stock_close"):
        assert (d[col] >= 0).all(), col
    assert d["sold"].sum() == d["demand"].sum() - d["lost"].sum()
    assert (d["substituted_in"] <= d["sold"]).all() and d["substituted_in"].sum() > 0
    previous = d.groupby(["store_id", "product_id"])["stock_close"].shift()
    assert (d["stock_open"][previous.notna()] == previous[previous.notna()]).all()

    po, dl = sim.purchase_orders, sim.deliveries
    assert po["po_id"].is_unique and dl["delivery_id"].is_unique
    m = dl.merge(po, on="po_id", how="left")
    assert m["order_day"].notna().all()
    assert (m["delivered_day"] > m["order_day"]).all() and (m["delivered_day"] < s.period.days).all()
    assert (m["qty_delivered"] == m["qty_ordered"]).all() and (po["qty_ordered"] > 0).all()
    got = m.groupby(["delivered_day", "store_id", "product_id"])["qty_delivered"].sum()
    rec = d[d["received"] > 0].set_index(["day", "store_id", "product_id"])["received"]
    assert got.sort_index().to_numpy().tolist() == rec.sort_index().to_numpy().tolist()
    assert sim.complaints_daily["reason"].isin(["out_of_stock", "price", "quality", "service"]).all()
    assert (sim.complaints_daily["count"] > 0).all()


def test_supplier_delay_footprint(base, runs):
    s, sim, cf = runs["supplier_delay"]
    event = s.events[0]
    after = event.start_day + event.ramp_days
    a, c = joined(base, sim), joined(base, cf)
    hit_cats = set(base.products.loc[base.products["supplier_id"] == "SUP03", "category_id"])

    def window(df):
        return df[df["day"] >= after]

    # delší dodávky jen u SUP03
    m = sim.deliveries.merge(sim.purchase_orders, on="po_id")
    late = (m["delivered_day"] - m["promised_day"])[m["order_day"] >= after].groupby(
        m["supplier_id"]).mean()
    assert late["SUP03"] > 4 and late.drop("SUP03").max() < 0.5
    # víc nul na skladě
    sup = lambda df: window(df)[window(df)["supplier_id"] == "SUP03"]
    assert (sup(a)["stock_close"] == 0).mean() > (sup(c)["stock_close"] == 0).mean() + 0.15
    # návštěvnost skoro stejná
    v = sim.store_daily["visitors"].sum() / cf.store_daily["visitors"].sum()
    assert 0.95 < v <= 1.0
    # tržby za jeho produkty klesají o viditelný, ale ne kreslený díl
    drop = 1 - sup(a)["revenue"].sum() / sup(c)["revenue"].sum()
    assert 0.10 < drop < 0.35, drop
    # celá kategorie klesá méně: dodavatel má jen polovinu sortimentu a část zákazníků vezme náhradu
    rev = lambda df: window(df)[window(df)["category_id"].isin(hit_cats)]["revenue"].sum()
    category_drop = 1 - rev(a) / rev(c)
    assert 0.03 < category_drop < drop, category_drop
    other = lambda df: window(df)[~window(df)["category_id"].isin(hit_cats)]["revenue"].sum()
    assert abs(1 - other(a) / other(c)) < 0.07
    # stížnosti na výpadky
    oos = lambda r: r.complaints_daily.query("reason == 'out_of_stock'")["count"].sum()
    assert oos(sim) > 1.5 * oos(cf)


def test_price_war_footprint(base, runs):
    s, sim, cf = runs["price_war"]
    war = s.events[0]
    days = range(war.start_day + war.ramp_days, war.start_day + war.duration_days)
    reg2 = set(base.stores.loc[base.stores["region_id"] == "REG2", "store_id"])

    def totals(r, inside):
        sel = lambda df: df[df["day"].isin(days) & (df["store_id"].isin(reg2) == inside)]
        return sel(r.store_daily)["visitors"].sum(), sel(r.store_product_daily)["sold"].sum()

    v_a, sold_a = totals(sim, True)
    v_c, sold_c = totals(cf, True)
    assert 0.83 < v_a / v_c < 0.93                                  # návštěvnost padá
    assert 0.92 < (sold_a / v_a) / (sold_c / v_c) < 1.02            # konverze zhruba drží
    # ostatní regiony: návštěvnost i poptávka úplně beze změny
    for r_a, r_c, cols in ((sim.store_daily, cf.store_daily, ["visitors"]),
                           (sim.store_product_daily, cf.store_product_daily, ["demand", "sold"])):
        mask = ~r_a["store_id"].isin(reg2)
        pd.testing.assert_frame_equal(r_a.loc[mask, cols], r_c.loc[mask, cols])
    cp = sim.competitor_prices
    low = cp[cp["day"].isin(days) & (cp["category_id"] == "CAT01")].groupby("region_id")
    assert low["competitor_price_index"].mean()["REG2"] < 0.87
    price = lambda r: r.complaints_daily.query("reason == 'price'")["count"].sum()
    assert price(sim) > price(cf)


def test_drivers_log(runs):
    s, sim, cf = runs["supplier_delay"]
    lead = sim.drivers[sim.drivers["driver"] == "lead_time_extra"]
    assert set(lead["entity_id"]) == {"SUP03"} and lead["day"].min() == s.events[0].start_day
    assert lead["value"].max() == pytest.approx(6)
    assert "lead_time_extra" not in set(cf.drivers["driver"])


@pytest.mark.parametrize("kind,params", [
    ("supplier_delay", {"supplier_id": "SUP99", "max_delay_days": 3}),
    ("competitor_price_war", {"region_id": "REG9", "price_cut_pct": 10}),
    ("marketing_campaign", {"region_id": "REG9", "traffic_uplift_pct": 10}),
])
def test_unknown_entity_raises(base, kind, params):
    s = Scenario(scenario_id="x", period={"days": 30},
                 events=[{"event_id": "E1", "type": kind, "start_day": 1, "params": params}])
    with pytest.raises(ValueError, match="E1"):
        simulate(s, base)


def test_poisson_from_uniform_matches_moments_and_is_monotone():
    u = np.random.default_rng(1).random(200_000)
    for lam in (0.05, 3.0, 40.0, 900.0):
        x = rules.poisson_from_uniform(np.full(u.shape, lam), u)
        assert x.mean() == pytest.approx(lam, rel=0.02)
        assert x.var() == pytest.approx(lam, rel=0.08)
    assert (rules.poisson_from_uniform(np.full(u.shape, 2.5), u)
            >= rules.poisson_from_uniform(np.full(u.shape, 2.0), u)).all()
    assert rules.poisson_from_uniform(np.zeros(5), u[:5]).sum() == 0


def test_demo_scale_is_fast(base):
    t = time.perf_counter()
    simulate(load("supplier_delay"), base)
    assert time.perf_counter() - t < 2.0      # cíl < 1 s, rezerva pro pomalé stroje


def test_difficulty_changes_noise_but_not_the_story(base):
    """Vyšší obtížnost = víc šumu (návštěvnost i dodávky), ale stopa zpoždění zůstává."""
    noise, late, drop = {}, {}, {}
    for level in ("easy", "medium", "hard"):
        s = load("supplier_delay").model_copy(update={"difficulty": level})
        sim, cf = simulate(s, base), simulate(s.counterfactual(), base)
        # rozptyl návštěvnosti očištěný o den v týdnu, v klidném období před eventy
        quiet = cf.store_daily[cf.store_daily["day"] < 50]
        expected = quiet.groupby(["store_id", quiet["day"] % 7])["visitors"].transform("mean")
        noise[level] = (quiet["visitors"] / expected).std()
        m = cf.deliveries.merge(cf.purchase_orders, on="po_id")
        late[level] = (m["delivered_day"] > m["promised_day"]).mean()
        sup = set(base.products.loc[base.products["supplier_id"] == "SUP03", "product_id"])
        rev = lambda r, ids=sup: r.store_product_daily.loc[(r.store_product_daily["day"] >= 80)
                                                        & r.store_product_daily["product_id"].isin(ids), "revenue"].sum()
        drop[level] = 1 - rev(sim) / rev(cf)
    assert noise["easy"] < noise["medium"] < noise["hard"], noise
    assert late["easy"] < late["medium"] < late["hard"], late
    assert min(drop.values()) > 0.10, drop


def test_holiday_traffic_keeps_catch_up_in_same_week():
    """Velké prodejny mají ve svátek zavřeno; nákupy se dohánějí den předem, u pondělního svátku v úterý,
    aby týden se svátkem neztratil celý den a předchozí týden nedostal umělý nárůst."""
    from datetime import date, timedelta
    sizes = np.array([150.0, 800.0])                      # malá prodejna má otevřeno vždy
    def mult(d):
        return rules.holiday_traffic(d, sizes)

    assert rules._easter_sunday(2025) == date(2025, 4, 20) and rules._easter_sunday(2026) == date(2026, 4, 5)
    easter_monday = date(2026, 4, 6)
    assert list(mult(easter_monday)) == [1.0, 0.0]
    assert list(mult(easter_monday - timedelta(days=1))) == [1.0, 1.0]   # neděle minulého týdne beze změny
    assert mult(easter_monday + timedelta(days=1))[1] == 1.0 + rules.PRE_HOLIDAY_UPLIFT
    may8 = date(2026, 5, 8)                                               # pátek
    assert mult(may8 - timedelta(days=1))[1] == 1.0 + rules.PRE_HOLIDAY_UPLIFT
    assert mult(may8 + timedelta(days=1))[1] == 1.0
    # každý týden Po–Ne v roce: ke každému zavřenému dni patří dohnání ve stejném týdnu (Vánoce: 2 dny zavřeno)
    d = date(2026, 1, 5)
    while d.year == 2026:
        week = sum(mult(d + timedelta(days=i))[1] for i in range(7))
        n_closed = sum(rules._is_closed(d + timedelta(days=i)) for i in range(7))
        assert week == 7.0 - n_closed + (rules.PRE_HOLIDAY_UPLIFT if n_closed else 0.0), d
        d += timedelta(days=7)
