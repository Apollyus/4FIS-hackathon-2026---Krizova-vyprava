"""Graf z textu: „ukaž tržby po regionech po týdnech“ -> SQL + jak to nakreslit.  Vlastník: Michal.

LLM dostane schéma dataset.sqlite (jen exportované tabulky – skrytá pravda v SQLite není) a vrátí
ChartSpec ve stejném tvaru jako přednastavené pohledy (data/views.py). SQL se ověří (jen SELECT,
read-only, timeout, limit) a spustí. Když selže nebo nesedí sloupce, LLM dostane chybu a 1× opraví.
Bez LLM -> LLMUnavailable (API vrátí 503, UI nabídne přednastavené pohledy).
"""
from __future__ import annotations

import sqlite3
from functools import lru_cache

from story2data import schema
from story2data.data.views import UnsafeSQL, run_sql
from story2data.llm.client import complete_json


class ChartError(ValueError):
    """LLM ani po opravě nevrátilo spustitelný graf."""


_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "description": {"type": "string"},
        "chart_type": {"type": "string", "enum": ["line", "bar", "area"]},
        "sql": {"type": "string"},
        "x": {"type": "string"},
        "y": {"type": "array", "items": {"type": "string"}},
        "series": {"type": ["string", "null"]},
        "y_label": {"type": "string"},
    },
    "required": ["title", "description", "chart_type", "sql", "x", "y", "series", "y_label"],
    "additionalProperties": False,
}


@lru_cache(maxsize=1)
def _schema_text() -> str:
    lines = []
    for name, t in schema.TABLES.items():
        cols = ", ".join(f"{c} {typ}" for c, typ in t["columns"].items())
        fks = "; ".join(f"{c} -> {ref}" for c, ref in t["fks"].items())
        lines.append(f"- {name}({cols})" + (f"  [FK: {fks}]" if fks else ""))
    return "\n".join(lines)


_SYSTEM = """Jsi datový analytik maloobchodní sítě. Z požadavku uživatele (česky) navrhni JEDEN graf:
SQL dotaz pro SQLite nad tabulkami níže a jak ho nakreslit. Odpovídáš JSONem podle schématu.

Tabulky (DATE sloupce jsou text 'YYYY-MM-DD'):
{schema}

Pravidla pro SQL:
1. Jen jeden dotaz SELECT (nebo WITH … SELECT). Žádné jiné příkazy.
2. Tržby počítej RYCHLE z inventory_daily: SUM(i.sold * p.unit_price) (JOIN products p).
   transaction_items má miliony řádků – použij ho jen, když je opravdu potřeba účtenka (košík, zákazník).
   Konverze = počet transactions / SUM(store_visits_daily.visitors) za stejné období a skupinu.
   NPS = 100 * (podíl skóre >= 9 − podíl skóre <= 6) z nps_surveys.
3. Týden (pondělí): date(X, '-' || ((CAST(strftime('%w', X) AS INTEGER) + 6) % 7) || ' days').
   U součtů po týdnech děl počtem dní v týdnu (COUNT(DISTINCT datum)), první/poslední týden je neúplný.
   Měsíc: strftime('%Y-%m', X).
4. Sloupce pojmenuj krátce česky bez diakritiky (tyden, region, trzby…). Výsledek max ~2000 řádků;
   u „top N“ použij ORDER BY … LIMIT N. Lidsky čitelné názvy (regions.name, stores.name, categories.name).
5. Pro dodavatele používej supplier_id (SUP01…), pro regiony a kategorie jejich name.

Pravidla pro graf:
- chart_type: "line" pro vývoj v čase, "bar" pro porovnání skupin, "area" pro součty v čase.
- x = sloupec na ose X; y = 1–3 číselné sloupce; series = sloupec, podle kterého rozdělit čáry
  (dlouhý formát, např. region), jinak null. Při series používej jen jedno y.
- y_label = jednotka (Kč, %, dny, ks…). title a description česky, krátce."""


def _check(out: dict, rows: list[dict]) -> None:
    if not rows:
        return
    cols = set(rows[0])
    missing = [c for c in [out["x"], *out["y"], *([out["series"]] if out.get("series") else [])] if c not in cols]
    if missing:
        raise ChartError(f"sloupce {missing} nejsou ve výsledku dotazu (výsledek má {sorted(cols)})")
    if not out["y"]:
        raise ChartError("graf nemá žádnou metriku y")


_WORLD_SYSTEM = """Jsi datový analytik firmy z oboru: {domain}. Z požadavku uživatele (česky) navrhni JEDEN graf:
SQL dotaz pro SQLite nad tabulkami níže a jak ho nakreslit. Odpovídáš JSONem podle schématu.

Tabulky (sloupec date je text 'YYYY-MM-DD', time 'HH:MM'):
{schema}

Pravidla pro SQL:
1. Jen jeden dotaz SELECT (nebo WITH … SELECT). Žádné jiné příkazy.
2. Týden (pondělí): date(X, '-' || ((CAST(strftime('%w', X) AS INTEGER) + 6) % 7) || ' days'). Měsíc: strftime('%Y-%m', X).
3. Sloupce pojmenuj krátce česky bez diakritiky. Výsledek max ~2000 řádků; u „top N“ ORDER BY … LIMIT N.
   Místo ID ukazuj čitelné názvy z kmenových tabulek (JOIN), když existují.

Pravidla pro graf:
- chart_type: "line" pro vývoj v čase, "bar" pro porovnání skupin, "area" pro součty v čase.
- x = sloupec na ose X; y = 1–3 číselné sloupce; series = sloupec, podle kterého rozdělit čáry, jinak null.
  Při series používej jen jedno y.
- y_label = jednotka (Kč, ks, min…). title a description česky, krátce."""


def chart_from_text(question: str, conn: sqlite3.Connection, schema_text: str | None = None, domain: str | None = None) -> dict:
    """Vrátí {id, title, description, chart_type, sql, x, y, series, y_label, rows, error}.
    schema_text + domain = obecný svět z jiného oboru (story2data/world), jinak síť prodejen."""
    system = _WORLD_SYSTEM.format(schema=schema_text, domain=domain or "obecná firma") if schema_text else _SYSTEM.format(schema=_schema_text())
    user = f"Požadavek: {question.strip()}"
    last_error = ""
    for attempt in range(2):
        prompt = user if attempt == 0 else (
            f"{user}\n\nTvůj předchozí návrh:\nSQL: {out.get('sql')}\nx={out.get('x')} y={out.get('y')} "
            f"series={out.get('series')}\nSelhal s chybou: {last_error}\nOprav ho.")
        out = complete_json(system, prompt, _OUTPUT_SCHEMA)          # LLMUnavailable propadne volajícímu
        try:
            rows = run_sql(conn, out["sql"])
            _check(out, rows)
            return {"id": "ai", **out, "rows": rows, "error": None}
        except (UnsafeSQL, ChartError, sqlite3.Error) as e:
            last_error = str(e)
    raise ChartError(f"AI nevytvořila spustitelný graf: {last_error}")
