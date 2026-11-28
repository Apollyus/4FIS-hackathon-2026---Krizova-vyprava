"""Nezávislé kontroly konzistence.  Vlastník: Michal (review: Vojta).  MUST.

Kontroly běží JEN nad exportovanými tabulkami (SQL nad dataset.sqlite), ne nad interními daty enginu.
Tím jsou nezávislé na implementaci simulace. Seznam kontrol: docs/CONTRACT.md §6.

Každá kontrola je SQL dotaz, který vrací PORUŠUJÍCÍ řádky. Počet řádků = počet porušení,
první řádek jde do detailu jako příklad (ať se dá chyba rychle dohledat).
Peníze se porovnávají s tolerancí půl haléře (zaokrouhlení float).
"""
from __future__ import annotations

import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from story2data import schema
from story2data.types import CheckResult

_EPS = 0.005
REASONS = ("out_of_stock", "price", "quality", "service")

# období = rozsah store_visits_daily (engine píše návštěvnost za každý den období)
_PERIOD = "(SELECT MIN(date) AS start, MAX(date) AS last FROM store_visits_daily)"

# DATE sloupce událostí, které musí ležet v období (promised_date je plán a smí přesahovat)
_EVENT_DATES = [
    ("store_visits_daily", "date"), ("inventory_daily", "date"), ("purchase_orders", "order_date"),
    ("deliveries", "delivered_date"), ("transactions", "date"), ("complaints", "date"),
    ("competitor_price_checks", "check_date"), ("marketing_campaigns", "start_date"),
    ("marketing_campaigns", "end_date"), ("price_changes", "start_date"), ("price_changes", "end_date"), ("supplier_invoices", "invoice_date"), ("nps_surveys", "date"),
]


def _violations(conn: sqlite3.Connection, sql: str) -> tuple[int, tuple | None]:
    """(počet porušujících řádků, příklad). SQLite u agregace vrátí „holé“ sloupce z jednoho řádku."""
    row = conn.execute(f"SELECT COUNT(*), * FROM ({sql})").fetchone()
    return int(row[0]), (tuple(row[1:]) if row[0] else None)


def _result(name: str, n: int, example=None, ok_note: str = "") -> CheckResult:
    if n == 0:
        return CheckResult(name, True, "0 porušení" + (f" ({ok_note})" if ok_note else ""))
    return CheckResult(name, False, f"{n} porušení, např. {example}")


def _check_sum(conn, name: str, parts: list[tuple[str, str]]) -> CheckResult:
    """Součet porušení přes více dotazů (jeden na tabulku); v detailu tabulky s chybou."""
    total, bad = 0, []
    for label, sql in parts:
        n, ex = _violations(conn, sql)
        if n:
            total += n
            bad.append(f"{label}: {n}× (např. {ex})")
    return CheckResult(name, total == 0, "0 porušení" if not total else f"{total} porušení – " + "; ".join(bad))


# ---------------------------------------------------------------- jednotlivé kontroly
def check_primary_keys(conn) -> CheckResult:
    parts = []
    for t, d in schema.TABLES.items():
        pk = ", ".join(d["pk"])
        parts.append((f"{t} duplicity", f"SELECT {pk}, COUNT(*) AS n FROM {t} GROUP BY {pk} HAVING n > 1"))
        parts.append((f"{t} prázdný klíč", f"SELECT {pk} FROM {t} WHERE " + " OR ".join(f"{c} IS NULL" for c in d["pk"])))
    return _check_sum(conn, "1. Primární klíče jsou unikátní a vyplněné", parts)


