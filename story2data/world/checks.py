"""Kontroly konzistence obecného světa – jen SQL nad dataset.sqlite + definice tabulek ze spec.

Stejný princip jako data/validate.py: každá kontrola je dotaz, který vrací PORUŠUJÍCÍ řádky.
"""
from __future__ import annotations

import re
import sqlite3

from story2data.types import CheckResult
from story2data.world.spec import WorldSpec


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _count(conn, sql: str) -> tuple[int, tuple | None]:
    row = conn.execute(f"SELECT COUNT(*), * FROM ({sql})").fetchone()
    return int(row[0]), (tuple(row[1:]) if row[0] else None)


def _sum(name: str, conn, parts: list[tuple[str, str]], empty_note: str = "") -> CheckResult:
    total, bad = 0, []
    for label, sql in parts:
        n, ex = _count(conn, sql)
        if n:
            total += n
            bad.append(f"{label}: {n}× (např. {ex})")
    if not parts:
        return CheckResult(name, True, empty_note or "nic ke kontrole")
    return CheckResult(name, total == 0, "0 porušení" if not total else f"{total} porušení – " + "; ".join(bad[:4]))


def _fk_columns(spec: WorldSpec):
    """(tabulka, sloupec, cílová entita) – ref sloupce a copy sloupce, které kopírují ref."""
    for t in spec.tables:
        for c in t.columns:
            if c.kind == "ref":
                yield t, c.name, spec.table(c.ref_table)
            elif c.kind == "copy" and c.source:
                _, src = spec.copy_source(t, c)
                if src is not None and src.kind == "ref":
                    yield t, c.name, spec.table(src.ref_table)
        if t.parent_table:
            yield t, spec.table(t.parent_table).id_column, spec.table(t.parent_table)


def run_checks(conn: sqlite3.Connection, spec: WorldSpec) -> list[CheckResult]:
    out = []
    out.append(_sum("1. Primární klíče jsou unikátní a vyplněné", conn, [
        (t.name, f"SELECT {_q(t.id_column)} FROM {_q(t.name)} GROUP BY {_q(t.id_column)} "
                 f"HAVING COUNT(*) > 1 OR {_q(t.id_column)} IS NULL") for t in spec.tables]))
    out.append(_sum("2. Odkazy (cizí klíče) míří na existující záznamy", conn, [
        (f"{t.name}.{col}", f"SELECT a.v FROM (SELECT DISTINCT {_q(col)} AS v FROM {_q(t.name)}) a "
                            f"LEFT JOIN {_q(e.name)} b ON a.v = b.{_q(e.id_column)} WHERE a.v IS NOT NULL AND b.{_q(e.id_column)} IS NULL")
        for t, col, e in _fk_columns(spec)]))
    out.append(_sum("3. Fakta leží v simulovaném období", conn, [
        (t.name, f"SELECT date FROM {_q(t.name)} WHERE date IS NULL OR date < '{spec.start.isoformat()}' "
                 f"OR date > '{spec.end.isoformat()}'") for t in spec.facts()]))
    parts = []
    for t, col, e in _fk_columns(spec):
        if t.kind != "fact" or not (e.active_from or e.active_to):
            continue
        cond = []
        if e.active_from:
            cond.append(f"b.{_q(e.active_from)} > a.date")
        if e.active_to:
            cond.append(f"b.{_q(e.active_to)} < a.date")
        parts.append((f"{t.name}.{col}", f"SELECT a.date, a.{_q(col)} FROM {_q(t.name)} a JOIN {_q(e.name)} b "
                                         f"ON a.{_q(col)} = b.{_q(e.id_column)} WHERE " + " OR ".join(cond)))
    out.append(_sum("4. Fakta odkazují jen na záznamy platné v daný den (otevřená pobočka, aktivní člen…)", conn, parts,
                    "žádná entita nemá platnost"))
    parts = []
    for t in spec.entities():
        if t.active_from and t.active_to:
            parts.append((t.name, f"SELECT {_q(t.id_column)} FROM {_q(t.name)} WHERE {_q(t.active_to)} < {_q(t.active_from)}"))
    out.append(_sum("5. Konec platnosti není před začátkem", conn, parts, "žádná entita nemá začátek i konec platnosti"))
    parts = []
    for t in spec.facts():
        if not t.hour_profile:
            continue
        parts.append((f"{t.name}.time", f"SELECT time FROM {_q(t.name)} WHERE time IS NULL OR time NOT GLOB '[0-2][0-9]:[0-5][0-9]'"))
        for c in t.columns:
            if c.kind == "end_time":
                parts.append((f"{t.name}.{c.name}", f"SELECT time, {_q(c.name)} FROM {_q(t.name)} "
                                                    f"WHERE {_q(c.name)} IS NOT NULL AND {_q(c.name)} < time"))
    out.append(_sum("6. Časy mají tvar HH:MM a odchod není před příchodem", conn, parts, "žádný fakt nemá čas"))
    parts = []
    for t in spec.facts():
        for c in t.columns:
            if c.kind == "formula" and c.formula:
                names = sorted({x.name for x in t.columns}, key=len, reverse=True)
                expr = re.sub(r"\b(" + "|".join(map(re.escape, names)) + r")\b", lambda m: _q(m.group(1)), c.formula)
                parts.append((f"{t.name}.{c.name}", f"SELECT {_q(c.name)} FROM {_q(t.name)} "
                                                    f"WHERE ABS({_q(c.name)} - ({expr})) > 0.011"))
    out.append(_sum("7. Vypočtené sloupce sedí se vzorcem", conn, parts, "žádný vzorec"))
    parts = []
    for t in spec.facts():
        if t.parent_table:
            par = spec.table(t.parent_table)
            parts.append((t.name, f"SELECT c.{_q(t.id_column)} FROM {_q(t.name)} c JOIN {_q(par.name)} p "
                                  f"ON c.{_q(par.id_column)} = p.{_q(par.id_column)} WHERE c.date != p.date"
                                  + (" OR c.time != p.time" if spec.has_time(t) else "")))
    out.append(_sum("8. Podřízené záznamy mají datum (a čas) svého rodiče", conn, parts, "žádná podřízená fakta"))
    return out
