"""Odvozené tabulky (vrstva "derived" ve schema.py).  Vlastník: Michal.  SHOULD.

supplier_invoices – faktura za každou dodávku:
  amount = qty_delivered × unit_cost (nákupní cena produktu),
  late_delivery_credit = 2 % z částky za každý den zpoždění oproti promised_date (max 30 %).
  → kontrola 13 v validate.py.
nps_surveys – krátký dotazník po nákupu (vzorek účtenek s věrnostní kartou):
  skóre 0–10 kolem průměru, který klesá s podílem vyprodaného zboží v prodejně
  a se stížnostmi na výpadky a ceny za posledních 7 dní. Počítá se jen z POZOROVATELNÝCH dat (zásoby, stížnosti),
  ne z latentní poptávky → analytik může vztah NPS ↔ výpadky v datech sám najít.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from story2data import schema
from story2data.data.expand import _index, to_dates
from story2data.rng import gen
from story2data.scenario import Scenario
from story2data.types import Baseline, SimResult

LATE_CREDIT_PER_DAY = 0.02
LATE_CREDIT_MAX = 0.30

NPS_SAMPLE_SHARE = 0.03          # podíl účtenek s kartou, ke kterým přijde vyplněný dotazník
NPS_BASE_MEAN = 8.9              # bez výpadků a stížností; v klidném období vyjde ~8,2
NPS_OOS_WEIGHT = 12.0            # −1,2 bodu za každých 10 % vyprodaných položek v prodejně
NPS_COMPLAINT_WEIGHT = 1.0       # −1 bod za každou stížnost na 1000 návštěvníků (7denní průměr)
# jen stížnosti, které souvisí s příběhem; quality/service jsou stálý šum, NPS by jen posunuly
NPS_COMPLAINT_REASONS = ("out_of_stock", "price")
NPS_SD = 1.6                     # rozptyl jednotlivých odpovědí
NPS_MOOD_FLOOR = 3.5             # očekávané skóre prodejny neklesne pod tuto hodnotu
_WINDOW = 7


def build_supplier_invoices(scenario: Scenario, baseline: Baseline, sim: SimResult) -> pd.DataFrame:
    cols = list(schema.TABLES["supplier_invoices"]["columns"])
    dl, po = sim.deliveries, sim.purchase_orders
    if dl.empty:
        return pd.DataFrame(columns=cols)
    m = dl.merge(po[["po_id", "supplier_id", "product_id", "promised_day"]], on="po_id", how="left")
    cost = baseline.products.set_index("product_id")["unit_cost"]
    amount = np.round(m["qty_delivered"].to_numpy() * cost.loc[m["product_id"]].to_numpy(), 2)
    late_days = np.maximum(m["delivered_day"].to_numpy() - m["promised_day"].to_numpy(), 0)
    credit = np.round(amount * np.minimum(late_days * LATE_CREDIT_PER_DAY, LATE_CREDIT_MAX), 2)
    df = pd.DataFrame({
        "invoice_id": [f"INV{i:06d}" for i in range(1, len(m) + 1)],
        "delivery_id": m["delivery_id"].to_numpy(),
        "supplier_id": m["supplier_id"].to_numpy(),
        "invoice_date": to_dates(scenario, m["delivered_day"]),      # faktura s dodacím listem
        "amount": amount,
        "late_delivery_credit": credit,
    })
    return df[cols]


def _rolling_sum(x: np.ndarray, window: int) -> np.ndarray:
    """Součet za posledních `window` dní včetně dneška, po ose 0 ([D, S])."""
    c = np.cumsum(x, axis=0)
    out = c.copy()
    out[window:] -= c[:-window]
    return out


def store_day_mood(scenario: Scenario, baseline: Baseline, sim: SimResult) -> np.ndarray:
    """[D, S] očekávané NPS skóre prodejny v daný den (z pozorovatelných dat)."""
    n_days, S = scenario.period.days, len(baseline.stores)
    spd = sim.store_product_daily
    d = spd["day"].to_numpy(dtype=np.int64)
    s = _index(baseline.stores["store_id"], spd["store_id"])
    empty = np.zeros((n_days, S))
    np.add.at(empty, (d, s), (spd["stock_close"].to_numpy() == 0).astype(float))
    oos_share = _rolling_sum(empty, _WINDOW) / (_rolling_sum(np.ones((n_days, S)), _WINDOW) * len(baseline.products))

    visitors = np.zeros((n_days, S))
    sd = sim.store_daily
    visitors[sd["day"].to_numpy(dtype=np.int64), _index(baseline.stores["store_id"], sd["store_id"])] = sd["visitors"]
    complaints = np.zeros((n_days, S))
    cd = sim.complaints_daily
    cd = cd[cd["reason"].isin(NPS_COMPLAINT_REASONS)]
    if len(cd):
        np.add.at(complaints, (cd["day"].to_numpy(dtype=np.int64), _index(baseline.stores["store_id"], cd["store_id"])),
                  cd["count"].to_numpy(dtype=float))
    per_1000 = 1000 * _rolling_sum(complaints, _WINDOW) / np.maximum(_rolling_sum(visitors, _WINDOW), 1)
    # spodní mez: i v nejhorší krizi část zákazníků hodnotí slušně; bez ní vzniká nepřirozená špička na 0
    return np.maximum(NPS_BASE_MEAN - NPS_OOS_WEIGHT * oos_share - NPS_COMPLAINT_WEIGHT * per_1000, NPS_MOOD_FLOOR)


def build_nps_surveys(scenario: Scenario, baseline: Baseline, sim: SimResult,
                      transactions: pd.DataFrame) -> pd.DataFrame:
    """Vzorek účtenek s kartou -> dotazník ve stejný den. Náhoda po dnech (stream "nps")."""
    cols = list(schema.TABLES["nps_surveys"]["columns"])
    loyal = transactions[transactions["customer_id"].notna()]
    if loyal.empty:
        return pd.DataFrame(columns=cols)
    day = ((pd.to_datetime(loyal["date"]) - pd.Timestamp(scenario.period.start)).dt.days).to_numpy()
    o = np.argsort(day, kind="stable")                                # řádky seřazené podle dne
    loyal, day = loyal.iloc[o], day[o]
    s = _index(baseline.stores["store_id"], loyal["store_id"])
    u, z = [], []
    for d, n in enumerate(np.bincount(day, minlength=scenario.period.days)):
        if n:
            g = gen(scenario.seed, "nps", d)
            u.append(g.random(n))
            z.append(g.standard_normal(n))
    u, z = np.concatenate(u), np.concatenate(z)
    pick = u < NPS_SAMPLE_SHARE
    mood = store_day_mood(scenario, baseline, sim)[day[pick], s[pick]]
    score = np.clip(np.round(mood + NPS_SD * z[pick]), 0, 10).astype(np.int64)
    sel = loyal[pick]
    df = pd.DataFrame({
        "survey_id": [f"NPS{i:06d}" for i in range(1, len(sel) + 1)],
        "date": sel["date"].to_numpy(),
        "store_id": sel["store_id"].to_numpy(),
        "customer_id": sel["customer_id"].to_numpy(),
        "score": score,
    })
    return df[cols]

