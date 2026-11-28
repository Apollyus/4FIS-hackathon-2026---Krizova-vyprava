"""AI agent naslepo nad světem z jiného oboru.  Vlastník: Vojta.

Stejná smyčka, log a stav jako u sítě prodejen (story2data/agent.py), jen jiné zadání (obor podle modelu),
nástroje nad tabulkami světa a obecná odpověď (příčina = krátký popis + koho/co zasáhla). Agent vidí jen
dataset.sqlite – ne spec.json ani _truth/. Skóre se počítá proti efektům s rolí „cause“ (ground_truth.json).
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd

from story2data import agent as base
from story2data.mcp_server import AgentSession
from story2data.world.spec import WorldSpec

SYSTEM_PROMPT = """Jsi datový analytik. Dostal jsi dataset firmy z oboru: {domain}. Nevíš, jestli se v něm něco stalo.
Zjisti, zda se výsledky firmy (počty záznamů, peníze, aktivita zákazníků) v průběhu období změnily, a pokud ano,
proč, od kdy a koho nebo co to zasáhlo.

Pracuješ jen s daty přes nástroje (read-only SQLite). Nejdřív se zorientuj (dataset_info, list_tables), pak postupuj
od celku k detailu (po týdnech, po pobočkách, skupinách zákazníků, kategoriích). Obor má běžnou sezónnost (např.
lednový boom, letní útlum) – to není událost, hledej změnu proti normálu. Jeden dotaz smí běžet nejvýš 5 sekund
a vrací nejvýš 200 řádků, proto agreguj.

Časová shoda sama nic nedokazuje: u každé hypotézy ověř mechanismus v datech a zvaž jiná vysvětlení. Příčina může
být jedna, víc, nebo se nic mimořádného nestalo – i to je správná odpověď.

