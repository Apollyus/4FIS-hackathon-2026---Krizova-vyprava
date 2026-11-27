"""Bezpečné spouštění SQL nad datasetem (MCP agent, skórování důkazů).  Vlastník: Vojta.

Pravidla: jen jeden příkaz SELECT/WITH, spojení otevřené read-only (`mode=ro`), strop na počet řádků
a na čas. Otevírá výhradně `dataset.sqlite` – nikdy nic z `_truth/` (cestu skládá volající z run_dir).
"""
from __future__ import annotations

import re
import sqlite3
import time
from pathlib import Path

TIMEOUT_S = 5.0
MAX_ROWS = 1000
_FIRST_WORD = re.compile(r"^\s*(\w+)", re.S)


class SqlRejected(ValueError):
    """Dotaz není povolený (ne SELECT/WITH, více příkazů, …) nebo selhal."""


def open_readonly(dataset_path: Path) -> sqlite3.Connection:
    path = Path(dataset_path)
    if path.name != "dataset.sqlite" or not path.is_file():
        raise FileNotFoundError(f"očekávám existující dataset.sqlite, dostal jsem {path}")
    conn = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
    conn.execute("PRAGMA query_only = ON")
    return conn


def check_query(query: str) -> str:
    q = query.strip().rstrip(";").strip()
    if not q:
        raise SqlRejected("prázdný dotaz")
    if ";" in q:
        raise SqlRejected("povolen je jen jeden příkaz")
    word = _FIRST_WORD.match(q).group(1).upper()
    if word not in ("SELECT", "WITH"):
        raise SqlRejected("povoleny jsou jen dotazy SELECT / WITH")
    return q


def run_select(conn: sqlite3.Connection, query: str, limit: int = 200) -> dict:
    """-> {"columns": [...], "rows": [[...]], "truncated": bool}"""
    q = check_query(query)
    limit = max(1, min(int(limit), MAX_ROWS))
    deadline = time.monotonic() + TIMEOUT_S
    conn.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
    try:
        cur = conn.execute(q)
        rows = cur.fetchmany(limit + 1)
        cols = [c[0] for c in cur.description or []]
    except sqlite3.Error as e:
        raise SqlRejected(f"SQL chyba: {e}") from e
    finally:
        conn.set_progress_handler(None, 0)
    return {"columns": cols, "rows": [list(r) for r in rows[:limit]], "truncated": len(rows) > limit}
