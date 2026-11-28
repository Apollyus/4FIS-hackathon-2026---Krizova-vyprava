"""Hodnocení odpovědi agenta (nebo studenta) vůči ground truth.  Vlastník: Vojta.  SHOULD.

Formát odpovědi agenta (KONTRAKT, viz docs/CONTRACT.md §8):
{
  "primary_cause": {"type": "supplier_delay" | "competitor_price_war" | "none" | "other", "entity": "SUP03"},
  "start_date": "2026-03-02",
  "affected": {"categories": ["CAT02"], "regions": [], "stores": []},
  "impact_estimate_pct": 12.5,
  "evidence": [{"claim": "…", "sql": "SELECT …"}],
  "alternatives_rejected": [{"hypothesis": "marketing_campaign", "reason": "…"}],
  "confidence": 0.8
}
Váhy: typ příčiny 30, entita 20, načasování (±7 dní = plně, ±14 = půl) 15, rozsah (Jaccard) 20,
důkazy 15 (SQL se spustí read-only nad dataset.sqlite a musí vrátit řádky).
Scénář "no_event": správně = type "none".

Upřesnění:
* Víc příčin (combo): hodnotí se proti té příčině, kterou odpověď nejlíp trefila (typ, pak entita);
  druhá příčina se jen zmíní v poznámkách.
* Rozsah = Jaccard přes položky `category:X` a `region:R` (stores se neboduje – agent je nezná z kontextu).
  Pravda = dotčené kategorie události + její region (u příčin bez regionu = celá síť, prázdná množina).
* "none": správně je žádný start_date a prázdný rozsah; timing a scope dostane plný počet, jen když
  agent nic nevymyslel. Důkazy se hodnotí vždy.
* Důkazy: nejvýše první 3; platný = SQL projde sqlguard a vrátí ≥ 1 řádek.
* `impact_estimate_pct` se neboduje, jen se v poznámkách porovná s kontrafaktuálem.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from story2data.analytics.sqlguard import SqlRejected, open_readonly, run_select
from story2data.config import TRUTH_SUBDIR

WEIGHTS = {"cause_type": 30, "entity": 20, "timing": 15, "scope": 20, "evidence": 15}
MAX_EVIDENCE = 3


def _truth(run_dir: Path) -> dict:
    return json.loads((Path(run_dir) / TRUTH_SUBDIR / "ground_truth.json").read_text(encoding="utf-8"))


def _norm(v) -> str | None:
    return str(v).strip().upper() if v not in (None, "", "null") else None


def _scope_items(categories, regions) -> set[str]:
    return {f"category:{c}" for c in categories or []} | {f"region:{r}" for r in regions or []}


def _truth_scope(ev: dict) -> set[str]:
    region = ev.get("params", {}).get("region_id")
    return _scope_items(ev.get("affected_categories"), [region] if region else [])


def _pick_cause(causes: list[dict], answer_type: str | None, answer_entity: str | None) -> dict:
    def rank(ev):
        return (ev["type"] == answer_type, _norm(ev.get("entity")) == answer_entity)
    return max(causes, key=rank)


def _days_off(a: str | None, b: str) -> int | None:
    try:
        return abs((date.fromisoformat(str(a)[:10]) - date.fromisoformat(b)).days)
    except (TypeError, ValueError):
        return None


def _evidence_points(answer: dict, run_dir: Path, notes: list[str]) -> float:
    items = [e for e in (answer.get("evidence") or []) if isinstance(e, dict)][:MAX_EVIDENCE]
    if not items:
        notes.append("Žádné důkazy (evidence) – 0 bodů za důkazy.")
        return 0.0
    ds = Path(run_dir) / "dataset.sqlite"
    ok = 0
    try:
        conn = open_readonly(ds)
    except FileNotFoundError:
        notes.append("dataset.sqlite nenalezen – důkazy nelze ověřit.")
        return 0.0
    try:
        for i, e in enumerate(items, 1):
            try:
                res = run_select(conn, str(e.get("sql", "")), limit=1)
                if res["rows"]:
                    ok += 1
                else:
                    notes.append(f"Důkaz {i}: SQL nevrátilo žádný řádek.")
            except SqlRejected as ex:
                notes.append(f"Důkaz {i}: SQL nelze spustit ({ex}).")
    finally:
        conn.close()
    return WEIGHTS["evidence"] * ok / len(items)


def score(answer: dict, run_dir: Path) -> dict:
    """-> {"total": 0..100, "breakdown": {...}, "notes": [...]}"""
    run_dir = Path(run_dir)
    truth = _truth(run_dir)
    notes: list[str] = []
    causes = [e for e in truth["events"] if e.get("role") == "cause"]
    pc = answer.get("primary_cause") or {}
    a_type, a_entity = pc.get("type"), _norm(pc.get("entity"))
    aff = answer.get("affected") or {}
    a_scope = _scope_items(aff.get("categories"), aff.get("regions"))
    b: dict[str, float] = {}

    if causes:
        ev = _pick_cause(causes, a_type, a_entity)
        b["cause_type"] = WEIGHTS["cause_type"] if a_type == ev["type"] else 0.0
        b["entity"] = WEIGHTS["entity"] if a_entity == _norm(ev.get("entity")) else 0.0
        off = _days_off(answer.get("start_date"), ev["start_date"])
        if off is None:
            b["timing"] = 0.0
            notes.append("Chybí nebo je neplatné start_date.")
        else:
            b["timing"] = WEIGHTS["timing"] if off <= 7 else WEIGHTS["timing"] / 2 if off <= 14 else 0.0
            notes.append(f"Start {ev['start_date']}, odpověď o {off} dní vedle.")
        t_scope = _truth_scope(ev)
        union = t_scope | a_scope
        b["scope"] = WEIGHTS["scope"] * (len(t_scope & a_scope) / len(union) if union else 1.0)
        if len(causes) > 1:
            others = [f"{c['type']} {c.get('entity')}" for c in causes if c is not ev]
            notes.append(f"Scénář má víc příčin; hodnoceno vůči {ev['type']} {ev.get('entity')}, nezachyceno: {', '.join(others)}.")
        gap = truth.get("counterfactual", {}).get("gap_pct")
        est = answer.get("impact_estimate_pct")
        if gap is not None and est is not None:
            # agent má kladné číslo jako POKLES (agent.py), pravda má pokles záporný (gap = skutečnost - svět bez příčin)
            def change(drop_pct: float) -> str:
                return f"pokles o {abs(drop_pct):.1f} %" if drop_pct >= 0 else f"nárůst o {abs(drop_pct):.1f} %"
            notes.append(f"Odhad dopadu agenta: {change(float(est))}; skutečnost proti světu bez příčin: "
                         f"{change(-float(gap))} (neboduje se).")
    else:  # no_event: správně je "none"
        b["cause_type"] = WEIGHTS["cause_type"] if a_type == "none" else 0.0
        b["entity"] = WEIGHTS["entity"] if a_entity is None else 0.0
        clean_timing = not answer.get("start_date")
        b["timing"] = WEIGHTS["timing"] if clean_timing else 0.0
        b["scope"] = WEIGHTS["scope"] if not a_scope else 0.0
        notes.append("Ve světě se nic nestalo; správná odpověď je type 'none' bez entity, startu a rozsahu.")

    b["evidence"] = _evidence_points(answer, run_dir, notes)
    breakdown = {k: round(v, 2) for k, v in b.items()}
    return {"total": round(sum(b.values()), 2), "breakdown": breakdown, "notes": notes}
