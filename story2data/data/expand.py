"""Rozpad denních agregátů na účtenky a záznamy.  Vlastník: Michal.  MUST.

transactions + transaction_items z sim.store_product_daily (sold) a sim.store_daily:
  n_receipts[s,d] = round(sum_p sold[s,p,d] / mean_basket_units)   (mean_basket_units ≈ 3, pevné)
  -> konverze = n_receipts / visitors klesá při výpadcích zásob a drží při poklesu návštěvnosti.
  Kusy rozdělit mezi účtenky náhodně (stream "receipts"), součty MUSÍ sedět s sold přesně.
  ~40 % účtenek má customer_id (věrnostní zákazník z daného store), zbytek NULL.
complaints: z sim.complaints_daily, texty ze šablon data/complaint_templates.json
  ({product_name}, {store_name}, {days}), 15–20 variant na důvod.
Vektorizovat (pandas/numpy). Demo scale: celý rozpad < 2 s.

Náhoda se losuje PO DNECH (rng.gen(seed, stream, den)): když se dva runy liší až od dne 60,
účtenky dnů 0..59 vyjdou v obou stejně (pokud se neliší prodeje) → čisté porovnání runů.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from story2data import schema
from story2data.data.baseline import _MEAN_BASKET_UNITS
from story2data.rng import gen
from story2data.scenario import Scenario
from story2data.types import Baseline, SimResult

TEMPLATES_PATH = Path(__file__).resolve().parents[2] / "data" / "complaint_templates.json"
LOYAL_SHARE_RECEIPTS = 0.40      # podíl účtenek s věrnostní kartou
LOYAL_SHARE_COMPLAINTS = 0.50    # podíl stížností od registrovaného zákazníka
_OOS_LOOKBACK_DAYS = 7           # {days} v textu = nejdelší výpadek za posledních 7 dní
AWAY_SHARE_RECEIPTS = 0.15       # podíl účtenek s kartou od zákazníka jiné (ne domovské) prodejny

# Jak velké „balení“ zákazník bere najednou: kusy stejného produktu jdou na účtenku pohromadě.
# (min, max) kusů podle kategorie; neuvedené kategorie = 1–2 ks.
_PACK_BY_CATEGORY = {
    "Pečivo": (2, 6), "Mléčné": (1, 3), "Nápoje": (1, 4), "Ovoce a zelenina": (1, 4),
    "Sladkosti": (1, 3), "Slané snacky": (1, 2), "Konzervy": (1, 3), "Zvířata": (1, 3),
    "Trvanlivé": (1, 2), "Mražené": (1, 2), "Maso": (1, 2), "Lahůdky": (1, 2),
}
_PACK_DEFAULT = (1, 2)

# Stížnosti: šablona důvodu + volitelný úvod a závěr -> stovky různých textů
_COMPLAINT_INTROS = ["", "", "", "Dobrý den. ", "Dobrý den, mám stížnost. ", "Musím si postěžovat. ",
                     "Už to píšu podruhé. ", "Zdravím. ", "Chodím k vám roky, ale tohle ne. ", "Dobrý den, prosím o nápravu. "]
_COMPLAINT_OUTROS = ["", "", "", " Děkuji za vyřízení.", " Takhle to dál nejde.", " Zvažuju, že budu chodit jinam.",
                     " Snad se to zlepší.", " Čekám odpověď.", " Jinak k vám chodím rád.", " Je to škoda.",
                     " Prosím, řešte to.", " Díky."]


# ---------------------------------------------------------------- pomocné funkce
def to_dates(scenario: Scenario, day) -> np.ndarray:
    """Offset dne -> datetime64[D] (vektorově, místo period.day_to_date po jednom)."""
    return np.datetime64(scenario.period.start, "D") + np.asarray(day, dtype=np.int64).astype("timedelta64[D]")


def _index(ids: pd.Series, values) -> np.ndarray:
    idx = pd.Index(ids).get_indexer(values)
    if (idx < 0).any():
        raise ValueError("SimResult obsahuje ID, která nejsou v baseline")
    return idx


def _per_day_uniform(seed: int, stream: str, day_counts: np.ndarray, n_cols: int, *extra_key: int) -> np.ndarray:
    """Pro každý den d vylosuje gen(seed, stream, d, *extra_key).random((n_cols, n_d)) a spojí.
    Vstupní řádky musí být seřazené podle dne. Výstup [n_cols, sum(n_d)]."""
    parts = [gen(seed, stream, d, *extra_key).random((n_cols, int(n))) for d, n in enumerate(day_counts) if n]
    return np.concatenate(parts, axis=1) if parts else np.empty((n_cols, 0))


def _assign_customers(seed: int, baseline: Baseline, store_idx: np.ndarray, day_counts: np.ndarray,
                      share: float, key: int, away_share: float = 0.0) -> np.ndarray:
    """customer_id s pravděpodobností `share`, jinak None. Zákazník je z domovské prodejny,
    s pravděpodobností `away_share` kdokoli ze sítě (nakupuje cestou, v práci…).
    Řádky musí být seřazené podle dne."""
    cust = baseline.customers
    home = _index(baseline.stores["store_id"], cust["home_store_id"])
    order = np.argsort(home, kind="stable")
    ids = cust["customer_id"].to_numpy(dtype=object)[order]
    counts = np.bincount(home, minlength=len(baseline.stores))
    starts = np.cumsum(counts) - counts
    n_all = len(ids)

    u = _per_day_uniform(seed, "customers", day_counts, 3, key)
    n_here = counts[store_idx]
    away = (u[2] < away_share) & (n_all > 0)
    has = (u[0] < share) & ((n_here > 0) | away)
    pick = starts[store_idx] + np.minimum((u[1] * n_here).astype(np.int64), np.maximum(n_here - 1, 0))
    pick_any = np.minimum((u[1] * n_all).astype(np.int64), max(n_all - 1, 0))
    pick = np.where(away, pick_any, pick)
    out = np.full(len(store_idx), None, dtype=object)
    out[has] = ids[pick[has]]
    return out


def _ids(prefix: str, n: int, width: int) -> np.ndarray:
    return np.array([f"{prefix}{i:0{width}d}" for i in range(1, n + 1)], dtype=object)


# ---------------------------------------------------------------- účtenky
def expand_transactions(scenario: Scenario, baseline: Baseline, sim: SimResult) -> tuple[pd.DataFrame, pd.DataFrame]:
    """-> (transactions, transaction_items)

    Postup (vše vektorově, náhoda po dnech):
      1. prodané kusy (den, prodejna, produkt) se rozdělí na balení podle kategorie
         (pečivo 2–6 ks, mléčné 1–3 ks…, stream "packs"),
      2. skupina = (den, prodejna); počet účtenek R = round(kusy / 3), min 1, max návštěvníci i počet balení,
      3. balení ve skupině náhodně zamíchat; prvních R balení dostane každá účtenka po jednom
         (žádná účtenka není prázdná), zbytek se rozhodí náhodně,
      4. stejné (účtenka, produkt) se sečtou do jednoho řádku s qty.
    """
    seed, n_days = scenario.seed, scenario.period.days
    S, P = len(baseline.stores), len(baseline.products)
    store_ids = baseline.stores["store_id"].to_numpy(dtype=object)
    product_ids = baseline.products["product_id"].to_numpy(dtype=object)
    spd = sim.store_product_daily
    # skutečná prodejní cena po dnech (ceník × naše slevy/zdražení z enginu)
    price = np.empty((n_days, S, P))
    price[spd["day"].to_numpy(dtype=np.int64),
          _index(baseline.stores["store_id"], spd["store_id"].to_numpy()),
          _index(baseline.products["product_id"], spd["product_id"].to_numpy())] = spd["unit_price"].to_numpy(dtype=float)

    sold = spd["sold"].to_numpy(dtype=np.int64)
    nz = sold > 0
    day = spd["day"].to_numpy(dtype=np.int64)[nz]
    s = _index(baseline.stores["store_id"], spd["store_id"].to_numpy()[nz])
    p = _index(baseline.products["product_id"], spd["product_id"].to_numpy()[nz])
    q = sold[nz]

    # 1. rozbalení na balení (kusy stejného produktu, které zákazník bere najednou),
    #    seřazené podle (den, prodejna, produkt) – nezávisle na pořadí řádků SimResult
    o = np.lexsort((p, s, day))
    day_o, p_o, q_o = day[o], p[o], q[o]
    g_row = day_o * S + s[o]                                    # skupina = den × prodejna
    cat_name = dict(zip(baseline.categories["category_id"], baseline.categories["name"]))
    packs = np.array([_PACK_BY_CATEGORY.get(cat_name.get(c, ""), _PACK_DEFAULT)
                      for c in baseline.products["category_id"]], dtype=np.int64)   # [P, 2]
    lo, hi = packs[p_o, 0], packs[p_o, 1]
    u_pack = _per_day_uniform(seed, "packs", np.bincount(day_o, minlength=n_days), 1)[0]
    k = np.minimum(lo + (u_pack * (hi - lo + 1)).astype(np.int64), hi)     # velikost balení pro řádek
    nb = -(-q_o // k)                                                       # počet balení (ceil)
    b_row = np.repeat(np.arange(len(q_o)), nb)
    b_j = np.arange(len(b_row)) - np.repeat(np.cumsum(nb) - nb, nb)
    b_size = np.minimum(k[b_row], q_o[b_row] - b_j * k[b_row])
    unit_g, unit_p = g_row[b_row], p_o[b_row]                   # dál pracujeme s balením jako s „kusem“
    n_units = len(unit_g)

    # 2. počet účtenek ve skupině (podle kusů; nesmí být víc účtenek než balení)
    pieces_g = np.bincount(unit_g, weights=b_size, minlength=n_days * S).astype(np.int64)
    units_g = np.bincount(unit_g, minlength=n_days * S)
    visitors = np.zeros(n_days * S, dtype=np.int64)
    sd = sim.store_daily
    visitors[sd["day"].to_numpy(dtype=np.int64) * S + _index(baseline.stores["store_id"], sd["store_id"])] = \
        sd["visitors"].to_numpy(dtype=np.int64)
    R = np.where(units_g > 0,
                 np.minimum(np.minimum(np.maximum(np.round(pieces_g / _MEAN_BASKET_UNITS), 1),
                                       np.maximum(visitors, 1)), units_g),
                 0).astype(np.int64)

    # 3. zamíchat balení ve skupině a rozdělit do účtenek (náhoda po dnech, stream "receipts")
    units_per_day = units_g.reshape(n_days, S).sum(axis=1)
    u = _per_day_uniform(seed, "receipts", units_per_day, 2)
    perm = np.argsort(unit_g + u[0], kind="stable")             # celé číslo skupiny + [0,1) = míchání uvnitř
    unit_p, b_size = unit_p[perm], b_size[perm]
    g_start = np.cumsum(units_g) - units_g
    pos = np.arange(n_units) - g_start[unit_g]
    R_u = R[unit_g]
    r_local = np.where(pos < R_u, pos, np.minimum((u[1] * R_u).astype(np.int64), R_u - 1))
    r_offset = np.cumsum(R) - R                                 # účtenky číslované podle (den, prodejna)
    rid = r_offset[unit_g] + r_local

    # 4. řádky účtenek: (účtenka, produkt) -> qty (součet kusů v balení)
    key, inv = np.unique(rid * P + unit_p, return_inverse=True)
    qty = np.bincount(inv, weights=b_size, minlength=len(key)).astype(np.int64)
    item_rid, item_p = key // P, key % P
    n_tx = int(R.sum())
    first = np.searchsorted(item_rid, np.arange(n_tx))
    line_no = np.arange(len(key)) - first[item_rid] + 1
    item_g = np.repeat(np.arange(n_days * S), R)[item_rid]       # (den × prodejna) účtenky
    unit_price = price[item_g // S, item_g % S, item_p]
    line_amount = np.round(qty * unit_price, 2)

    tx_g = np.repeat(np.arange(n_days * S), R)
    tx_day, tx_s = tx_g // S, tx_g % S
    tx_ids = _ids("T", n_tx, 7)
    transactions = pd.DataFrame({
        "transaction_id": tx_ids,
        "date": to_dates(scenario, tx_day),
        "store_id": store_ids[tx_s],
        "customer_id": _assign_customers(seed, baseline, tx_s, R.reshape(n_days, S).sum(axis=1),
                                         LOYAL_SHARE_RECEIPTS, key=0, away_share=AWAY_SHARE_RECEIPTS),
        "total_amount": np.round(np.bincount(item_rid, weights=line_amount, minlength=n_tx), 2),
        "n_items": np.bincount(item_rid, minlength=n_tx),
    })
    items = pd.DataFrame({
        "transaction_id": tx_ids[item_rid], "line_no": line_no, "product_id": product_ids[item_p],
        "qty": qty, "unit_price": unit_price, "line_amount": line_amount,
    })
    return (transactions[list(schema.TABLES["transactions"]["columns"])],
            items[list(schema.TABLES["transaction_items"]["columns"])])


# ---------------------------------------------------------------- stížnosti
@lru_cache(maxsize=1)
def load_templates() -> dict[str, list[str]]:
    with open(TEMPLATES_PATH, encoding="utf-8") as f:
        return json.load(f)


def _stockout_days(scenario: Scenario, baseline: Baseline, sim: SimResult) -> np.ndarray:
    """[D, S, P] délka probíhajícího výpadku (stock_close == 0), max za posledních 7 dní.
    Počítá se z pozorovatelných zásob, ne z latentní poptávky."""
    n_days, S, P = scenario.period.days, len(baseline.stores), len(baseline.products)
    spd = sim.store_product_daily
    empty = np.zeros((n_days, S, P), dtype=bool)
    empty[spd["day"].to_numpy(dtype=np.int64),
          _index(baseline.stores["store_id"], spd["store_id"]),
          _index(baseline.products["product_id"], spd["product_id"])] = spd["stock_close"].to_numpy() == 0
    run = np.zeros((n_days, S, P), dtype=np.int32)
    for d in range(n_days):
        run[d] = (run[d - 1] + 1) * empty[d] if d else empty[d]
    out = run.copy()
    for k in range(1, _OOS_LOOKBACK_DAYS + 1):
        out[k:] = np.maximum(out[k:], run[:-k])
    return out


def expand_complaints(scenario: Scenario, baseline: Baseline, sim: SimResult) -> pd.DataFrame:
    """Řádek za každou stížnost z sim.complaints_daily (count -> count řádků).
    product_id jen u out_of_stock; ~50 % s customer_id; text ze šablon (stream "texts", po dnech)."""
    cols = list(schema.TABLES["complaints"]["columns"])
    cd = sim.complaints_daily
    cd = cd[cd["count"] > 0]
    if cd.empty:
        return pd.DataFrame({c: pd.Series(dtype=object) for c in cols})

    seed = scenario.seed
    n_days = scenario.period.days
    stores, products = baseline.stores, baseline.products
    day = cd["day"].to_numpy(dtype=np.int64)
    s = _index(stores["store_id"], cd["store_id"])
    prod = cd["product_id"].to_numpy(dtype=object)
    has_p = pd.notna(prod)
    p = np.full(len(cd), -1, dtype=np.int64)
    p[has_p] = _index(products["product_id"], prod[has_p])
    reasons = cd["reason"].to_numpy(dtype=object)
    reason_names = sorted(set(reasons))
    r = np.array([reason_names.index(x) for x in reasons])

    o = np.lexsort((p, r, s, day))                             # deterministické pořadí
    cnt = cd["count"].to_numpy(dtype=np.int64)[o]
    day, s, p, r = (np.repeat(a[o], cnt) for a in (day, s, p, r))
    n = len(day)
    day_counts = np.bincount(day, minlength=n_days)

    customer = _assign_customers(seed, baseline, s, day_counts, LOYAL_SHARE_COMPLAINTS, key=1)

    templates = load_templates()
    u3 = _per_day_uniform(seed, "texts", day_counts, 3)
    u = u3[0]
    intro = np.minimum((u3[1] * len(_COMPLAINT_INTROS)).astype(np.int64), len(_COMPLAINT_INTROS) - 1)
    outro = np.minimum((u3[2] * len(_COMPLAINT_OUTROS)).astype(np.int64), len(_COMPLAINT_OUTROS) - 1)
    oos_days = _stockout_days(scenario, baseline, sim)
    store_name = stores["name"].to_numpy(dtype=object)
    product_name = products["name"].to_numpy(dtype=object)
    texts = []
    for i in range(n):
        variants = templates[reason_names[r[i]]]
        tpl = variants[min(int(u[i] * len(variants)), len(variants) - 1)]
        body = tpl.format(
            store_name=store_name[s[i]],
            product_name=product_name[p[i]] if p[i] >= 0 else "zboží",
            days=max(int(oos_days[day[i], s[i], p[i]]), 1) if p[i] >= 0 else 1,
        )
        texts.append(f"{_COMPLAINT_INTROS[intro[i]]}{body}{_COMPLAINT_OUTROS[outro[i]]}")

    product_out = np.full(n, None, dtype=object)
    product_out[p >= 0] = products["product_id"].to_numpy(dtype=object)[p[p >= 0]]
    df = pd.DataFrame({
        "complaint_id": _ids("CPL", n, 6),
        "date": to_dates(scenario, day),
        "store_id": stores["store_id"].to_numpy(dtype=object)[s],
        "customer_id": customer,
        "product_id": product_out,
        "reason": np.array(reason_names, dtype=object)[r],
        "text": texts,
    })
    return df[cols]
