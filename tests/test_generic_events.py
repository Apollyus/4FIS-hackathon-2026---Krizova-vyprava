"""Obecné stavební bloky: demand_shift, price_change, role background, data_issues."""
from __future__ import annotations

import sqlite3

import numpy as np
import pytest

from story2data import story
from story2data.data.baseline import build_baseline
from story2data.data.quality import apply_data_issues, describe_issues
from story2data.engine.simulate import simulate
from story2data.llm import interpreter
from story2data.scenario import Scenario

ZRNKO = ("E‑shop „Zrnko“ (výběrová káva); Zákazníci (~2 000)… Produkty (~40)… Objednávky (~12 000); "
         "Black Friday 27. 11.: zhruba 5× víc objednávek než běžný den, průměrná sleva 20 %; "
         "Léto je slabší: červenec a srpen o ~25 % méně objednávek; "
         "Předplatitelé tvoří asi 15 % zákazníků, ale ~40 % tržeb; "
         "Duben: výpadek dopravce PPL na týden, víc zrušených objednávek a pak skok u Zásilkovny; "
         "Asi 3 % objednávek se vrací, nejvíc u mlýnků; duplicitní zákazníci, chybějící město, překlep v e‑mailu")


@pytest.fixture(autouse=True)
def no_llm(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "none")


def _scenario(events, **kw) -> Scenario:
    return Scenario.model_validate({"scenario_id": "gen", "period": {"start": "2026-01-01", "days": 60},
                                    "events": events, **kw})


def _revenue_by_day(sim):
    return sim.store_product_daily.groupby("day")["revenue"].sum().to_numpy()


def test_demand_shift_moves_traffic_only_in_window():
    sc = _scenario([{"event_id": "E1", "type": "demand_shift", "start_day": 20, "duration_days": 10,
                     "params": {"change_pct": 100}}])
    b = build_baseline(sc)
    sim, cf = simulate(sc, b), simulate(sc.counterfactual(), b)
    vis, vis_cf = (s.store_daily.groupby("day")["visitors"].sum().to_numpy() for s in (sim, cf))
    assert np.array_equal(vis[:20], vis_cf[:20])
    assert (vis[20:30] / vis_cf[20:30]).mean() == pytest.approx(2.0, rel=0.05)


def test_demand_shift_with_category_changes_only_that_category():
    sc = _scenario([{"event_id": "E1", "type": "demand_shift", "start_day": 10,
                     "params": {"change_pct": 80, "category_id": "CAT02"}}])
    b = build_baseline(sc)
    sim, cf = simulate(sc, b), simulate(sc.counterfactual(), b)
    cat = b.products.set_index("product_id")["category_id"]

    def demand(s, inside):
        d = s.store_product_daily[s.store_product_daily["day"] >= 10]
        m = d["product_id"].map(cat).eq("CAT02") == inside
        return d.loc[m, "demand"].sum()
    assert demand(sim, True) > 1.6 * demand(cf, True)
    vis, vis_cf = (x.store_daily.groupby("day")["visitors"].sum() for x in (sim, cf))
    assert np.array_equal(vis[:10], vis_cf[:10])
    assert vis.sum() / vis_cf.sum() == pytest.approx(1.0, abs=0.03)    # návštěvnost drží (jen churn z výpadků)


def test_price_change_lowers_price_and_raises_volume():
    sc = _scenario([{"event_id": "E1", "type": "price_change", "start_day": 30, "duration_days": 5,
                     "params": {"change_pct": -20}}])
    b = build_baseline(sc)
    sim, cf = simulate(sc, b), simulate(sc.counterfactual(), b)
    spd, spd_cf = sim.store_product_daily, cf.store_product_daily
    in_win = spd["day"].between(30, 34)
    ratio = (spd.loc[in_win, "unit_price"] / spd_cf.loc[in_win, "unit_price"]).round(2)
    assert ratio.between(0.79, 0.81).all()
    assert (spd.loc[~in_win, "unit_price"] == spd_cf.loc[~in_win, "unit_price"]).all()
    assert spd.loc[in_win, "demand"].sum() > 1.2 * spd_cf.loc[in_win, "demand"].sum()


def test_background_role_stays_in_counterfactual():
    sc = _scenario([{"event_id": "E1", "type": "demand_shift", "role": "background", "start_day": 5,
                     "params": {"change_pct": -25}},
                    {"event_id": "E2", "type": "demand_shift", "start_day": 40, "params": {"change_pct": 50}}])
    assert [e.event_id for e in sc.counterfactual().events] == ["E1"]


