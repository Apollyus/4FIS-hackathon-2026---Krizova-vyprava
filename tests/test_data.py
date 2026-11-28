"""Testy datové vrstvy.  Vlastník: Michal."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from story2data import schema
from story2data.data.baseline import assign_supplier_categories, build_baseline, summary_for_llm
from story2data.rng import gen
from story2data.scenario import Scenario

EXAMPLES = Path(__file__).resolve().parents[1] / "contracts" / "examples"


@pytest.fixture(scope="module")
def scenario() -> Scenario:
    return Scenario.model_validate(json.loads((EXAMPLES / "supplier_delay.json").read_text()))


@pytest.fixture(scope="module")
def baseline(scenario):
    return build_baseline(scenario)


# ---------------------------------------------------------------- přiřazení dodavatelů
@pytest.mark.parametrize("n_sup,n_cat", [(8, 8), (2, 3), (3, 3), (5, 8), (10, 8), (30, 20), (12, 4)])
def test_assign_supplier_categories(n_sup, n_cat):
    res = assign_supplier_categories(n_sup, n_cat, gen(1, "baseline", 3))
    assert len(res) == n_sup
    counts = np.zeros(n_cat, dtype=int)
    for cs in res:
        assert 1 <= len(cs) <= 2 or n_sup < n_cat, f"dodavatel má {len(cs)} kategorií"
        assert len(set(cs)) == len(cs), "duplicitní kategorie u dodavatele"
        counts[list(cs)] += 1
    assert (counts >= 1).all(), "kategorie bez dodavatele"
    if n_sup >= n_cat:
        assert (counts >= 2).all(), "kategorie s méně než 2 dodavateli"


def test_assign_is_deterministic():
    a = assign_supplier_categories(8, 8, gen(42, "baseline", 3))
    b = assign_supplier_categories(8, 8, gen(42, "baseline", 3))
    assert a == b


# ---------------------------------------------------------------- baseline
def test_baseline_deterministic(scenario, baseline):
    again = build_baseline(scenario)
    for t in ("regions", "categories", "stores", "suppliers", "products", "customers"):
        pd.testing.assert_frame_equal(getattr(baseline, t), getattr(again, t))
    np.testing.assert_array_equal(baseline.propensity, again.propensity)


# ---------------------------------------------------------------- kontext firmy z příběhu
def _with_company(scenario: Scenario, **company) -> Scenario:
    return scenario.model_copy(update={"company": scenario.company.model_copy(update=company)})


def test_regions_and_stores_from_story(scenario):
    sc = _with_company(scenario, n_regions=2, n_stores=2, name="Dvě pobočky s.r.o.",
                       regions=[{"name": "Praha", "store_cities": ["Praha"]},
                                {"name": "Jižní Morava", "store_cities": ["Brno"]}])
    sc = Scenario.model_validate(sc.model_dump(mode="json"))
    b = build_baseline(sc)
    assert b.regions.values.tolist() == [["REG1", "Praha"], ["REG2", "Jižní Morava"]]
    assert b.stores[["store_id", "region_id", "city"]].values.tolist() == [["ST01", "REG1", "Praha"], ["ST02", "REG2", "Brno"]]
    assert b.stores["name"].iloc[1] == "Dvě pobočky Brno"


def test_unlisted_stores_fill_regions_with_fewest_stores(scenario):
    sc = Scenario.model_validate(_with_company(
        scenario, n_regions=3, n_stores=5,
        regions=[{"name": "Severní Morava", "store_cities": ["Ostrava", "Ostrava"]}]).model_dump(mode="json"))
    b = build_baseline(sc)
    assert b.regions["name"].tolist() == ["Severní Morava", "Praha", "Jižní Morava"]   # zbytek z číselníku
    assert b.stores["region_id"].value_counts().to_dict() == {"REG1": 2, "REG2": 2, "REG3": 1}
    assert b.stores["name"].tolist()[:2] == ["Krámek Ostrava", "Krámek Ostrava 2"]


def test_categories_from_story_come_first(scenario):
    sc = Scenario.model_validate(_with_company(scenario, categories=["Alkohol", "Neexistuje", "Nápoje"]).model_dump(mode="json"))
    names = build_baseline(sc).categories["name"].tolist()
    assert names[:2] == ["Alkohol", "Nápoje"] and len(names) == sc.company.n_categories and len(set(names)) == len(names)


def test_suppliers_from_story_keep_name_and_categories(scenario):
    sc = Scenario.model_validate(_with_company(
        scenario, n_suppliers=6, n_categories=6, n_products=60,
        suppliers=[{"name": "Drogerie a nápoje Vltava s.r.o.", "categories": ["Drogerie", "Nápoje"]},
                   {"name": "Mlékárna a drogerie Šumava s.r.o.", "categories": ["Mléčné", "Drogerie"]}]).model_dump(mode="json"))
    b = build_baseline(sc)
    cat = dict(zip(b.categories["name"], b.categories["category_id"]))
    assert b.suppliers["name"].tolist()[:2] == ["Drogerie a nápoje Vltava s.r.o.", "Mlékárna a drogerie Šumava s.r.o."]
    supplied = b.products.groupby("supplier_id")["category_id"].apply(set)
    assert supplied["SUP01"] == {cat["Drogerie"], cat["Nápoje"]}
    assert supplied["SUP02"] == {cat["Mléčné"], cat["Drogerie"]}
    per_cat = b.products.groupby("category_id")["supplier_id"].nunique()
    assert (per_cat >= 2).all(), per_cat[per_cat < 2]          # substituce funguje i s dodavateli z příběhu


@pytest.mark.parametrize("fixed,n_sup,n_cat", [
    ([[0, 1], [2]], 6, 6), ([[], [2]], 4, 3), ([[0, 1]] * 3, 8, 8), ([], 8, 8), ([[1, 2]], 3, 3)])
def test_complete_supplier_categories(fixed, n_sup, n_cat):
    from story2data.data.baseline import complete_supplier_categories
    res = complete_supplier_categories(fixed, n_sup, n_cat, gen(1, "baseline", 3))
    assert len(res) == n_sup
    for k, cs in enumerate(fixed):
        if cs:
            assert res[k] == cs, "kategorie z příběhu se nesmí měnit"
    counts = np.zeros(n_cat, dtype=int)
    for cs in res:
        assert 1 <= len(cs) <= 2 and len(set(cs)) == len(cs), cs
        counts[cs] += 1
    assert (counts >= 1).all(), "kategorie bez dodavatele"
    n_free = sum(1 for k in range(n_sup) if k >= len(fixed) or not fixed[k])
    if 2 * n_free >= int(np.clip(2 - np.bincount([c for cs in fixed for c in cs], minlength=n_cat), 0, None).sum()):
        assert (counts >= 2).all(), f"volných dodavatelů je dost, a přesto {counts}"
    assert res == complete_supplier_categories(fixed, n_sup, n_cat, gen(1, "baseline", 3))   # deterministické


def test_baseline_columns_match_schema(baseline):
    for t in ("regions", "categories", "stores", "suppliers", "products", "customers"):
        assert list(getattr(baseline, t).columns) == list(schema.TABLES[t]["columns"]), t


def test_required_ids_exist(baseline):
    assert {"SUP03", "SUP05"} <= set(baseline.suppliers["supplier_id"])
    assert {"REG1", "REG2", "REG3"} <= set(baseline.regions["region_id"])


def test_each_category_has_two_suppliers(baseline):
    per_cat = baseline.products.groupby("category_id")["supplier_id"].nunique()
    assert (per_cat >= 2).all(), per_cat[per_cat < 2]
    per_sup = baseline.products.groupby("supplier_id")["category_id"].nunique()
    assert per_sup.between(1, 2).all(), per_sup


def test_hidden_params_shapes_and_ranges(baseline):
    S, P = len(baseline.stores), len(baseline.products)
    for name in ("propensity", "reorder_point", "order_up_to", "initial_stock"):
        assert getattr(baseline, name).shape == (S, P), name
    assert baseline.store_base_visitors.min() >= 300 and baseline.store_base_visitors.max() <= 1500
    assert (baseline.order_up_to > baseline.reorder_point).all()
    # substitut: stejná kategorie, jiný dodavatel
    sub = baseline.substitute_of
    prods = baseline.products
    ok = sub >= 0
    assert ok.all()
    assert (prods["category_id"].to_numpy()[ok] == prods["category_id"].to_numpy()[sub[ok]]).all()
    assert (prods["supplier_id"].to_numpy()[ok] != prods["supplier_id"].to_numpy()[sub[ok]]).all()
    # ~3 kusy na účtenku při ~65 % konverzi => ~1,95 kusu na návštěvníka
    # konverze × košík: v průměru 0,65 × 3 kusy, prodejny se liší kupní silou (±20 %)
    tot = baseline.propensity.sum(axis=1)
    assert (tot > 1.95 * 0.79).all() and (tot < 1.95 * 1.21).all() and tot.std() > 0.05


def test_summary_for_llm(baseline):
    text = summary_for_llm(baseline)
    assert "SUP03" in text and "REG2" in text


# ---------------------------------------------------------------- store.py
from story2data.data.store import export_csv, open_dataset, write_dataset  # noqa: E402
from story2data.types import Dataset  # noqa: E402


@pytest.fixture()
def mini_dataset(baseline, scenario) -> Dataset:
    """Kmenová data z baseline + pár ručních řádků událostí (NULL customer_id, data jako date)."""
    st = baseline.stores["store_id"].iloc[0]
    d0 = scenario.period.start
    tables = {t: getattr(baseline, t) for t in ("regions", "categories", "stores", "suppliers", "products", "customers")}
    tables["store_visits_daily"] = pd.DataFrame({"date": [d0, scenario.period.day_to_date(1)],
                                                 "store_id": [st, st], "visitors": np.array([500, 610])})
    tables["transactions"] = pd.DataFrame({"transaction_id": ["T0000001", "T0000002"], "date": [d0, d0],
                                           "store_id": [st, st], "customer_id": ["C00001", None],
                                           "total_amount": [59.8, 18.9], "n_items": [2, 1]})
    return Dataset(tables=tables)


def test_write_and_read_roundtrip(tmp_path, mini_dataset, scenario):
    path = write_dataset(tmp_path, mini_dataset)
    assert path == tmp_path / "dataset.sqlite" and path.exists()
    assert not (tmp_path / "dataset.sqlite.tmp").exists()
    conn = open_dataset(tmp_path)
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert set(schema.TABLES) <= names                                   # i prázdné SHOULD tabulky
    for t, df in mini_dataset.tables.items():
        cols = [r[1] for r in conn.execute(f"PRAGMA table_info({t})")]
        assert cols == list(schema.TABLES[t]["columns"]), t
        assert conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] == len(df), t
    dates = [r[0] for r in conn.execute("SELECT date FROM store_visits_daily ORDER BY date")]
    assert dates == [scenario.period.day_to_date(d).isoformat() for d in (0, 1)]
    assert conn.execute("SELECT COUNT(*) FROM transactions WHERE customer_id IS NULL").fetchone()[0] == 1
    assert conn.execute("SELECT typeof(visitors) FROM store_visits_daily").fetchone()[0] == "integer"
    idx = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert {"idx_inventory_daily_product_id", "idx_transactions_date", "idx_transactions_store_id"} <= idx
    conn.close()


def test_open_dataset_is_read_only(tmp_path, mini_dataset):
    write_dataset(tmp_path, mini_dataset)
    conn = open_dataset(tmp_path)
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM regions")
    conn.close()
    with pytest.raises(FileNotFoundError):
        open_dataset(tmp_path / "neexistuje")


def test_write_rejects_wrong_columns(tmp_path, mini_dataset):
    bad = dict(mini_dataset.tables)
    bad["regions"] = bad["regions"].rename(columns={"name": "region_name"})
    with pytest.raises(ValueError):
        write_dataset(tmp_path, Dataset(tables=bad))
    assert not (tmp_path / "dataset.sqlite").exists() and not (tmp_path / "dataset.sqlite.tmp").exists()


def test_write_overwrites_existing(tmp_path, mini_dataset):
    write_dataset(tmp_path, mini_dataset)
    write_dataset(tmp_path, mini_dataset)   # druhý zápis nesmí spadnout na „table already exists“
    conn = open_dataset(tmp_path)
    assert conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 2
    conn.close()


def test_export_csv(tmp_path, mini_dataset):
    write_dataset(tmp_path, mini_dataset)
    out = export_csv(tmp_path)
    assert {p.stem for p in out.glob("*.csv")} == set(schema.TABLES)
    tx = pd.read_csv(out / "transactions.csv")
    assert list(tx.columns) == list(schema.TABLES["transactions"]["columns"]) and len(tx) == 2


# ---------------------------------------------------------------- build.py + expand.py
from story2data.data.build import build_dataset  # noqa: E402
from story2data.data.expand import expand_complaints, expand_transactions  # noqa: E402
from story2data.types import SimResult  # noqa: E402

LATENT = {"demand", "lost", "substituted_in"}


@pytest.fixture(scope="module")
def small():
    """Malý scénář (28 dní, 4 prodejny, 40 produktů) + falešný SimResult podle kontraktu."""
    sc = Scenario.model_validate({
        "scenario_id": "small", "seed": 7, "period": {"start": "2026-03-02", "days": 28},
        "company": {"n_regions": 2, "n_stores": 4, "n_suppliers": 4, "n_categories": 4,
                    "n_products": 40, "n_customers": 300},
        "events": [{"event_id": "E1", "type": "marketing_campaign", "role": "decoy", "start_day": 5,
                    "duration_days": 7, "params": {"region_id": "REG2", "traffic_uplift_pct": 10}}],
    })
    b = build_baseline(sc)
    r = np.random.default_rng(0)
    D, S, P = sc.period.days, len(b.stores), len(b.products)
    st, pr = b.stores["store_id"].to_numpy(), b.products["product_id"].to_numpy()
    visitors = r.poisson(b.store_base_visitors, size=(D, S))
    wanted = r.poisson(visitors[:, :, None] * b.propensity[None])
    wanted[3, 0, 5] = 10_000                                                 # vyprodá P0006 v ST01 → výpadek
    received = np.zeros((D, S, P), dtype=np.int64)
    received[6, 0, 0] = 20                                                   # dodávka D000001
    stock = (b.initial_stock * 3).astype(np.int64)                           # bez doobjednávek, ať vydrží
    arr = {k: np.zeros((D, S, P), dtype=np.int64) for k in ("stock_open", "sold", "stock_close")}
    for d in range(D):                                                       # konzistentní sklad den po dni
        arr["stock_open"][d] = stock
        arr["sold"][d] = np.minimum(wanted[d], stock + received[d])
        stock = stock + received[d] - arr["sold"][d]
        arr["stock_close"][d] = stock
    spd = pd.DataFrame({
        "day": np.repeat(np.arange(D), S * P), "store_id": np.tile(np.repeat(st, P), D),
        "product_id": np.tile(pr, D * S), "demand": wanted.ravel(), "sold": arr["sold"].ravel(), "lost": 0,
        "substituted_in": 0, "stock_open": arr["stock_open"].ravel(), "received": received.ravel(),
        "stock_close": arr["stock_close"].ravel(), "unit_price": np.tile(b.products["unit_price"], D * S),
    })
    spd["revenue"] = (spd["sold"] * spd["unit_price"]).round(2)
    sim = SimResult(
        store_product_daily=spd,
        store_daily=pd.DataFrame({"day": np.repeat(np.arange(D), S), "store_id": np.tile(st, D),
                                  "visitors": visitors.ravel()}),
        purchase_orders=pd.DataFrame({"po_id": ["PO000001", "PO000002"], "supplier_id": ["SUP01", "SUP02"],
                                      "store_id": [st[0], st[1]], "product_id": [pr[0], pr[1]],
                                      "order_day": [1, 2], "promised_day": [4, 5], "qty_ordered": [20, 30]}),
        deliveries=pd.DataFrame({"delivery_id": ["D000001"], "po_id": ["PO000001"],
                                 "delivered_day": [6], "qty_delivered": [20]}),
        competitor_prices=pd.DataFrame({"day": np.repeat(np.arange(D), 2 * 4),
                                        "region_id": np.tile(np.repeat(["REG1", "REG2"], 4), D),
                                        "category_id": np.tile(b.categories["category_id"], D * 2),
                                        "competitor_price_index": 0.97}),
        complaints_daily=pd.DataFrame({"day": [6, 6, 10], "store_id": [st[0], st[0], st[2]],
                                       "product_id": [pr[5], None, None],
                                       "reason": ["out_of_stock", "service", "price"], "count": [3, 1, 2]}),
        drivers=pd.DataFrame(columns=["day", "entity_type", "entity_id", "driver", "value"]),
    )
    return sc, b, sim


@pytest.fixture(scope="module")
def small_ds(small):
    return build_dataset(*small)


def test_build_dataset_tables_and_columns(small_ds):
    must = set(schema.tables(priority="MUST"))
    assert must <= set(small_ds.tables), must - set(small_ds.tables)
    for name, df in small_ds.tables.items():
        assert list(df.columns) == list(schema.TABLES[name]["columns"]), name
        assert not LATENT & set(df.columns), name


def test_receipts_match_sold_exactly(small, small_ds):
    sc, b, sim = small
    tx, ti = small_ds.tables["transactions"], small_ds.tables["transaction_items"]
    inv = small_ds.tables["inventory_daily"]
    got = ti.merge(tx[["transaction_id", "date", "store_id"]], on="transaction_id") \
        .groupby(["date", "store_id", "product_id"])["qty"].sum()
    want = inv[inv["sold"] > 0].set_index(["date", "store_id", "product_id"])["sold"]
    pd.testing.assert_series_equal(got.sort_index(), want.sort_index(), check_names=False)


def test_receipts_internally_consistent(small, small_ds):
    sc, b, sim = small
    tx, ti = small_ds.tables["transactions"], small_ds.tables["transaction_items"]
    assert tx["transaction_id"].is_unique and not ti.duplicated(["transaction_id", "line_no"]).any()
    assert np.allclose(ti["line_amount"], (ti["qty"] * ti["unit_price"]).round(2))
    price = b.products.set_index("product_id")["unit_price"]
    assert np.allclose(ti["unit_price"], price.loc[ti["product_id"]].to_numpy())
    per_tx = ti.groupby("transaction_id").agg(total=("line_amount", "sum"), n=("line_no", "size"))
    tx_i = tx.set_index("transaction_id")
    assert np.allclose(tx_i["total_amount"], per_tx.loc[tx_i.index, "total"], atol=0.005)
    assert (tx_i["n_items"] == per_tx.loc[tx_i.index, "n"]).all() and (tx_i["n_items"] >= 1).all()
    # návštěvnost >= počet účtenek
    visits = small_ds.tables["store_visits_daily"].set_index(["date", "store_id"])["visitors"]
    n_tx = tx.groupby(["date", "store_id"]).size()
    assert (visits.loc[n_tx.index] >= n_tx).all()
    # ~3 kusy na účtenku, ~40 % s kartou, zákazník většinou z domovské prodejny (~15 % nakupuje jinde)
    assert 2.7 < ti["qty"].sum() / len(tx) < 3.3
    assert 0.35 < tx["customer_id"].notna().mean() < 0.45
    home = b.customers.set_index("customer_id")["home_store_id"]
    loyal = tx.dropna(subset=["customer_id"])
    assert 0.75 < (home.loc[loyal["customer_id"]].to_numpy() == loyal["store_id"].to_numpy()).mean() < 0.95
    assert (ti["qty"] > 1).mean() > 0.15                                       # balení: víc kusů na řádku


def test_expand_is_deterministic(small):
    a_tx, a_ti = expand_transactions(*small)
    b_tx, b_ti = expand_transactions(*small)
    pd.testing.assert_frame_equal(a_tx, b_tx)
    pd.testing.assert_frame_equal(a_ti, b_ti)
    pd.testing.assert_frame_equal(expand_complaints(*small), expand_complaints(*small))


def test_complaints(small, small_ds):
    c = small_ds.tables["complaints"]
    assert len(c) == small[2].complaints_daily["count"].sum() and c["complaint_id"].is_unique
    assert set(c["reason"]) <= {"out_of_stock", "price", "quality", "service"}
    assert c.loc[c["reason"] == "out_of_stock", "product_id"].notna().all()
    assert c.loc[c["reason"] != "out_of_stock", "product_id"].isna().all()
    assert not c["text"].str.contains("{", regex=False).any()


def test_complaint_templates_complete():
    from story2data.data.expand import load_templates
    t = load_templates()
    assert set(t) == {"out_of_stock", "price", "quality", "service"}
    for reason, variants in t.items():
        assert 15 <= len(variants) <= 20, reason
        for v in variants:
            v.format(product_name="X", store_name="Y", days=3)        # žádný neznámý placeholder
            if reason != "out_of_stock":
                assert "{product_name}" not in v, v


def test_competitor_checks_only_mondays(small_ds):
    d = pd.to_datetime(small_ds.tables["competitor_price_checks"]["check_date"])
    assert len(d) and (d.dt.day_of_week == 0).all()


def test_marketing_campaigns_from_events(small, small_ds):
    mc = small_ds.tables["marketing_campaigns"]
    assert len(mc) == 1 and mc.iloc[0]["campaign_id"] == "CMP0001" and mc.iloc[0]["region_id"] == "REG2"
    sc = small[0]
    assert mc.iloc[0]["start_date"] == sc.period.day_to_date(5)
    assert mc.iloc[0]["end_date"] == sc.period.day_to_date(11)


def test_dataset_roundtrip_sqlite(tmp_path, small_ds):
    write_dataset(tmp_path, small_ds)
    conn = open_dataset(tmp_path)
    for name, df in small_ds.tables.items():
        assert conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0] == len(df), name
    conn.close()


def test_with_real_engine(scenario, baseline):
    """Celý řetězec na skutečném enginu – přeskočí se, dokud engine v main není hotový."""
    from story2data.engine.simulate import simulate
    try:
        sim = simulate(scenario, baseline)
    except NotImplementedError:
        pytest.skip("engine zatím není v main")
    ds = build_dataset(scenario, baseline, sim)
    assert ds.tables["transaction_items"]["qty"].sum() == sim.store_product_daily["sold"].sum()


# ---------------------------------------------------------------- validate.py
from story2data.data.validate import run_checks  # noqa: E402


@pytest.fixture()
def small_db(tmp_path, small_ds):
    write_dataset(tmp_path, small_ds)
    return tmp_path


def test_all_checks_pass_on_clean_data(small_db):
    conn = open_dataset(small_db)
    res = run_checks(conn)
    conn.close()
    assert len(res) == 13
    assert all(r.passed for r in res), [(r.name, r.detail) for r in res if not r.passed]
    assert [int(r.name.split(".")[0]) for r in res] == list(range(1, 14))


# (číslo kontroly, SQL, které data pokazí) – každá úprava musí shodit PRÁVĚ svou kontrolu
CORRUPTIONS = [
    (2, "UPDATE products SET supplier_id = 'SUP99' WHERE product_id = 'P0001'"),
    (3, "UPDATE deliveries SET delivered_date = '2026-01-01'"),
    (4, "UPDATE inventory_daily SET stock_close = -1 WHERE date = '2026-03-02' AND store_id = 'ST01' AND product_id = 'P0001'"),
    (7, "UPDATE transaction_items SET qty = qty + 1, line_amount = (qty + 1) * unit_price "
        "WHERE transaction_id = 'T0000001' AND line_no = 1"),
    (8, "UPDATE transactions SET total_amount = total_amount + 1 WHERE transaction_id = 'T0000002'"),
    (9, "UPDATE transaction_items SET unit_price = unit_price + 1, line_amount = qty * (unit_price + 1) "
        "WHERE transaction_id = 'T0000003' AND line_no = 1"),
    (10, "UPDATE store_visits_daily SET visitors = 1 WHERE date = '2026-03-03' AND store_id = 'ST02'"),
    (11, "UPDATE complaints SET date = '2025-12-31' WHERE complaint_id = 'CPL000001'"),
    (12, "UPDATE complaints SET reason = 'weather' WHERE complaint_id = 'CPL000002'"),
    (13, "UPDATE supplier_invoices SET amount = amount + 10 WHERE invoice_id = 'INV000001'"),
]


@pytest.mark.parametrize("check_no,sql", CORRUPTIONS, ids=[str(c[0]) for c in CORRUPTIONS])
def test_check_detects_corruption(small_db, check_no, sql):
    w = open_dataset(small_db, read_only=False)
    with w:
        assert w.execute(sql).rowcount >= 1, "úprava nic nezměnila – test je špatně"
    w.close()
    conn = open_dataset(small_db)
    failed = {int(r.name.split(".")[0]) for r in run_checks(conn) if not r.passed}
    conn.close()
    assert check_no in failed, f"kontrola {check_no} chybu nechytila"


# ---------------------------------------------------------------- derived.py (faktury, NPS)
def test_supplier_invoices(small, small_ds):
    sc, b, sim = small
    inv = small_ds.tables["supplier_invoices"]
    assert len(inv) == len(sim.deliveries) and inv["invoice_id"].is_unique
    row = inv.iloc[0]                                         # D000001: P0001, 20 ks, o 2 dny pozdě
    cost = b.products.set_index("product_id").loc["P0001", "unit_cost"]
    assert row["amount"] == pytest.approx(round(20 * cost, 2))
    assert row["late_delivery_credit"] == pytest.approx(round(row["amount"] * 0.04, 2))
    assert row["supplier_id"] == "SUP01" and pd.Timestamp(row["invoice_date"]).date() == sc.period.day_to_date(6)


def test_on_time_delivery_has_no_credit(small):
    from story2data.data.derived import build_supplier_invoices
    sc, b, sim = small
    on_time = SimResult(**{**sim.__dict__, "deliveries": sim.deliveries.assign(delivered_day=4)})
    assert build_supplier_invoices(sc, b, on_time)["late_delivery_credit"].iloc[0] == 0


def test_nps_surveys(small, small_ds):
    sc, b, sim = small
    nps, tx = small_ds.tables["nps_surveys"], small_ds.tables["transactions"]
    assert len(nps) and nps["survey_id"].is_unique
    assert nps["score"].between(0, 10).all() and nps["customer_id"].notna().all()
    assert 0.015 < len(nps) / tx["customer_id"].notna().sum() < 0.05           # ~3 % účtenek s kartou
    home = b.customers.set_index("customer_id")["home_store_id"]
    assert (home.loc[nps["customer_id"]].to_numpy() == nps["store_id"].to_numpy()).mean() > 0.75
    on_receipts = set(zip(tx["customer_id"], tx["store_id"]))                 # dotazník jen po nákupu
    assert all(k in on_receipts for k in zip(nps["customer_id"], nps["store_id"]))
    assert 7.0 < nps["score"].mean() < 9.0                                     # bez velkých výpadků


def test_nps_drops_with_stockouts(small):
    """Stejná náhoda, jen víc vyprodaného zboží → nižší NPS."""
    from story2data.data.derived import build_nps_surveys
    sc, b, sim = small
    tx, _ = expand_transactions(sc, b, sim)
    calm = build_nps_surveys(sc, b, sim, tx)["score"].mean()
    empty = SimResult(**{**sim.__dict__,
                         "store_product_daily": sim.store_product_daily.assign(stock_close=0)})
    assert build_nps_surveys(sc, b, empty, tx)["score"].mean() < calm - 3


def test_parallel_checks_match_sequential(small_db):
    conn = open_dataset(small_db)
    par, seq = run_checks(conn), run_checks(conn, parallel=False)
    conn.close()
    assert [(r.name, r.passed, r.detail) for r in par] == [(r.name, r.passed, r.detail) for r in seq]


def test_supplier_names_match_supplied_categories(baseline):
    """„Dodavatel nápojů“ v příběhu má odpovídat dodavateli, který se jako nápoje i jmenuje."""
    from story2data.data.baseline import _TRADE
    cat = dict(zip(baseline.categories["category_id"], baseline.categories["name"]))
    for sid, name in zip(baseline.suppliers["supplier_id"], baseline.suppliers["name"]):
        supplied = baseline.products.loc[baseline.products["supplier_id"] == sid, "category_id"].unique()
        for c in supplied:
            assert _TRADE[cat[c]].lower() in name.lower(), (sid, name, cat[c])
    assert baseline.suppliers["name"].is_unique
