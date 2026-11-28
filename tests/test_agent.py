"""Testy sqlguard, MCP session a skórování.  Vlastník: Vojta."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from story2data.analytics.sqlguard import SqlRejected, check_query, open_readonly, run_select
from story2data.evaluation.scoring import score
from story2data.mcp_server import AgentSession, build_server
from test_investigate import build_world

GOOD_SQL = "SELECT supplier_id, COUNT(*) FROM purchase_orders GROUP BY supplier_id"


def _truth(causes=True, kind="supplier"):
    events = []
    if causes and kind == "supplier":
        events.append({"event_id": "E1", "type": "supplier_delay", "role": "cause", "start_date": "2026-02-15",
                       "entity": "SUP02", "affected_categories": ["CAT03", "CAT04"], "params": {"supplier_id": "SUP02"}})
    if causes and kind == "combo":
        events += [{"event_id": "E1", "type": "supplier_delay", "role": "cause", "start_date": "2026-02-15",
                    "entity": "SUP02", "affected_categories": ["CAT03"], "params": {"supplier_id": "SUP02"}},
                   {"event_id": "E2", "type": "competitor_price_war", "role": "cause", "start_date": "2026-04-01",
                    "entity": "REG1", "affected_categories": ["CAT01"], "params": {"region_id": "REG1"}}]
    events.append({"event_id": "E9", "type": "marketing_campaign", "role": "decoy", "start_date": "2026-02-08",
                   "entity": None, "affected_categories": [], "params": {}})
    return {"events": events, "propagation": [], "counterfactual": {"gap_pct": -10.0}}


@pytest.fixture
def run_dir(tmp_path):
    d = tmp_path / "run"
    (d / "_truth").mkdir(parents=True)
    dst = sqlite3.connect(d / "dataset.sqlite")
    build_world(supplier_delay=True).backup(dst)
    dst.close()
    (d / "_truth" / "ground_truth.json").write_text(json.dumps(_truth()))
    return d


def _answer(**kw):
    a = {"primary_cause": {"type": "supplier_delay", "entity": "SUP02"}, "start_date": "2026-02-16",
         "affected": {"categories": ["CAT03", "CAT04"], "regions": [], "stores": []},
         "impact_estimate_pct": 9, "evidence": [{"claim": "c", "sql": GOOD_SQL}], "confidence": 0.8}
    a.update(kw)
    return a


# ---------------- sqlguard ----------------

@pytest.mark.parametrize("q", ["DROP TABLE stores", "DELETE FROM stores", "PRAGMA table_info(stores)",
                               "ATTACH DATABASE 'x' AS y", "SELECT 1; SELECT 2", "", "  "])
def test_check_query_rejects_non_select(q):
    with pytest.raises(SqlRejected):
        check_query(q)


def test_run_select_readonly_limit_and_truncation(run_dir):
    conn = open_readonly(run_dir / "dataset.sqlite")
    res = run_select(conn, "SELECT * FROM store_visits_daily", limit=5)
    assert len(res["rows"]) == 5 and res["truncated"] and res["columns"][:2] == ["date", "store_id"]
    assert run_select(conn, "WITH x AS (SELECT 1 AS a) SELECT a FROM x;")["rows"] == [[1]]
    with pytest.raises(SqlRejected):
        run_select(conn, "SELECT * FROM does_not_exist")
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM stores")                                  # připojení je read-only


def test_open_readonly_refuses_other_files(tmp_path, run_dir):
    with pytest.raises(FileNotFoundError):
        open_readonly(run_dir / "_truth" / "ground_truth.json")
    with pytest.raises(FileNotFoundError):
        open_readonly(tmp_path / "missing" / "dataset.sqlite")


# ---------------- MCP session ----------------

def test_session_tools_and_log(run_dir):
    s = AgentSession(run_dir)
    info = s.dataset_info()
    assert info["period"]["start"] == "2026-01-01" and info["tables"]["stores"] == 4
    assert "ground_truth" not in json.dumps(info)
    assert {t["name"] for t in s.list_tables()["tables"]} >= {"stores", "transactions"}
    assert s.describe_table("products")["foreign_keys"]["supplier_id"] == "suppliers.supplier_id"
    assert "error" in s.describe_table("sqlite_master") and "error" in s.describe_table("../_truth")
    assert s.run_sql(GOOD_SQL)["rows"]
    assert "error" in s.run_sql("DROP TABLE stores")
    bad = s.submit_answer({"primary_cause": {}})
    assert "error" in bad and not (run_dir / "agent_answer.json").exists()
    assert s.submit_answer(_answer())["status"] == "ok"
    assert json.loads((run_dir / "agent_answer.json").read_text())["start_date"] == "2026-02-16"
    log = [json.loads(l) for l in (run_dir / "agent_log.jsonl").read_text().splitlines()]
    assert [e["tool"] for e in log][:3] == ["dataset_info", "list_tables", "describe_table"]
    assert all({"ts", "tool", "args", "result_preview"} <= set(e) for e in log) and len(log) == 9


def test_build_server_registers_tools(run_dir):
    import asyncio
    server = build_server(run_dir)
    tools = server.list_tools()
    names = {t.name for t in (asyncio.run(tools) if asyncio.iscoroutine(tools) else tools)}
    assert names == {"dataset_info", "list_tables", "describe_table", "run_sql", "submit_answer"}


# ---------------- scoring ----------------

def test_perfect_answer_scores_100(run_dir):
    r = score(_answer(start_date="2026-02-15"), run_dir)
    assert r["total"] == 100 and r["breakdown"] == {"cause_type": 30, "entity": 20, "timing": 15, "scope": 20, "evidence": 15}


def test_impact_note_speaks_one_language(run_dir):
    """Agent: kladné = pokles; pravda: záporné = pokles. Poznámka obojí řekne slovy, ne „9 % vs. -10 %“."""
    notes = score(_answer(), run_dir)["notes"]          # agent 9 (pokles), pravda gap_pct -10 (pokles)
    note = next(n for n in notes if "neboduje" in n)
    assert "agenta: pokles o 9.0 %" in note and "bez příčin: pokles o 10.0 %" in note


def test_partial_credit(run_dir):
    r = score(_answer(start_date="2026-03-01",                                   # 14 dní vedle → půl
                      affected={"categories": ["CAT03"], "regions": []},          # Jaccard 1/2
                      evidence=[{"claim": "ok", "sql": GOOD_SQL}, {"claim": "x", "sql": "DROP TABLE stores"},
                                {"claim": "empty", "sql": "SELECT * FROM stores WHERE 1=0"}]), run_dir)
    assert r["breakdown"]["timing"] == 7.5 and r["breakdown"]["scope"] == 10 and r["breakdown"]["evidence"] == 5
    assert r["total"] == 30 + 20 + 7.5 + 10 + 5
    assert any("SQL nelze spustit" in n for n in r["notes"]) and any("neboduje" in n for n in r["notes"])


def test_wrong_cause_and_missing_pieces(run_dir):
    r = score({"primary_cause": {"type": "marketing_campaign", "entity": "MK1"}}, run_dir)
    assert r["total"] == 0 and r["breakdown"]["evidence"] == 0


def test_timing_far_off_and_bad_date(run_dir):
    assert score(_answer(start_date="2026-05-01"), run_dir)["breakdown"]["timing"] == 0
    assert score(_answer(start_date="not-a-date"), run_dir)["breakdown"]["timing"] == 0


def test_no_event_world(run_dir):
    (run_dir / "_truth" / "ground_truth.json").write_text(json.dumps(_truth(causes=False)))
    ok = score({"primary_cause": {"type": "none", "entity": None}, "start_date": None,
                "affected": {"categories": [], "regions": []}, "evidence": [{"sql": GOOD_SQL}]}, run_dir)
    assert ok["total"] == 100
    fake = score(_answer(), run_dir)                                              # agent „našel“ příčinu, která není
    assert fake["breakdown"]["cause_type"] == 0 and fake["breakdown"]["entity"] == 0 and fake["breakdown"]["timing"] == 0
    assert fake["breakdown"]["scope"] == 0 and fake["total"] == 15


def test_combo_scored_against_best_matching_cause(run_dir):
    (run_dir / "_truth" / "ground_truth.json").write_text(json.dumps(_truth(kind="combo")))
    r = score(_answer(affected={"categories": ["CAT03"], "regions": []}, start_date="2026-02-15"), run_dir)
    assert r["total"] == 100 and any("nezachyceno: competitor_price_war" in n for n in r["notes"])
    r2 = score({"primary_cause": {"type": "competitor_price_war", "entity": "REG1"}, "start_date": "2026-04-02",
                "affected": {"categories": ["CAT01"], "regions": ["REG1"]}, "evidence": []}, run_dir)
    assert r2["breakdown"]["cause_type"] == 30 and r2["breakdown"]["entity"] == 20 and r2["breakdown"]["timing"] == 15


def test_session_works_from_another_thread(run_dir):
    """MCP volá tooly z jiného vlákna, než ve kterém vznikla session (regrese ze smoke testu přes stdio)."""
    import threading
    s, out = AgentSession(run_dir), {}
    t = threading.Thread(target=lambda: out.update(r=s.run_sql("SELECT COUNT(*) FROM stores"), i=s.dataset_info()))
    t.start(); t.join()
    assert out["r"]["rows"] == [[4]] and out["i"]["tables"]["stores"] == 4


# ---------------- výukový balíček a slepá sada ----------------

def _pack_run(run_dir):
    (run_dir / "_truth" / "ground_truth.json").write_text(json.dumps({
        **_truth(),
        "events": [{**e, "ramp_end_date": "2026-03-01", "end_date": None} if e["role"] == "cause"
                   else {**e, "ramp_end_date": e["start_date"], "end_date": "2026-02-21"} for e in _truth()["events"]],
        "counterfactual": {"gap_pct": -12.3, "gap_abs": -4000.0, "revenue_actual": 31000.0, "revenue_cf": 35000.0},
        "propagation": [{"event_id": "E1", "table": "deliveries", "metric": "delivery_delay",
                         "first_effect_date": "2026-02-19", "lag_days": 4}]}))
    from story2data.evaluation.teaching_pack import build_teaching_pack
    return build_teaching_pack(run_dir)


def test_teaching_pack_student_sheet_has_no_hints(run_dir):
    pack = _pack_run(run_dir)
    student = (pack / "zadani_student.md").read_text()
    assert "Symptom" in student and "klesly" in student and "`transactions`" in student
    for leak in ("SUP02", "supplier_delay", "zpoždění dodavatele", "CAT03", "ground", "kontrafakt"):
        assert leak not in student, leak
    assert (pack / "dataset.sqlite").exists() and not (pack / "_truth").exists()


def test_teaching_pack_teacher_sheet_and_reference_sql_run(run_dir):
    import re
    pack = _pack_run(run_dir)
    teacher = (pack / "reseni_ucitel.md").read_text()
    for must in ("SUP02", "2026-02-15", "12.3 %", "substituce", "CAT03, CAT04", "Falešné stopy", "31 000"):
        assert must in teacher, must
    queries = re.findall(r"```sql\n(.*?)\n```", teacher, re.S)
    assert 3 <= len(queries) <= 5
    conn = open_readonly(pack / "dataset.sqlite")
    for q in queries:
        assert run_select(conn, q, limit=3)["rows"], q


def test_teaching_pack_rejects_unsafe_entity_in_truth(run_dir):
    from story2data.evaluation.teaching_pack import _reference_queries
    with pytest.raises(ValueError):
        _reference_queries([{"role": "cause", "type": "supplier_delay", "entity": "X'; DROP TABLE a;--"}])


def test_blind_set_is_deterministic_hidden_and_not_demo():
    import importlib.util, sys
    spec = importlib.util.spec_from_file_location("make_blind_set", "scripts/make_blind_set.py")
    mod = importlib.util.module_from_spec(spec); sys.modules["make_blind_set"] = mod; spec.loader.exec_module(mod)
    sc, labels = mod.make_scenarios(2026)
    assert sorted(sc) == ["B1", "B2", "B3", "B4"] and sorted(l["kind"] for l in labels.values()) == sorted(mod.KINDS)
    sc2, labels2 = mod.make_scenarios(2026)
    assert labels == labels2 and {k: v.run_id() for k, v in sc.items()} == {k: v.run_id() for k, v in sc2.items()}
    assert mod.make_scenarios(7)[1] != labels                                  # jiný master seed → jiná sada
    for sid, s in sc.items():
        assert s.seed != 42 and s.scenario_id == sid and sid in s.run_id()
        assert not any(w in s.run_id() for w in ("supplier", "price", "combo", "none"))
        causes = [e for e in s.events if e.role == "cause"]
        assert len(causes) == {"supplier_delay": 1, "competitor_price_war": 1, "no_event": 0, "combo": 2}[labels[sid]["kind"]]
        assert s.counterfactual().events == [e for e in s.events if e.role == "decoy"]
        for e in s.events:
            assert e.params.get("supplier_id") not in ("SUP03", "SUP05") and e.params.get("region_id") != "REG2"