def check_foreign_keys(conn) -> CheckResult:
    parts = []
    for t, d in schema.TABLES.items():
        for col, ref in d["fks"].items():
            rt, rc = ref.split(".")
            # DISTINCT: 3 mil. řádků položek odkazuje na pár set produktů → porovnat jen různé hodnoty
            parts.append((f"{t}.{col}", f"SELECT a.{col} FROM (SELECT DISTINCT {col} FROM {t}) a "
                                        f"LEFT JOIN {rt} b ON a.{col} = b.{rc} "
                                        f"WHERE a.{col} IS NOT NULL AND b.{rc} IS NULL"))
    return _check_sum(conn, "2. Cizí klíče odkazují na existující záznamy (počet chybějících hodnot)", parts)


def check_delivery_chronology(conn) -> CheckResult:
    n, ex = _violations(conn, """
        SELECT d.delivery_id, po.order_date, d.delivered_date FROM deliveries d
        JOIN purchase_orders po ON po.po_id = d.po_id WHERE d.delivered_date < po.order_date""")
    return _result("3. Dodávka nepřijde dřív, než byla objednána", n, ex)


def check_stock_balance(conn) -> CheckResult:
    n, ex = _violations(conn, """
        SELECT date, store_id, product_id, stock_open, received, sold, stock_close FROM inventory_daily
        WHERE stock_close != stock_open + received - sold
           OR stock_close < 0 OR stock_open < 0 OR received < 0 OR sold < 0""")
    return _result("4. Bilance zásob: konec = začátek + příjem − prodej, nic záporného", n, ex)


def check_stock_continuity(conn) -> CheckResult:
    n, ex = _violations(conn, """
        SELECT a.date, a.store_id, a.product_id, a.stock_open, b.stock_close AS close_prev_day
        FROM inventory_daily a JOIN inventory_daily b
          ON b.date = date(a.date, '-1 day') AND b.store_id = a.store_id AND b.product_id = a.product_id
        WHERE a.stock_open != b.stock_close""")
    return _result("5. Návaznost zásob: ranní stav = včerejší večerní", n, ex)


def check_received_equals_deliveries(conn) -> CheckResult:
    dl = """SELECT d.delivered_date AS date, po.store_id, po.product_id, SUM(d.qty_delivered) AS qty
            FROM deliveries d JOIN purchase_orders po ON po.po_id = d.po_id
            GROUP BY d.delivered_date, po.store_id, po.product_id"""
    n, ex = _violations(conn, f"""
        SELECT i.date, i.store_id, i.product_id, i.received, COALESCE(x.qty, 0) AS delivered
        FROM inventory_daily i LEFT JOIN ({dl}) x
          ON x.date = i.date AND x.store_id = i.store_id AND x.product_id = i.product_id
        WHERE i.received != COALESCE(x.qty, 0)
        UNION ALL
        SELECT x.date, x.store_id, x.product_id, NULL, x.qty
        FROM ({dl}) x LEFT JOIN inventory_daily i
          ON x.date = i.date AND x.store_id = i.store_id AND x.product_id = i.product_id
        WHERE i.date IS NULL""")
    return _result("6. Příjem na sklad = součet dodávek toho dne", n, ex)


def check_sold_equals_receipts(conn) -> CheckResult:
    # Agregát z účtenek se počítá jen jednou (je to nejdražší dotaz). Každá skupina z účtenek musí
    # mít v inventory_daily stejné sold; prodej BEZ účtenek odhalí rozdíl celkových součtů.
    n, ex = _violations(conn, """
        SELECT x.date, x.store_id, x.product_id, i.sold, x.qty AS on_receipts
        FROM (SELECT t.date, t.store_id, ti.product_id, SUM(ti.qty) AS qty
              FROM transaction_items ti JOIN transactions t ON t.transaction_id = ti.transaction_id
              GROUP BY t.date, t.store_id, ti.product_id) x
        LEFT JOIN inventory_daily i
          ON i.date = x.date AND i.store_id = x.store_id AND i.product_id = x.product_id
        WHERE i.sold IS NULL OR i.sold != x.qty
        UNION ALL
        SELECT 'celkem', NULL, NULL, s.sold, q.qty
        FROM (SELECT COALESCE(SUM(sold), 0) AS sold FROM inventory_daily) s,
             (SELECT COALESCE(SUM(qty), 0) AS qty FROM transaction_items) q
        WHERE s.sold != q.qty""")
    return _result("7. Prodané kusy ve skladu = kusy na účtenkách", n, ex)


