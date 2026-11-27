"""Grafy na míru: přednastavené pohledy podle role + bezpečné spuštění SQL.  Vlastník: Michal.

Graf = ChartSpec: SQL nad dataset.sqlite + jak ho nakreslit (typ, osa X, metriky Y, volitelně série).
Stejný formát vyrábí AI (llm/charts.py), takže frontend kreslí oboje jedním komponentem.

Bezpečnost (SQL může psát LLM): jen jeden SELECT/WITH, žádné ATTACH/PRAGMA/…, připojení read-only
(open_dataset + PRAGMA query_only), timeout přes progress handler, limit řádků.
Dataset neobsahuje skrytou pravdu (_truth/ je mimo SQLite), takže ji SQL ani nemůže vidět.
"""
from __future__ import annotations

import re
import sqlite3
import time
from typing import Literal, TypedDict

MAX_ROWS = 5000
TIMEOUT_S = 8.0

ChartType = Literal["line", "bar", "area"]


class ChartSpec(TypedDict):
    id: str
    title: str
    description: str
    chart_type: ChartType
    sql: str
    x: str                  # sloupec na ose X
    y: list[str]            # jedna nebo víc metrik
    series: str | None      # sloupec pro rozdělení do čar (dlouhý formát), jinak None
    y_label: str


class UnsafeSQL(ValueError):
    """SQL není povolený dotaz (není SELECT, obsahuje zakázané příkazy…)."""


# pondělí týdne pro ISO datum (sloupec typu 'YYYY-MM-DD')
def _week(col: str) -> str:
    return f"date({col}, '-' || ((CAST(strftime('%w', {col}) AS INTEGER) + 6) % 7) || ' days')"


W_INV, W_TX, W_DEL, W_C, W_NPS, W_V, W_SV = (_week(c) for c in ("i.date", "t.date", "d.delivered_date", "c.date", "n.date", "v.date", "sv.date"))


def _c(id_, title, description, chart_type, sql, x, y, series=None, y_label="") -> ChartSpec:
    return ChartSpec(id=id_, title=title, description=description, chart_type=chart_type, sql=" ".join(sql.split()),
                     x=x, y=y, series=series, y_label=y_label)


