"""Automatické vyšetřování: symptom -> lokalizace -> mechanismus.  Vlastník: Vojta.  MUST.

1. Symptom: zlom v total revenue.
2. Lokalizace: decompose po region / category / store, detect na každé složce, seřadit podle score.
3. Mechanismus: pro nejsilnější skupiny doplňkové řady – dostupnost zásob (inventory_daily stock_close==0),
   zpoždění dodávek (deliveries.delivered_date - purchase_orders.promised_date po dodavateli),
   index cen konkurence (competitor_price_checks), kampaně (marketing_campaigns), stížnosti po důvodech.
4. Alternativy: u každé kandidátní příčiny důkaz pro/proti (např. kampaň proběhla, ale nevysvětluje výpadky).
Výstup Findings se zobrazuje na obrazovce Vyšetřování a jde do výukového balíčku.

Čte JEN dataset.sqlite (nikdy _truth/, ani scénář).  Hypotézy jsou pravidla „důkaz pro/proti“ s pevnými
váhami (součet pro − součet proti, ořez na 0..1) – jde je vysvětlit jednou větou a nelaďí se podle scénářů.
Typy příčin jsou stejné jako v odpovědi agenta (CONTRACT §8): supplier_delay | competitor_price_war |
marketing_campaign | none.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

import pandas as pd

from story2data.analytics.changepoint import Changepoint, detect
from story2data.analytics.decomposition import complete_weeks, decompose, week_start

MAX_LOCALIZED = 25
CAMPAIGN_SLACK_DAYS = 7      # tolerance při shodě zlomu návštěvnosti s oknem kampaně
SYMPTOM_LAG_DAYS = 21        # příčina nesmí začít o víc než tolik dní po symptomu


@dataclass
class Findings:
    symptom: Changepoint | None
    localized: list[Changepoint] = field(default_factory=list)
    mechanisms: list[Changepoint] = field(default_factory=list)
    hypotheses: list[dict] = field(default_factory=list)   # {cause, entity, support: [...], against: [...], score}
    series: dict[str, list[dict]] = field(default_factory=dict)  # "metric|group" -> [{date, value}] pro grafy mechanismu


# ----------------------------------------------------------------------------- řady mechanismů

def _weekly_series(conn: sqlite3.Connection, sql: str, weeks: set[str], how: str) -> dict[str, pd.Series]:
    """SQL vrací [date, grp, v, n]; -> {grp: týdenní Series (index = pondělí)}.
    how = 'mean' (vážený průměr přes n) | 'sum' (chybějící týdny = 0)."""
    df = pd.read_sql_query(sql, conn)
    out: dict[str, pd.Series] = {}
    if df.empty:
        return out
    df["period"] = week_start(df["date"])
    df = df[df["period"].isin(weeks)]
    order = sorted(weeks)
    for grp, part in df.groupby("grp"):
        if how == "sum":
            s = part.groupby("period")["v"].sum().reindex(order, fill_value=0.0)
        else:
            g = part.assign(w=part["v"] * part["n"]).groupby("period")[["w", "n"]].sum()
            s = (g["w"] / g["n"]).reindex(order)
        out[str(grp)] = s.astype(float)
    return out


def _mechanism_series(conn: sqlite3.Connection, weeks: set[str]) -> dict[str, dict[str, pd.Series]]:
    return {
        "stockout_share": _weekly_series(conn, (
            "SELECT i.date AS date, p.supplier_id AS grp, "
            "       AVG(CASE WHEN i.stock_close = 0 THEN 1.0 ELSE 0.0 END) AS v, COUNT(*) AS n "
            "FROM inventory_daily i JOIN products p ON p.product_id = i.product_id "
            "GROUP BY i.date, p.supplier_id"), weeks, "mean"),
        "delivery_delay": _weekly_series(conn, (
            "SELECT d.delivered_date AS date, o.supplier_id AS grp, "
            "       AVG(julianday(d.delivered_date) - julianday(o.promised_date)) AS v, COUNT(*) AS n "
            "FROM deliveries d JOIN purchase_orders o ON o.po_id = d.po_id "
            "GROUP BY d.delivered_date, o.supplier_id"), weeks, "mean"),
        "competitor_price_index": _weekly_series(conn, (
            "SELECT check_date AS date, region_id AS grp, AVG(competitor_price_index) AS v, COUNT(*) AS n "
            "FROM competitor_price_checks GROUP BY check_date, region_id"), weeks, "mean"),
        "complaints": _weekly_series(conn, (
            "SELECT date, reason AS grp, COUNT(*) AS v, 1 AS n FROM complaints GROUP BY date, reason"), weeks, "sum"),
    }


def _complaint_series(conn: sqlite3.Connection, weeks: set[str]) -> dict[str, dict[str, pd.Series]]:
    """Stížnosti přiřazené entitě hypotézy: „není skladem“ po dodavateli (přes produkt),
    „drahé“ po regionu (přes prodejnu). Jen pro důkazy v hypotézách, ne do grafů."""
    return {
        "complaints_oos": _weekly_series(conn, (
            "SELECT c.date AS date, p.supplier_id AS grp, COUNT(*) AS v, 1 AS n "
            "FROM complaints c JOIN products p ON p.product_id = c.product_id "
            "WHERE c.reason = 'out_of_stock' GROUP BY c.date, p.supplier_id"), weeks, "sum"),
        "complaints_price": _weekly_series(conn, (
            "SELECT c.date AS date, s.region_id AS grp, COUNT(*) AS v, 1 AS n "
            "FROM complaints c JOIN stores s ON s.store_id = c.store_id "
            "WHERE c.reason = 'price' GROUP BY c.date, s.region_id"), weeks, "sum"),
    }


def _to_points(s: pd.Series) -> list[dict]:
    return [{"date": str(d), "value": round(float(v), 4)} for d, v in s.dropna().items()]


# ----------------------------------------------------------------------------- hypotézy

class _Evidence:
    def __init__(self) -> None:
        self.pro: list[tuple[str, float]] = []
        self.con: list[tuple[str, float]] = []

    def score(self) -> float:
        return round(min(1.0, max(0.0, sum(w for _, w in self.pro) - sum(w for _, w in self.con))), 2)

    def as_hypothesis(self, cause: str, entity: str | None) -> dict:
        return {"cause": cause, "entity": entity, "support": [t for t, _ in self.pro],
                "against": [t for t, _ in self.con], "score": self.score()}


def _pct(cp: Changepoint) -> str:
    return f"{cp.magnitude_pct:+.0f} %"


def _days_apart(a: str, b: str) -> int:
    return (pd.Timestamp(a) - pd.Timestamp(b)).days


def _supplier_hypotheses(cps, mech, supplier_cats, symptom) -> list[dict]:
    drops = [cp for (m, _), cp in cps.items() if m in ("conversion", "revenue") and cp.direction == "down"]
    drop_cats = {cp.group for cp in drops if cp.group.startswith("CAT")}
    suppliers = sorted({g for metric in ("delivery_delay", "stockout_share") for g in mech[metric]
                        if (metric, g) in cps and cps[(metric, g)].direction == "up"})
    out = []
    for sup in suppliers:
        ev, cats = _Evidence(), sorted(supplier_cats.get(sup, []))
        delay, stock = cps.get(("delivery_delay", sup)), cps.get(("stockout_share", sup))
        if delay and delay.direction == "up":
            ev.pro.append((f"Dodávky od {sup} chodí později od {delay.date} (zpoždění {_pct(delay)} oproti normálu).", 0.35))
        elif sup in mech["delivery_delay"]:
            ev.con.append((f"Dodávky od {sup} chodí včas; vyprodané zboží může být jen poptávka přelitá od jiného dodavatele.", 0.30))
        if stock and stock.direction == "up":
            ev.pro.append((f"Roste podíl nulových zásob u produktů {sup} od {stock.date}.", 0.25))
        hit = sorted(drop_cats & set(cats))
        if hit:
            ev.pro.append((f"Klesá konverze/tržby v kategoriích dodavatele: {', '.join(hit)}.", 0.30))
        elif drop_cats:
            ev.con.append((f"Pokles tržeb je v kategoriích {', '.join(sorted(drop_cats))}, ne u produktů {sup}.", 0.30))
        oos = cps.get(("complaints_oos", sup))
        if oos and oos.direction == "up":
            ev.pro.append((f"Přibývá stížností „není skladem“ na produkty {sup} od {oos.date}.", 0.10))
        first = min([cp.date for cp in (delay, stock) if cp], default=None)
        if symptom and first and _days_apart(first, symptom.date) > SYMPTOM_LAG_DAYS:
            ev.con.append((f"Zpoždění začalo až {first}, tržby klesaly dřív ({symptom.date}).", 0.20))
        out.append(ev.as_hypothesis("supplier_delay", sup))
    return out


def _price_war_hypotheses(cps, mech, region_prefix_hits) -> list[dict]:
    regions = sorted({g for g in mech["competitor_price_index"]
                      if (("competitor_price_index", g) in cps
                          and cps[("competitor_price_index", g)].direction == "down")}
                     | {cp.group for (m, _), cp in cps.items()
                        if m == "visitors" and cp.direction == "down" and cp.group.startswith("REG")})
    out = []
    for reg in regions:
        ev = _Evidence()
        idx, vis = cps.get(("competitor_price_index", reg)), cps.get(("visitors", reg))
        if idx and idx.direction == "down":
            ev.pro.append((f"Konkurence v {reg} zlevnila od {idx.date} (cenový index {_pct(idx)}).", 0.35))
        if vis and vis.direction == "down":
            ev.pro.append((f"Návštěvnost v {reg} klesla od {vis.date} ({_pct(vis)}).", 0.35))
        elif idx:
            ev.con.append((f"Návštěvnost v {reg} se po zlevnění konkurence nezměnila.", 0.30))
        cats = region_prefix_hits.get(reg, [])
        if cats:
            ev.pro.append((f"Pokles konverze/tržeb v {reg} v kategoriích: {', '.join(cats)}.", 0.15))
        price = cps.get(("complaints_price", reg))
        if price and price.direction == "up":
            ev.pro.append((f"Přibývá stížností na cenu v {reg} od {price.date}.", 0.15))
        out.append(ev.as_hypothesis("competitor_price_war", reg))
    return out


def _campaign_hypotheses(conn, cps, symptom) -> list[dict]:
    camps = pd.read_sql_query(
        "SELECT campaign_id, name, region_id, start_date, end_date FROM marketing_campaigns", conn)
    out = []
    for c in camps.itertuples():
        ev = _Evidence()
        ev.pro.append((f"Kampaň „{c.name}“ proběhla {c.start_date} – {c.end_date}.", 0.10))
        region = c.region_id if isinstance(c.region_id, str) and c.region_id else None
        vis = cps.get(("visitors", region or "total"))
        in_window = (vis is not None
                     and -CAMPAIGN_SLACK_DAYS <= _days_apart(vis.date, c.start_date)
                     and _days_apart(vis.date, c.end_date) <= CAMPAIGN_SLACK_DAYS)
        if in_window and vis.direction == "up":
            ev.pro.append((f"Návštěvnost {'v ' + region if region else 'sítě'} v době kampaně vzrostla "
                           f"({_pct(vis)} od {vis.date}).", 0.40))
        else:
            ev.con.append(("V době kampaně nevidíme trvalý nárůst návštěvnosti.", 0.20))
        if symptom and symptom.direction == "down":
            late = _days_apart(symptom.date, c.end_date) > 0
            ev.con.append(("Kampaň návštěvnost zvyšuje, pokles tržeb nevysvětluje"
                           + (f"; pokles začal až {symptom.date}, po skončení kampaně." if late else "."), 0.50))
        elif symptom and symptom.direction == "up" and -CAMPAIGN_SLACK_DAYS <= _days_apart(symptom.date, c.start_date) <= \
                _days_apart(c.end_date, c.start_date) + CAMPAIGN_SLACK_DAYS:
            ev.pro.append(("Nárůst tržeb se kryje s kampaní.", 0.30))
        out.append(ev.as_hypothesis("marketing_campaign", c.campaign_id))
    return out


# ----------------------------------------------------------------------------- hlavní funkce

def investigate(conn: sqlite3.Connection) -> Findings:
    total = decompose(conn, "total", "W")
    if total.empty:
        return Findings(symptom=None)
    weeks = complete_weeks(conn)

    # 1) symptom
    symptom = detect(total.set_index("period")["revenue"], "revenue", "total")

    # 2) lokalizace: stejné metriky na každé složce (+ rozklad celku: co se pohnulo – návštěvnost/konverze/košík)
    cps: dict[tuple[str, str], Changepoint] = {}
    for metric in ("visitors", "conversion", "avg_basket"):
        cp = detect(total.set_index("period")[metric], metric, "total")
        if cp:
            cps[(metric, "total")] = cp
    if symptom:
        cps[("revenue", "total")] = symptom
    localized: list[Changepoint] = list(cps.values())
    for by, metrics in (("region", ("revenue", "visitors", "conversion", "avg_basket")),
                        ("store", ("revenue", "visitors", "conversion", "avg_basket")),
                        ("category", ("revenue", "conversion", "avg_basket")),
                        ("region_category", ("revenue", "conversion"))):
        df = decompose(conn, by, "W")
        for group, part in df.groupby("group"):
            part = part.set_index("period")
            for metric in metrics:
                cp = detect(part[metric], metric, str(group))
                if cp:
                    cps[(metric, str(group))] = cp
                    localized.append(cp)
    localized = sorted((c for c in localized if c.group != "total" or c.metric != "revenue"),
                       key=lambda c: -c.score)

    # 3) mechanismy
    mech = _mechanism_series(conn, weeks)
    mechanisms: list[Changepoint] = []
    series: dict[str, list[dict]] = {}
    for metric, groups in mech.items():
        for group, s in groups.items():
            cp = detect(s, metric, group)
            if cp:
                cps[(metric, group)] = cp
                mechanisms.append(cp)
                series[f"{metric}|{group}"] = _to_points(s)
            elif metric in ("competitor_price_index", "complaints"):
                series[f"{metric}|{group}"] = _to_points(s)   # malé řady (regiony, důvody) dáme vždy
    mechanisms.sort(key=lambda c: -c.score)
    for metric, groups in _complaint_series(conn, weeks).items():   # jen pro důkazy v hypotézách
        for group, s in groups.items():
            if cp := detect(s, metric, group):
                cps[(metric, group)] = cp

    # 4) hypotézy
    pc = pd.read_sql_query("SELECT DISTINCT supplier_id, category_id FROM products", conn)
    supplier_cats = pc.groupby("supplier_id")["category_id"].apply(list).to_dict()
    region_hits: dict[str, list[str]] = {}
    for (metric, group), cp in cps.items():
        if "|" in group and metric in ("conversion", "revenue") and cp.direction == "down":
            reg, cat = group.split("|", 1)
            region_hits.setdefault(reg, [])
            if cat not in region_hits[reg]:
                region_hits[reg].append(cat)

    hyps = (_supplier_hypotheses(cps, mech, supplier_cats, symptom)
            + _price_war_hypotheses(cps, mech, region_hits)
            + _campaign_hypotheses(conn, cps, symptom))
    if symptom is None:
        ev = _Evidence()
        ev.pro.append(("V celkových tržbách není trvalý zlom (baseline prvních týdnů, CUSUM).", 0.90))
        if localized:
            ev.con.append((f"Lokální změny: {', '.join(f'{c.metric}|{c.group}' for c in localized[:3])}.", 0.30))
        hyps.append(ev.as_hypothesis("none", None))
    hyps.sort(key=lambda h: -h["score"])

    return Findings(symptom=symptom, localized=localized[:MAX_LOCALIZED], mechanisms=mechanisms,
                    hypotheses=hyps, series=series)