Až budeš mít závěr, zavolej submit_answer právě jednou. Pravidla odpovědi:
- primary_cause.type: change (něco se změnilo), none (nic mimořádného) nebo other.
- primary_cause.description: jednou větou česky, co se stalo (např. „pobočka Jih zavřela“).
- primary_cause.entity: ID nebo hodnota toho, koho příčina zasáhla (např. BR0003, student, měsíční); při celé firmě null.
- start_date: den (RRRR-MM-DD), od kdy je příčina v datech vidět.
- affected.groups: ID nebo hodnoty zasažených skupin (pobočky, segmenty, kategorie).
- impact_estimate_pct: o kolik procent je kvůli příčině nižší hlavní metrika firmy za celé období (kladné = pokles), jinak null.
- U type=none je entity i start_date null a affected.groups prázdné.
- evidence: nejvýš 3 tvrzení, každé s dotazem SELECT, který opravdu vrátí řádky a doběhne do 5 sekund.
- alternatives_rejected: co jsi prověřil a vyloučil a proč.
- Texty piš česky."""

_S = {"type": "array", "items": {"type": "string"}}
ANSWER_SCHEMA = base._object({
    "primary_cause": base._object({"type": {"type": "string", "enum": ["change", "none", "other"]},
                                   "description": {"type": "string"}, "entity": base._nullable("string")}),
    "start_date": base._nullable("string"),
    "affected": base._object({"groups": _S}),
    "impact_estimate_pct": base._nullable("number"),
    "evidence": {"type": "array", "items": base._object({"claim": {"type": "string"}, "sql": {"type": "string"}})},
    "alternatives_rejected": {"type": "array", "items": base._object({"hypothesis": {"type": "string"}, "reason": {"type": "string"}})},
    "confidence": {"type": "number"},
})
TOOLS = [*[t for t in base.TOOLS if t["name"] != "submit_answer"],
         {"name": "submit_answer", "description": "Odevzdá finální odpověď. Volej právě jednou, na konci.",
          "strict": True, "input_schema": base._object({"answer": ANSWER_SCHEMA})}]


def _spec(run_dir: Path) -> WorldSpec:
    return WorldSpec.model_validate_json((run_dir / "spec.json").read_text(encoding="utf-8"))


class WorldAgentSession(AgentSession):
    """Nástroje nad tabulkami světa (schéma z jeho modelu místo schématu sítě prodejen)."""

    def __init__(self, run_dir):
        super().__init__(run_dir)
        self.spec = _spec(self.run_dir)

    def _existing_tables(self) -> list[str]:
        return [t.name for t in self.spec.tables]

    def dataset_info(self) -> dict:
        def run():
            with closing(self._connect()) as conn:
                tables = {t: conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in self._existing_tables()}
            return {"domain": self.spec.domain, "period": {"start": self.spec.start.isoformat(), "end": self.spec.end.isoformat()},
                    "tables": tables}
        return self._logged("dataset_info", {}, run)

    def _describe(self, name: str) -> dict:
        t = self.spec.table(name)
        with closing(self._connect()) as conn:
            cols = {r[1]: r[2] or "TEXT" for r in conn.execute(f'PRAGMA table_info("{name}")')}
        fks = {c.name: f"{c.ref_table}.{self.spec.table(c.ref_table).id_column}" for c in t.columns if c.kind == "ref"}
        if t.parent_table:
            p = self.spec.table(t.parent_table)
            fks[p.id_column] = f"{p.name}.{p.id_column}"
        return {"name": name, "description": t.label, "kind": "kmenová" if t.kind == "entity" else "události",
                "columns": cols, "primary_key": [t.id_column], "foreign_keys": fks}

    def list_tables(self) -> dict:
        return self._logged("list_tables", {}, lambda: {"tables": [
            {k: v for k, v in self._describe(t).items() if k in ("name", "description", "kind")} | {"columns": list(self._describe(t)["columns"])}
            for t in self._existing_tables()]})

    def describe_table(self, name: str) -> dict:
        def run():
            if name not in self._existing_tables():
                raise ValueError(f"neznámá tabulka {name!r}; dostupné: {', '.join(self._existing_tables())}")
            return self._describe(name)
        return self._logged("describe_table", {"name": name}, run)


def mode(run_dir: Path) -> dict:
    return {"session": WorldAgentSession, "system": SYSTEM_PROMPT.format(domain=_spec(run_dir).domain), "tools": TOOLS}


def start(run_dir: Path) -> dict:
    base.check_available()
    return base.start(run_dir, mode=mode(run_dir))


# ------------------------------------------------------------------ skóre proti pravdě světa
def score(answer: dict, run_dir: Path) -> dict:
    """Stejné části jako u sítě prodejen (cause_type 30, entity 20, timing 15, scope 20, evidence 15)."""
    from story2data.world import analytics
    spec = _spec(run_dir)
    causes = [e for e in analytics.truth_events(spec) if e["role"] == "cause"]
    pc = answer.get("primary_cause") or {}
    said_none = pc.get("type") == "none"
    notes, parts = [], {}
    parts["cause_type"] = 30.0 if said_none == (not causes) else 0.0
    entities = {str(e["entity"]) for e in causes if e["entity"]}
    ent = str(pc.get("entity") or "")
    parts["entity"] = 20.0 if (not causes and not ent) or (ent and ent in entities) or (causes and not entities and not ent) else 0.0
    if causes and answer.get("start_date"):
        try:
            gap = min(abs((pd.Timestamp(answer["start_date"]) - pd.Timestamp(e["start_date"])).days) for e in causes)
            parts["timing"] = round(15.0 * max(0.0, 1 - max(0, gap - 7) / 53), 1)
            notes.append(f"Začátek je {gap} dní od skutečného.")
        except (ValueError, TypeError):
            parts["timing"] = 0.0
    else:
        parts["timing"] = 15.0 if not causes and said_none else 0.0
    groups = set(map(str, (answer.get("affected") or {}).get("groups") or []))
    parts["scope"] = round(20.0 * len(groups & entities) / len(entities), 1) if entities else (20.0 if not groups or not causes else 10.0)
    ok = 0
    with closing(sqlite3.connect(f"file:{run_dir / 'dataset.sqlite'}?mode=ro", uri=True)) as conn:
        for item in (answer.get("evidence") or [])[:3]:
            try:
                if conn.execute(str(item.get("sql", ""))).fetchone() is not None:
                    ok += 1
            except sqlite3.Error:
                pass
    parts["evidence"] = 5.0 * ok
    if causes:
        notes.append("Skutečné příčiny: " + "; ".join(f"{e['type']} ({e['entity'] or 'celá firma'}, od {e['start_date']})" for e in causes))
    return {"total": round(sum(parts.values()), 1), "breakdown": parts, "notes": notes}


def result(run_dir: Path) -> dict:
    """GET …/agent – stejný tvar jako u sítě prodejen (log, answer, score, status)."""
    status = base.read_status(run_dir)
    unfinished = status["state"] in {"running", "error"} and (run_dir / base.RUNNING_LOG).exists()
    log_path = run_dir / (base.RUNNING_LOG if unfinished else "agent_log.jsonl")
    log = []
    if log_path.exists():
        lines = [line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        if status["state"] == "running":
            lines = [line for line in lines if line.endswith("}")]
        log = [json.loads(line) for line in lines]
    answer_path = run_dir / "agent_answer.json"
    answer = json.loads(answer_path.read_text(encoding="utf-8")) if answer_path.exists() and status["state"] != "running" else None
    return {"log": log, "answer": answer, "score": score(answer, run_dir) if answer else None, "status": status}