ROLES: dict[str, dict] = {
    "sales": {"label": "Obchod", "charts": [
        _c("sales_revenue_region", "Denní tržby podle regionu", "Průměrné tržby za den v daném týdnu.", "line",
           f"""SELECT {W_INV} AS tyden, r.name AS region, ROUND(SUM(i.sold * p.unit_price) / COUNT(DISTINCT i.date)) AS trzby
               FROM inventory_daily i JOIN products p USING(product_id) JOIN stores s USING(store_id)
               JOIN regions r ON r.region_id = s.region_id GROUP BY tyden, region ORDER BY tyden""",
           "tyden", ["trzby"], "region", "Kč za den"),
        _c("sales_revenue_category", "Denní tržby podle kategorie", "Které kategorie táhnou a které ztrácí (průměr za den v týdnu).", "line",
           f"""SELECT {W_INV} AS tyden, c.name AS kategorie, ROUND(SUM(i.sold * p.unit_price) / COUNT(DISTINCT i.date)) AS trzby
               FROM inventory_daily i JOIN products p USING(product_id) JOIN categories c USING(category_id)
               GROUP BY tyden, kategorie ORDER BY tyden""",
           "tyden", ["trzby"], "kategorie", "Kč za den"),
        _c("sales_conversion", "Konverze po týdnech", "Podíl návštěvníků, kteří nakoupili.", "line",
           f"""WITH n AS (SELECT {W_TX} AS tyden, COUNT(*) AS nakupy FROM transactions t GROUP BY tyden),
                    v AS (SELECT {W_V} AS tyden, SUM(visitors) AS navstevy FROM store_visits_daily v GROUP BY tyden)
               SELECT v.tyden, ROUND(100.0 * n.nakupy / v.navstevy, 1) AS konverze_pct
               FROM v JOIN n USING(tyden) ORDER BY v.tyden""",
           "tyden", ["konverze_pct"], None, "%"),
        _c("sales_visitors_region", "Denní návštěvnost podle regionu", "Chodí lidé méně, nebo jen méně kupují?", "line",
           f"""SELECT {W_V} AS tyden, r.name AS region, ROUND(1.0 * SUM(v.visitors) / COUNT(DISTINCT v.date)) AS navstevy
               FROM store_visits_daily v JOIN stores s USING(store_id) JOIN regions r ON r.region_id = s.region_id
               GROUP BY tyden, region ORDER BY tyden""",
           "tyden", ["navstevy"], "region", "návštěvníků za den"),
    ]},
    "logistics": {"label": "Nákup a logistika", "charts": [
        _c("log_delay_supplier", "Průměrné zpoždění dodávek podle dodavatele", "Dny po slíbeném termínu.", "line",
           f"""SELECT {W_DEL} AS tyden, po.supplier_id AS dodavatel,
                      ROUND(AVG(MAX(julianday(d.delivered_date) - julianday(po.promised_date), 0)), 2) AS zpozdeni_dny
               FROM deliveries d JOIN purchase_orders po USING(po_id) GROUP BY tyden, dodavatel ORDER BY tyden""",
           "tyden", ["zpozdeni_dny"], "dodavatel", "dny"),
        _c("log_stockout_supplier", "Podíl vyprodaných položek podle dodavatele", "Kolik regálů zůstalo večer prázdných.", "line",
           f"""SELECT {W_INV} AS tyden, p.supplier_id AS dodavatel, ROUND(100.0 * AVG(i.stock_close = 0), 1) AS vyprodano_pct
               FROM inventory_daily i JOIN products p USING(product_id) GROUP BY tyden, dodavatel ORDER BY tyden""",
           "tyden", ["vyprodano_pct"], "dodavatel", "%"),
        _c("log_credits_supplier", "Dobropisy za pozdní dodávky podle dodavatele", "Kolik nám dodavatelé vrátili za zpoždění.", "bar",
           """SELECT supplier_id AS dodavatel, ROUND(SUM(late_delivery_credit)) AS dobropisy
              FROM supplier_invoices GROUP BY dodavatel ORDER BY dobropisy DESC""",
           "dodavatel", ["dobropisy"], None, "Kč"),
    ]},
    "care": {"label": "Zákaznická péče", "charts": [
        _c("care_complaints_reason", "Stížnosti za den podle důvodu", "Na co si zákazníci stěžují (průměr za den v týdnu).", "line",
           f"""SELECT {W_C} AS tyden, c.reason AS duvod, ROUND(1.0 * COUNT(*) / (SELECT COUNT(DISTINCT sv.date) FROM store_visits_daily sv
                      WHERE {W_SV} = {W_C}), 1) AS stiznosti FROM complaints c
               GROUP BY tyden, duvod ORDER BY tyden""",
           "tyden", ["stiznosti"], "duvod", "stížností za den"),
        _c("care_nps_region", "NPS po týdnech podle regionu", "Net Promoter Score: % doporučujících − % kritiků.", "line",
           f"""SELECT {W_NPS} AS tyden, r.name AS region,
                      ROUND(100.0 * (SUM(n.score >= 9) - SUM(n.score <= 6)) / COUNT(*)) AS nps
               FROM nps_surveys n JOIN stores s USING(store_id) JOIN regions r ON r.region_id = s.region_id
               GROUP BY tyden, region ORDER BY tyden""",
           "tyden", ["nps"], "region", "NPS"),
        _c("care_complaints_store", "Stížnosti podle prodejny", "Prodejny s nejvíc stížnostmi.", "bar",
           """SELECT s.name AS prodejna, COUNT(*) AS stiznosti FROM complaints c JOIN stores s USING(store_id)
              GROUP BY prodejna ORDER BY stiznosti DESC LIMIT 12""",
           "prodejna", ["stiznosti"], None, "stížností"),
    ]},
    "management": {"label": "Vedení", "charts": [
        _c("mgmt_revenue_margin", "Denní tržby a hrubá marže", "Marže = tržby − nákupní cena prodaného zboží (průměr za den v týdnu).", "area",
           f"""SELECT {W_INV} AS tyden, ROUND(SUM(i.sold * p.unit_price) / COUNT(DISTINCT i.date)) AS trzby,
                      ROUND(SUM(i.sold * (p.unit_price - p.unit_cost)) / COUNT(DISTINCT i.date)) AS marze
               FROM inventory_daily i JOIN products p USING(product_id) GROUP BY tyden ORDER BY tyden""",
           "tyden", ["trzby", "marze"], None, "Kč za den"),
        _c("mgmt_nps", "NPS celé sítě po týdnech", "Spokojenost zákazníků v čase.", "line",
           f"""SELECT {W_NPS} AS tyden, ROUND(100.0 * (SUM(n.score >= 9) - SUM(n.score <= 6)) / COUNT(*)) AS nps
               FROM nps_surveys n GROUP BY tyden ORDER BY tyden""",
           "tyden", ["nps"], None, "NPS"),
        _c("mgmt_store_revenue", "Tržby podle prodejny", "Pořadí prodejen za celé období.", "bar",
           """SELECT s.name AS prodejna, ROUND(SUM(i.sold * p.unit_price)) AS trzby
              FROM inventory_daily i JOIN products p USING(product_id) JOIN stores s USING(store_id)
              GROUP BY prodejna ORDER BY trzby DESC""",
           "prodejna", ["trzby"], None, "Kč"),
    ]},
}


