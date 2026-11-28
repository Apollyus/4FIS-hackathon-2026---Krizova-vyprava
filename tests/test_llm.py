"""Testy LLM interpreteru.  Vlastník: Michal.

Většina testů běží s falešným LLM (monkeypatch complete_json) – nic neplatí a nepotřebuje klíč.
Skutečné API: RUN_LLM_TESTS=1 pytest tests/test_llm.py  (vyžaduje ANTHROPIC_API_KEY v .env).
"""
from __future__ import annotations

import os

import pytest

from story2data.config import EXAMPLES_DIR
from story2data.data.baseline import build_baseline
from story2data.llm import client, interpreter
from story2data.llm.client import LLMUnavailable
from story2data.llm.interpreter import InterpretError, fallback_example, interpret
from story2data.scenario import Scenario


@pytest.fixture(scope="module")
def base() -> Scenario:
    return Scenario.load(str(EXAMPLES_DIR / "supplier_delay.json"))


@pytest.fixture(scope="module")
def baseline(base):
    return build_baseline(base)


def _ev(typ, role="cause", start=59, ramp=14, dur=None, **params):
    p = {"supplier_id": None, "max_delay_days": None, "region_id": None, "price_cut_pct": None,
         "traffic_uplift_pct": None}
    p.update(params)
    return {"type": typ, "role": role, "start_day": start, "ramp_days": ramp, "duration_days": dur, "params": p}


def _out(events, status="supported", notes=(), unsupported=()):
    return {"events": events, "status": status, "notes": list(notes), "unsupported_parts": list(unsupported)}


@pytest.fixture()
def fake_llm(monkeypatch):
    """Falešné LLM: vrací odpovědi z fronty a pamatuje si, co dostalo."""
    calls, answers = [], []

    def fake(system, user, json_schema, timeout_s=30.0):
        calls.append({"system": system, "user": user, "schema": json_schema})
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a

    monkeypatch.setattr(interpreter, "complete_json", fake)
    return calls, answers


# ---------------------------------------------------------------- interpret s falešným LLM
def test_supported_story(fake_llm, baseline, base):
    calls, answers = fake_llm
    answers.append(_out([_ev("supplier_delay", supplier_id="SUP03", max_delay_days=6, price_cut_pct=99),
                         _ev("marketing_campaign", role="decoy", start=52, ramp=0, dur=14, traffic_uplift_pct=8)]))
    text = "Od března SUP03 postupně dodává pozdě, zároveň běží kampaň."
    sc = interpret(text, baseline, base)
    assert [e.type for e in sc.events] == ["supplier_delay", "marketing_campaign"]
    assert [e.event_id for e in sc.events] == ["E1", "E2"]
    assert sc.events[0].params == {"supplier_id": "SUP03", "max_delay_days": 6}     # cizí parametry pryč
    assert sc.events[1].params == {"traffic_uplift_pct": 8, "region_id": None}
    assert sc.events[1].role == "decoy"
    assert sc.interpretation.status == "supported" and sc.interpretation.source_text == text
    assert sc.company == base.company and sc.seed == base.seed                      # firmu LLM nemění
    # prompt obsahuje katalog, firmu i období
    assert "SUP03" in calls[0]["system"] and "competitor_price_war" in calls[0]["system"]
    assert base.period.start.isoformat() in calls[0]["system"]


def test_invalid_id_triggers_one_retry(fake_llm, baseline, base):
    calls, answers = fake_llm
    answers.append(_out([_ev("supplier_delay", supplier_id="SUP99", max_delay_days=5)]))
    answers.append(_out([_ev("supplier_delay", supplier_id="SUP05", max_delay_days=5)]))
    sc = interpret("Dodavatel SUP99 má zpoždění.", baseline, base)
    assert len(calls) == 2 and "SUP99" in calls[1]["user"] and "neexistuje" in calls[1]["user"]
    assert sc.events[0].params["supplier_id"] == "SUP05"


