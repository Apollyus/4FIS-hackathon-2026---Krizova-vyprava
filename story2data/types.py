"""Datové struktury předávané mezi moduly.  KONTRAKT.

Tok:  Scenario --(Michal: build_baseline)--> Baseline
      Scenario + Baseline --(Michael: simulate)--> SimResult
      Baseline + SimResult --(Michal: build_dataset)--> Dataset  -> dataset.sqlite
      Scenario + SimResult + SimResult(cf) --(Vojta: build_ground_truth)--> GroundTruth -> _truth/
      dataset.sqlite --(Vojta: analytics)--> Findings   (analytika NIKDY nečte _truth/)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd


@dataclass
class Baseline:
    """Kmenová data + skryté parametry firmy. Generuje Michal (story2data/data/baseline.py).

    Deterministické jen z (seed, company) – NEZÁVISÍ na událostech, takže ID (SUP03, REG2…)
    existují dřív, než LLM napíše scénář.
    """
    # exportované tabulky (sloupce přesně dle schema.TABLES)
    regions: pd.DataFrame
    categories: pd.DataFrame
    stores: pd.DataFrame
    suppliers: pd.DataFrame
    products: pd.DataFrame
    customers: pd.DataFrame
    # skryté parametry pro engine (neexportují se). Pořadí = pořadí řádků v stores / products.
    store_base_visitors: np.ndarray        # [S] průměrná denní návštěvnost
    propensity: np.ndarray                 # [S, P] průměrné kusy produktu na 1 návštěvníka
    substitute_of: np.ndarray              # [P] index náhradního produktu (stejná kategorie, jiný dodavatel), -1 = žádný
    reorder_point: np.ndarray              # [S, P] kusy
    order_up_to: np.ndarray                # [S, P] kusy
    initial_stock: np.ndarray              # [S, P] kusy
    dow_profile: np.ndarray                # [7] násobič návštěvnosti po dnech v týdnu (0 = pondělí)

    def summary_for_llm(self) -> str:
        """Krátký textový popis firmy pro prompt interpreteru (dodavatelé a co dodávají, regiony).
        Implementuje Michal."""
        raise NotImplementedError


@dataclass
class SimResult:
    """Výstup enginu (Michael). Vše po dnech, agregovaně store × product × den.

    Sloupec `day` = offset od period.start (int). Převod na datum dělá data vrstva.
    """
    store_product_daily: pd.DataFrame   # day, store_id, product_id, demand, sold, lost, substituted_in,
                                        # stock_open, received, stock_close, unit_price, revenue
    store_daily: pd.DataFrame           # day, store_id, visitors
    purchase_orders: pd.DataFrame       # po_id, supplier_id, store_id, product_id, order_day, promised_day, qty_ordered
    deliveries: pd.DataFrame            # delivery_id, po_id, delivered_day, qty_delivered
    competitor_prices: pd.DataFrame     # day, region_id, category_id, competitor_price_index
    complaints_daily: pd.DataFrame      # day, store_id, product_id (nullable), reason, count
    drivers: pd.DataFrame               # day, entity_type, entity_id, driver, value  – hodnoty, které měnily mechaniky
                                        # (např. lead_time_extra pro SUP03). Jen pro ground truth, neexportuje se.
    timings: dict[str, float] = field(default_factory=dict)


@dataclass
class Dataset:
    """Exportované tabulky (klíč = název z schema.TABLES). Vyrábí Michal."""
    tables: dict[str, pd.DataFrame]


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str = ""


@dataclass
class GroundTruth:
    """Skrytá pravda. Ukládá se do runs/<id>/_truth/ground_truth.json. Vyrábí Vojta."""
    events: list[dict[str, Any]]        # co se stalo: event_id, type, role, start_date, entity, intensity…
    propagation: list[dict[str, Any]]   # kam se to propsalo: event_id, table, metric, first_effect_date, lag_days
    counterfactual: dict[str, Any]      # revenue_actual, revenue_cf, gap_abs, gap_pct (celkem + po skupinách)


@dataclass
class RunResult:
    run_id: str
    run_dir: str
    dataset_path: str                   # runs/<id>/dataset.sqlite
    checks: list[CheckResult]
    timings: dict[str, float]