def test_data_issues_keep_keys_and_are_described():
    sc = _scenario([], data_issues={"duplicate_customers_pct": 5, "missing_values_pct": 10, "typos_pct": 10})
    b = build_baseline(sc)
    clean = {t: getattr(b, t) for t in ("customers", "stores", "products")}
    dirty = apply_data_issues(clean, sc)
    n = len(clean["customers"])
    assert len(dirty["customers"]) == n + round(n * 0.05)
    assert dirty["customers"]["customer_id"].is_unique
    assert dirty["customers"]["segment"].isna().sum() == round(len(dirty["customers"]) * 0.10)
    assert clean["customers"]["segment"].notna().all()                  # baseline se nezměnil
    info = describe_issues(sc, clean)
    assert len(info["duplicate_customer_ids"]) == round(n * 0.05) and info["typos"]["products.name"] > 0


def test_generic_scenario_passes_all_checks(tmp_path, monkeypatch):
    import json

    from story2data import config
    from story2data.pipeline import run
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path)
    sc = _scenario([{"event_id": "E1", "type": "price_change", "start_day": 20, "duration_days": 3,
                     "params": {"change_pct": -15, "category_id": "CAT03"}},
                    {"event_id": "E2", "type": "demand_shift", "start_day": 20, "duration_days": 3,
                     "params": {"change_pct": 300}}],
                   data_issues={"duplicate_customers_pct": 3, "missing_values_pct": 5, "typos_pct": 5})
    res = run(sc, force=True)
    assert all(c.passed for c in res.checks), [c for c in res.checks if not c.passed]
    con = sqlite3.connect(res.dataset_path)
    assert con.execute("SELECT change_pct, category_id FROM price_changes").fetchall() == [(-15.0, "CAT03")]
    truth = json.loads((tmp_path / res.run_id / "_truth" / "ground_truth.json").read_text())
    assert truth["events"][0]["entity"] == "CAT03" and truth["data_issues"]["duplicate_customer_ids"]


def test_heuristic_reads_eshop_story():
    sc = story.scenario_from_story(ZRNKO)
    c = sc.company
    assert (c.n_customers, c.n_products, c.n_stores) == (2000, 40, 4) and sc.period.days == 365
    ev = {(e.type, e.role): e for e in sc.events}
    bf = ev[("demand_shift", "cause")]
    assert sc.period.day_to_date(bf.start_day).isoformat() == "2026-11-27" and bf.params["change_pct"] == 400
    assert ev[("price_change", "cause")].params["change_pct"] == -20
    summer = ev[("demand_shift", "background")]
    assert sc.period.day_to_date(summer.start_day).isoformat() == "2026-07-01" and summer.duration_days == 62
    assert sc.data_issues and sc.data_issues.duplicate_customers_pct > 0
    parts = " ".join(sc.interpretation.unsupported_parts)
    assert "PPL" in parts and "vrací" in parts and "Předplatitelé" in parts
    assert "Zrnko" not in parts                                         # popis firmy není „nepodporovaný“


def test_interpreter_accepts_generic_events_and_clamps():
    sc = Scenario(scenario_id="x")
    b = build_baseline(sc)
    out = {"status": "supported", "notes": [], "unsupported_parts": [], "events": [
        {"type": "demand_shift", "role": "background", "start_day": 10, "ramp_days": 0, "duration_days": 30,
         "params": {"supplier_id": None, "max_delay_days": None, "region_id": None, "price_cut_pct": None,
                    "traffic_uplift_pct": None, "change_pct": 5000, "category_id": "CAT01"}},
        {"type": "price_change", "role": "cause", "start_day": 50, "ramp_days": 0, "duration_days": 1,
         "params": {"supplier_id": None, "max_delay_days": None, "region_id": "REG1", "price_cut_pct": None,
                    "traffic_uplift_pct": None, "change_pct": -20, "category_id": None}}]}
    res = interpreter._assemble(out, "t", b, sc)
    assert res.events[0].params == {"change_pct": 900, "region_id": None, "category_id": "CAT01"}
    assert res.events[1].params["region_id"] == "REG1"
    bad = {**out, "events": [{**out["events"][0], "params": {**out["events"][0]["params"], "category_id": "CAT99"}}]}
    with pytest.raises(ValueError, match="CAT99"):
        interpreter._assemble(bad, "t", b, sc)