def test_two_invalid_answers_raise(fake_llm, baseline, base):
    _, answers = fake_llm
    answers += [_out([_ev("competitor_price_war", region_id="REG9", price_cut_pct=10)])] * 2
    with pytest.raises(InterpretError):
        interpret("Cenová válka v REG9.", baseline, base)


def test_start_day_out_of_period_is_retried(fake_llm, baseline, base):
    calls, answers = fake_llm
    answers.append(_out([_ev("supplier_delay", start=400, supplier_id="SUP03", max_delay_days=4)]))
    answers.append(_out([_ev("supplier_delay", start=150, supplier_id="SUP03", max_delay_days=4)]))
    sc = interpret("Na konci roku zpoždění SUP03.", baseline, base)
    assert len(calls) == 2 and sc.events[0].start_day == 150


def test_unsupported_story(fake_llm, baseline, base):
    _, answers = fake_llm
    answers.append(_out([], status="unsupported", unsupported=["manažer krade ze skladu"]))
    sc = interpret("Manažer prodejny krade ze skladu.", baseline, base)
    assert sc.events == [] and sc.interpretation.status == "unsupported"
    assert sc.interpretation.unsupported_parts == ["manažer krade ze skladu"]


def test_nothing_happened_is_a_valid_calm_world(fake_llm, baseline, base):
    """„Nic se nestalo“: žádná událost a nic nepodporovaného = klidný svět, ne „nepodporováno“ (dřív 422)."""
    _, answers = fake_llm
    answers.append(_out([], status="supported"))
    sc = interpret("12 prodejen, půl roku 2026. Nic mimořádného se nestalo.", baseline, base)
    assert sc.events == [] and sc.interpretation.status == "supported"
    assert any("klidný svět" in n for n in sc.interpretation.notes)


def test_partial_never_reported_as_supported(fake_llm, baseline, base):
    _, answers = fake_llm
    answers.append(_out([_ev("competitor_price_war", region_id="REG2", price_cut_pct=15)],
                        status="supported", unsupported=["stávka řidičů"]))
    sc = interpret("Konkurence v REG2 zlevní a stávkují řidiči.", baseline, base)
    assert sc.interpretation.status == "partial"


def test_llm_unavailable_falls_back(fake_llm, baseline, base):
    _, answers = fake_llm
    answers.append(LLMUnavailable("bez klíče"))
    sc = interpret("Konkurence v Brně zlevňuje.", baseline, base)
    assert [e.type for e in sc.events if e.role == "cause"] == ["competitor_price_war"]
    assert sc.interpretation.status == "partial" and "bez klíče" in sc.interpretation.notes[0]


# ---------------------------------------------------------------- fallback a klient
@pytest.mark.parametrize("text,expected", [
    ("Od března začne dodavatel mléka dodávat pozdě.", "supplier_delay"),
    ("Konkurence v regionu Jižní Morava výrazně zlevní.", "price_war"),
    ("Dodavatel SUP05 zpožďuje a k tomu cenová válka v Praze.", "combo"),
    ("Normální pololetí, nic se neděje.", "no_event"),
    ("ZPOZDENI dodavek bez diakritiky", "supplier_delay"),
])
def test_fallback_keywords(text, expected):
    sc = fallback_example(text)
    ref = Scenario.load(str(EXAMPLES_DIR / f"{expected}.json"))
    assert [e.type for e in sc.events] == [e.type for e in ref.events]
    assert sc.interpretation.status == "partial" and sc.interpretation.source_text == text


def test_client_none_raises(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "none")
    with pytest.raises(LLMUnavailable):
        client.complete_json("s", "u", {"type": "object"})


def test_interpret_without_llm_does_not_crash(monkeypatch, baseline, base):
    """Akceptační kritérium: bez API klíče fallback, ne pád."""
    monkeypatch.setenv("LLM_PROVIDER", "none")
    sc = interpret("Dodavatel SUP03 začne dodávat pozdě.", baseline, base)
    assert sc.events and sc.interpretation.status == "partial"


def test_invalid_json_is_unavailable():
    with pytest.raises(LLMUnavailable):
        client._parse("{nedokončené")
    with pytest.raises(LLMUnavailable):
        client._parse("[1, 2]")
    assert client._parse('{"events": []}') == {"events": []}