# ---------------------------------------------------------------- bezpečné spuštění
_FORBIDDEN = re.compile(r"\b(attach|detach|pragma|insert|update|delete|drop|create|alter|replace|vacuum|reindex|"
                        r"analyze|begin|commit|rollback|savepoint|release|load_extension|writefile|readfile)\b", re.I)


def validate_sql(sql: str) -> str:
    """Vrátí očištěný dotaz, nebo vyhodí UnsafeSQL."""
    s = re.sub(r"--[^\n]*|/\*.*?\*/", " ", sql, flags=re.S).strip().rstrip(";").strip()
    if not re.match(r"^(select|with)\b", s, re.I):
        raise UnsafeSQL("povolený je jen dotaz SELECT (případně WITH … SELECT)")
    if ";" in s:
        raise UnsafeSQL("povolený je jen jeden dotaz")
    if m := _FORBIDDEN.search(s):
        raise UnsafeSQL(f"příkaz {m.group(1).upper()} není povolený")
    return s


def run_sql(conn: sqlite3.Connection, sql: str, max_rows: int = MAX_ROWS, timeout_s: float = TIMEOUT_S) -> list[dict]:
    """Spustí ověřený SELECT na read-only připojení. Vrátí řádky jako dict (max `max_rows`)."""
    query = validate_sql(sql)
    deadline = time.monotonic() + timeout_s
    conn.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
    try:
        cur = conn.execute(query)
        cols = [d[0] for d in cur.description or []]
        return [dict(zip(cols, row)) for row in cur.fetchmany(max_rows)]
    except sqlite3.OperationalError as e:
        if "interrupted" in str(e):
            raise sqlite3.OperationalError(f"dotaz trval déle než {timeout_s:.0f} s") from e
        raise
    finally:
        conn.set_progress_handler(None, 0)


def role_list() -> list[dict]:
    """Pro UI: role a názvy jejich grafů (bez SQL)."""
    return [{"role": k, "label": v["label"], "charts": [{"id": c["id"], "title": c["title"]} for c in v["charts"]]}
            for k, v in ROLES.items()]


def role_charts(conn: sqlite3.Connection, role: str) -> list[dict]:
    """Všechny grafy role i s daty. Graf, jehož SQL selže, vrátí `error` místo `rows` (UI ho ukáže)."""
    if role not in ROLES:
        raise KeyError(role)
    out = []
    for spec in ROLES[role]["charts"]:
        try:
            out.append({**spec, "rows": run_sql(conn, spec["sql"]), "error": None})
        except (sqlite3.Error, UnsafeSQL) as e:
            out.append({**spec, "rows": [], "error": str(e)})
    return out