def check_receipts(conn) -> CheckResult:
    return _check_sum(conn, "8. Účtenky sedí: řádek = množství × cena, součet a počet řádků", [
        ("řádek", f"SELECT transaction_id, line_no, qty, unit_price, line_amount FROM transaction_items "
                  f"WHERE ABS(line_amount - qty * unit_price) > {_EPS} OR qty <= 0"),
        ("hlavička", f"""SELECT t.transaction_id, t.total_amount, x.total, t.n_items, x.n FROM transactions t
                         LEFT JOIN (SELECT transaction_id, SUM(line_amount) AS total, COUNT(*) AS n
                                    FROM transaction_items GROUP BY transaction_id) x
                           ON x.transaction_id = t.transaction_id
                         WHERE x.n IS NULL OR ABS(t.total_amount - x.total) > {_EPS} OR t.n_items != x.n"""),
    ])


def check_prices(conn) -> CheckResult:
    # povolená cena = ceník, nebo ceník upravený některou naší změnou ceny (tabulka price_changes)
    has_pc = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='price_changes'").fetchone()
    # u změněné ceny tolerance 1 haléř: engine (numpy) a SQLite zaokrouhlují hraniční x,xx5 různě
    allowed = f"SELECT product_id, unit_price AS price, {_EPS} AS tol FROM products"
    if has_pc:
        allowed += f""" UNION ALL SELECT p.product_id, p.unit_price * (1 + c.change_pct / 100.0), {0.01 + _EPS}
                        FROM products p JOIN price_changes c
                          ON c.category_id IS NULL OR c.category_id = p.category_id"""
    return _check_sum(conn, "9. Ceny na účtenkách odpovídají ceníku (nebo naší změně ceny) a jsou kladné", [
        ("ceník", "SELECT product_id, unit_price FROM products WHERE unit_price <= 0 OR unit_cost <= 0"),
        # různé kombinace (produkt, cena) z účtenek – pár set místo milionů řádků
        ("účtenky", f"""SELECT x.product_id, x.unit_price
                        FROM (SELECT DISTINCT product_id, unit_price FROM transaction_items) x
                        WHERE x.unit_price <= 0 OR NOT EXISTS (
                          SELECT 1 FROM ({allowed}) a
                          WHERE a.product_id = x.product_id AND ABS(a.price - x.unit_price) <= a.tol)"""),
    ])


def check_visitors_vs_receipts(conn) -> CheckResult:
    n, ex = _violations(conn, """
        SELECT t.date, t.store_id, t.n_tx, v.visitors FROM
          (SELECT date, store_id, COUNT(*) AS n_tx FROM transactions GROUP BY date, store_id) t
        LEFT JOIN store_visits_daily v ON v.date = t.date AND v.store_id = t.store_id
        WHERE v.visitors IS NULL OR v.visitors < t.n_tx""")
    return _result("10. Návštěvníků je aspoň tolik jako nákupů", n, ex)


def check_period(conn) -> CheckResult:
    parts = [("návštěvnost bez mezer", f"""
        SELECT * FROM (SELECT p.start, p.last, (SELECT COUNT(DISTINCT date) FROM store_visits_daily) AS days
                       FROM {_PERIOD} p)
        WHERE start IS NULL OR days != julianday(last) - julianday(start) + 1""")]
    for t, col in _EVENT_DATES:
        parts.append((f"{t}.{col}", f"SELECT x.{col} FROM {t} x, {_PERIOD} p "
                                    f"WHERE x.{col} IS NULL OR x.{col} < p.start OR x.{col} > p.last"))
    return _check_sum(conn, "11. Všechna data událostí leží v simulovaném období", parts)


