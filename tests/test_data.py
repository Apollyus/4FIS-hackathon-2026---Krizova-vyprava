"""Testy datové vrstvy.  Vlastník: Michal."""
from __future__ import annotations

import json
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
    assert baseline.propensity.sum(axis=1) == pytest.approx(1.95)


def test_summary_for_llm(baseline):
    text = summary_for_llm(baseline)
    assert "SUP03" in text and "REG2" in text