def test_openai_requires_model(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_MODEL", "")
    with pytest.raises(LLMUnavailable):
        client.complete_json("s", "u", {"type": "object"})


# ---------------------------------------------------------------- skutečné LLM (volitelné, stojí peníze)
LIVE = [
    ("Od března začne dodavatel SUP03 postupně dodávat pozdě, až o 6 dní. Zároveň běží kampaň.",
     {"supplier_delay"}, "supported"),
    ("V Jižní Moravě začne v dubnu konkurence zlevňovat o 15 % a vydrží to dva měsíce.",
     {"competitor_price_war"}, "supported"),
    ("Dodavatel mléčných výrobků má od února problémy s dodávkami.", {"supplier_delay"}, "supported"),
    ("Celé pololetí je klidné, jen v květnu proběhne celostátní kampaň.", {"marketing_campaign"}, "supported"),
    ("Od dubna zlevní konkurence v Praze a k tomu stávkují řidiči kamionů.", {"competitor_price_war"}, "partial"),
    ("Manažer prodejny v Ostravě krade ze skladu.", set(), "unsupported"),
]


@pytest.mark.skipif(os.getenv("RUN_LLM_TESTS") != "1", reason="živé LLM jen s RUN_LLM_TESTS=1")
@pytest.mark.parametrize("text,types,status", LIVE)
def test_live_llm(text, types, status, baseline, base):
    sc = interpret(text, baseline, base)
    assert not any("LLM není k dispozici" in n for n in sc.interpretation.notes), sc.interpretation.notes
    assert {e.type for e in sc.events} >= types
    assert sc.interpretation.status == status, sc.interpretation


def test_fallback_uses_only_existing_ids():
    """Záložní vzor (combo: SUP05, REG3) v malé firmě: ID přesměrovaná na existující, s poznámkou."""
    from story2data.data.baseline import build_baseline
    from story2data.scenario import Company
    small = Scenario(scenario_id="pribeh", company=Company(n_regions=2, n_stores=2, n_suppliers=3, n_categories=3, n_products=20, n_customers=100))
    sc = fallback_example("Dodavatel zpožďuje a konkurence zlevní.", small, reason="test")
    b = build_baseline(sc)
    for e in sc.events:
        assert e.params.get("supplier_id") in (None, *b.suppliers["supplier_id"])
        assert e.params.get("region_id") in (None, *b.regions["region_id"])
    assert sc.scenario_id == "pribeh" and any("ve firmě není" in n for n in sc.interpretation.notes)


# ---------------------------------------------------------------- limit structured outputu
def _union_params(schema: dict) -> int:
    """Počet parametrů s union typem (["x", "null"] nebo anyOf), rekurzivně jako je počítá Anthropic API."""
    n = 0
    for prop in (schema.get("properties") or {}).values():
        n += isinstance(prop.get("type"), list) or "anyOf" in prop
        n += _union_params(prop)
        for sub in [prop.get("items") or {}, *prop.get("anyOf", [])]:
            n += _union_params(sub) + (_union_params(sub.get("items") or {}) if isinstance(sub, dict) else 0)
    return n


def test_llm_schemas_union_limit():
    """Anthropic odmítne schéma s víc než 16 union parametry (chyba 400) a příběh pak potichu spadne na
    heuristiku. Tak se to stalo po přidání chyb v datech do nastavení firmy (17 parametrů)."""
    from story2data import story
    from story2data.llm import charts
    from story2data.world import interpret as world_interpret
    schemas = {"story._SETUP_SCHEMA": story._SETUP_SCHEMA, "interpreter._OUTPUT_SCHEMA": interpreter._OUTPUT_SCHEMA,
               "charts._OUTPUT_SCHEMA": charts._OUTPUT_SCHEMA, "world.OUTPUT_SCHEMA": world_interpret.OUTPUT_SCHEMA}
    counts = {name: _union_params(s) for name, s in schemas.items()}
    assert all(n <= 16 for n in counts.values()), counts