def check_complaints(conn) -> CheckResult:
    reasons = ", ".join(f"'{r}'" for r in REASONS)
    n, ex = _violations(conn, f"""
        SELECT c.complaint_id, c.date, c.reason FROM complaints c, {_PERIOD} p
        WHERE c.date < p.start OR c.date > p.last OR c.reason IS NULL OR c.reason NOT IN ({reasons})""")
    return _result("12. Stížnosti mají platné datum a důvod", n, ex)


def check_invoices(conn) -> CheckResult:
    name = "13. Faktury: částka = dodané množství × nákupní cena, dobropis jen při zpoždění"
    if conn.execute("SELECT COUNT(*) FROM supplier_invoices").fetchone()[0] == 0:
        return CheckResult(name, True, "0 porušení (faktury nejsou ve vzorku dat – SHOULD)")
    n, ex = _violations(conn, f"""
        SELECT i.invoice_id, i.amount, d.qty_delivered * p.unit_cost AS expected,
               i.late_delivery_credit, d.delivered_date, po.promised_date
        FROM supplier_invoices i
        LEFT JOIN deliveries d ON d.delivery_id = i.delivery_id
        LEFT JOIN purchase_orders po ON po.po_id = d.po_id
        LEFT JOIN products p ON p.product_id = po.product_id
        WHERE d.delivery_id IS NULL
           OR ABS(i.amount - d.qty_delivered * p.unit_cost) > {_EPS}
           OR i.supplier_id != po.supplier_id
           OR i.late_delivery_credit < 0
           OR (i.late_delivery_credit > 0 AND d.delivered_date <= po.promised_date)""")
    return _result(name, n, ex)


CHECKS = [
    check_primary_keys, check_foreign_keys, check_delivery_chronology, check_stock_balance,
    check_stock_continuity, check_received_equals_deliveries, check_sold_equals_receipts, check_receipts,
    check_prices, check_visitors_vs_receipts, check_period, check_complaints, check_invoices,
]


def _run_one(check, conn) -> CheckResult:
    try:
        return check(conn)
    except sqlite3.Error as e:
        return CheckResult(check.__name__, False, f"kontrolu nešlo spustit: {e}")


def _db_file(conn: sqlite3.Connection) -> str:
    """Cesta k souboru hlavní databáze ('' pro :memory:)."""
    return next((row[2] for row in conn.execute("PRAGMA database_list") if row[1] == "main"), "")


_SLOW = {check_sold_equals_receipts, check_receipts, check_prices, check_primary_keys, check_foreign_keys}


def run_checks(conn: sqlite3.Connection, parallel: bool = True) -> list[CheckResult]:
    """Všech 13 kontrol z CONTRACT §6. Kontrola, která sama spadne (např. chybí tabulka),
    se vrátí jako neúspěšná s chybou v detailu – nikdy neshodí celý běh.

    parallel=True: každá kontrola běží ve vlastním vlákně s vlastním read-only připojením.
    SQLite při dotazu uvolňuje GIL, takže kontroly opravdu běží souběžně; celkový čas
    ≈ nejpomalejší kontrola. Výsledky jsou vždy ve stejném pořadí (1..13).
    """
    path = _db_file(conn) if parallel else ""
    if not path:
        return [_run_one(check, conn) for check in CHECKS]

    uri = f"{Path(path).resolve().as_uri()}?mode=ro"

    def worker(check):
        c = sqlite3.connect(uri, uri=True)
        try:
            c.execute("PRAGMA query_only = ON")
            return _run_one(check, c)
        finally:
            c.close()

    # nejpomalejší kontroly (projíždí miliony řádků účtenek) startují první, výsledky v pořadí 1..13
    order = sorted(CHECKS, key=lambda c: c not in _SLOW)
    with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as pool:
        futures = {check: pool.submit(worker, check) for check in order}
        return [futures[check].result() for check in CHECKS]
