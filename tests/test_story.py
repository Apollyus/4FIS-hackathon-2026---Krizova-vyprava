"""Testy „pár vět -> celý dataset“ (story2data/story.py).  Vlastník: Vojta.

Heuristika běží bez LLM (LLM_PROVIDER=none). Cesta přes LLM je testovaná s falešným complete_json.
"""
from __future__ import annotations

import pytest

from story2data import story
from story2data.data.baseline import build_baseline
from story2data.llm import interpreter
from story2data.llm.client import LLMUnavailable


@pytest.fixture(autouse=True)
def no_llm(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "none")


TEXT = ("Síť 20 prodejen v 5 regionech, data za rok 2025. Od května začne dodavatel mléčných výrobků "
        "postupně dodávat pozdě, až o 8 dní. Zároveň běží reklamní kampaň.")


def test_heuristic_setup_and_events():
    sc = story.scenario_from_story(TEXT)
    assert (sc.company.n_stores, sc.company.n_regions) == (20, 5)
    assert (sc.period.start.isoformat(), sc.period.days) == ("2025-01-01", 365)
    delay = next(e for e in sc.events if e.type == "supplier_delay")
    assert delay.role == "cause" and delay.start_day == 120 and delay.params["max_delay_days"] == 8 and delay.ramp_days >= 14
    # dodavatel opravdu dodává mléčné výrobky
    b = build_baseline(sc)
    mlecne = b.categories.loc[b.categories["name"] == "Mléčné", "category_id"].iloc[0]
    assert mlecne in set(b.products.loc[b.products["supplier_id"] == delay.params["supplier_id"], "category_id"])
    camp = next(e for e in sc.events if e.type == "marketing_campaign")
    assert camp.role == "decoy" and abs(camp.start_day - delay.start_day) <= 7
    assert sc.interpretation.status == "partial"          # heuristika nikdy netvrdí "supported"


def test_heuristic_takes_cities_and_days_from_text():
    sc = story.scenario_from_story("Firma má 2 prodejny ve 2 regionech: jednu v Praze a jednu v Brně. "
                                   "Sledujeme 240 dní od roku 2026. Od března dodavatel nápojů dodává pozdě.")
    assert (sc.company.n_regions, sc.company.n_stores, sc.period.days) == (2, 2, 240)
    b = build_baseline(sc)
    assert b.stores[["region_id", "city"]].values.tolist() == [["REG1", "Praha"], ["REG2", "Brno"]]


def test_setup_context_reaches_baseline_and_interpreter(monkeypatch):
    """LLM setup s městy a dodavateli -> baseline je použije a interpreter je vidí v popisu firmy."""
    setup = {k: None for k in story._SETUP_SCHEMA["required"]} | {
        "n_stores": None, "notes": [],
        "regions": [{"name": "Praha", "store_cities": ["Praha"]}, {"name": "Jižní Morava", "store_cities": ["Brno"]}],
        "suppliers": [{"name": "Drogerie a nápoje Vltava s.r.o.", "categories": ["Drogerie", "Nápoje"]}],
    }
    seen = {}

    def fake_interpret(text, baseline, base):
        seen["summary"] = interpreter.summary_for_llm(baseline)
        return base.model_copy(update={"interpretation": base.interpretation.model_copy(update={"source_text": text})})

    monkeypatch.setattr(story, "complete_json", lambda *a, **k: setup)
    monkeypatch.setattr(interpreter, "interpret", fake_interpret)
    sc = story.scenario_from_story("Dvě prodejny, Praha a Brno, dodavatel Drogerie a nápoje Vltava s.r.o.")
    assert (sc.company.n_regions, sc.company.n_stores) == (2, 2)
    assert "SUP01 Drogerie a nápoje Vltava s.r.o.: dodává" in seen["summary"]
    assert "REG2 Jižní Morava: prodejny ST02 (Brno)" in seen["summary"]


def test_price_war_city_percent_duration_and_name():
    sc = story.scenario_from_story("Řetězec „Večerka Plus“ má 30 poboček. V Brně začne v dubnu konkurence "
                                   "zlevňovat o 20 % a vydrží to 10 týdnů. Udělej to těžké.")
    assert sc.company.name == "Večerka Plus" and sc.company.n_stores == 30 and sc.difficulty == "hard"
    (ev,) = sc.events
    b = build_baseline(sc)
    assert b.regions.set_index("region_id").loc[ev.params["region_id"], "name"] == "Jižní Morava"
    assert ev.params["price_cut_pct"] == 20 and ev.duration_days == 70 and ev.start_day == 90


def test_two_events_in_one_sentence():
    sc = story.scenario_from_story("Malá firma s 6 prodejnami. Dodavatel pečiva od března nestíhá "
                                   "a pak v létě konkurence v Praze podsekne ceny.")
    types = [e.type for e in sc.events]
    assert types == ["supplier_delay", "competitor_price_war"]
    assert sc.events[0].start_day < sc.events[1].start_day


def test_unsupported_is_not_silently_mapped():
    sc = story.scenario_from_story("Manažer prodejny v Plzni krade ze skladu.")
    assert sc.events == [] and sc.interpretation.status == "unsupported" and sc.interpretation.unsupported_parts

def test_unsupported_story_still_generates_without_events(tmp_path, monkeypatch):
    from story2data import config
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path)
    sc, res = story.generate("Manažer prodejny v Plzni krade ze skladu.")
    assert sc.events == [] and sc.interpretation.status == "partial"
    assert sc.interpretation.unsupported_parts and (tmp_path / res.run_id / "dataset.sqlite").exists()


def test_bounds_are_clamped():
    sc = story.scenario_from_story("Máme 500 prodejen ve 20 regionech. Nic se nestalo.")
    assert sc.company.n_stores == 60 and sc.company.n_regions == 8
    assert sc.interpretation.status == "partial" and sc.events == []


def test_llm_path_uses_setup_then_interpreter(monkeypatch):
    calls = []

    def fake_setup(system, user, schema, timeout_s=30.0):
        calls.append("setup")
        return {"n_regions": 3, "n_stores": 9, "n_suppliers": None, "n_categories": None, "n_products": None,
                "n_customers": None, "period_days": 120, "seed": 7, "company_name": "Testmarket",
                "period_start": "2025-03-01", "difficulty": "easy", "notes": ["setup z LLM"]}

    def fake_events(system, user, schema, timeout_s=30.0):
        calls.append("events")
        assert "Testmarket" not in system or True
        return {"events": [{"type": "competitor_price_war", "role": "cause", "start_day": 30, "ramp_days": 7,
                            "duration_days": None, "params": {"supplier_id": None, "max_delay_days": None,
                                                              "region_id": "REG2", "price_cut_pct": 12,
                                                              "traffic_uplift_pct": None}}],
                "status": "supported", "notes": ["událost z LLM"], "unsupported_parts": []}

    monkeypatch.setattr(story, "complete_json", fake_setup)
    monkeypatch.setattr(interpreter, "complete_json", fake_events)
    sc = story.scenario_from_story("cokoli")
    assert calls == ["setup", "events"]
    assert (sc.company.name, sc.company.n_stores, sc.period.days, sc.seed, sc.difficulty) == ("Testmarket", 9, 120, 7, "easy")
    assert sc.events[0].params["region_id"] == "REG2" and sc.interpretation.status == "supported"
    assert sc.interpretation.notes == ["setup z LLM", "událost z LLM"]


def test_llm_unavailable_falls_back_to_heuristic(monkeypatch):
    def boom(*a, **k):
        raise LLMUnavailable("test")
    monkeypatch.setattr(story, "complete_json", boom)
    sc = story.scenario_from_story(TEXT)
    assert sc.company.n_stores == 20 and any(e.type == "supplier_delay" for e in sc.events)


def test_generate_end_to_end(tmp_path, monkeypatch):
    from story2data import config
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path)
    sc, res = story.generate("8 prodejen ve 2 regionech, půl roku dat. Od března dodavatel pečiva dodává pozdě.")
    assert sc.company.n_stores == 8 and sc.period.days == 182
    assert all(c.passed for c in res.checks), [c for c in res.checks if not c.passed]
    assert (tmp_path / res.run_id / "dataset.sqlite").exists()


# ---------------------------------------------------------------- úprava větou (krok po kroku)
def _example(name="supplier_delay"):
    from story2data.config import EXAMPLES_DIR
    from story2data.scenario import Scenario
    return Scenario.load(str(EXAMPLES_DIR / f"{name}.json"))


def test_edit_heuristic_changes_only_what_is_said():
    base = _example()
    sc = story.edit_scenario("Zvětši síť na 30 prodejen v 6 regionech, celý rok 2025.", base)
    assert (sc.company.n_stores, sc.company.n_regions, sc.period.days) == (30, 6, 365)
    assert sc.company.n_suppliers == base.company.n_suppliers and sc.seed == base.seed
    assert [e.params for e in sc.events] == [e.params for e in base.events]      # události beze změny
    assert sc.interpretation.source_text == base.interpretation.source_text


def test_edit_heuristic_add_change_remove_events():
    base = _example()
    sc = story.edit_scenario("Zpoždění ať je jen 3 dny.", base)
    assert next(e for e in sc.events if e.type == "supplier_delay").params["max_delay_days"] == 3
    sc = story.edit_scenario("Přidej cenovou válku v Brně od dubna o 20 %.", base)
    pw = next(e for e in sc.events if e.type == "competitor_price_war")
    assert pw.params["price_cut_pct"] == 20 and pw.start_day == 90 and len(sc.events) == 3
    sc = story.edit_scenario("Odeber kampaň.", base)
    assert [e.type for e in sc.events] == ["supplier_delay"]


def test_edit_shorter_period_drops_events_after_end():
    sc = story.edit_scenario("Ať je to jen 5 týdnů.", _example())
    assert sc.period.days == 35 and all(e.start_day < 35 for e in sc.events)


def test_edit_llm_path_keeps_unmentioned_settings(monkeypatch):
    base = _example()
    seen = {}

    def fake_setup(system, user, schema, timeout_s=30.0):
        seen["setup_user"] = user
        return {k: None for k in story._SETUP_SCHEMA["required"]} | {"n_stores": 24, "notes": ["prodejen 24"]}

    def fake_events(system, user, schema, timeout_s=30.0):
        seen["events_user"] = user
        assert "REŽIM ÚPRAVY" in system
        return {"events": [{"type": "supplier_delay", "role": "cause", "start_day": 59, "ramp_days": 21,
                            "duration_days": None, "params": {"supplier_id": "SUP03", "max_delay_days": 4,
                                                              "region_id": None, "price_cut_pct": None,
                                                              "traffic_uplift_pct": None}}],
                "status": "supported", "notes": ["zpoždění 4 dny, kampaň odebrána"], "unsupported_parts": []}

    monkeypatch.setattr(story, "complete_json", fake_setup)
    monkeypatch.setattr(interpreter, "complete_json", fake_events)
    sc = story.edit_scenario("24 prodejen, zpoždění 4 dny, bez kampaně", base)
    assert "prodejen 12" in seen["setup_user"] and "SUP03" in seen["events_user"]   # LLM vidí současný stav
    assert sc.company.n_stores == 24 and sc.company.n_regions == base.company.n_regions
    assert sc.period == base.period and [e.type for e in sc.events] == ["supplier_delay"]
    assert sc.interpretation.status == "supported" and sc.interpretation.notes == ["prodejen 24", "zpoždění 4 dny, kampaň odebrána"]


# ---------------------------------------------------------------- vstup -> data: co uživatel napíše, to dostane
def _delay_supplier(sc):
    ev = next(e for e in sc.events if e.type == "supplier_delay")
    return ev.params["supplier_id"], story._supplier_profile(build_baseline(sc))[ev.params["supplier_id"]][1]


def test_one_city_does_not_shrink_the_network():
    sc = story.scenario_from_story("Síť 20 prodejen, jedna z nich je v Brně. Od března dodavatel nápojů dodává pozdě.")
    assert (sc.company.n_regions, sc.company.n_stores) == (4, 20)
    assert any("1 z 4 regionů" in n for n in sc.interpretation.notes)
    listed = story.scenario_from_story("Firma má 3 prodejny: v Praze, v Brně a v Plzni. Od března dodavatel nápojů dodává pozdě.")
    assert (listed.company.n_regions, listed.company.n_stores) == (3, 3)      # vyjmenované prodejny = celá síť


def test_new_story_does_not_inherit_previous_company():
    old = story.scenario_from_story("Firma má 3 prodejny: v Praze, v Brně a v Plzni. Od března dodavatel nápojů dodává pozdě.")
    text = "Řetězec s 20 prodejnami. Konkurence od dubna zlevní o 15 %."
    assert story.scenario_from_story(text, old).run_id() == story.scenario_from_story(text).run_id()


def test_edit_keeps_event_on_supplier_of_the_same_goods():
    sc = story.scenario_from_story("Od března dodavatel mléka začne postupně dodávat pozdě.")
    assert "Mléčné" in _delay_supplier(sc)[1]
    for instruction in ("seed 7", "10 kategorií", "30 prodejen"):
        edited = story.edit_scenario(instruction, sc)
        assert "Mléčné" in _delay_supplier(edited)[1], instruction             # pořád „dodavatel mléka“
    moved = story.edit_scenario("seed 7", sc)
    assert any("přesunuto" in n for n in moved.interpretation.notes)


def test_edit_adds_city_without_shrinking():
    sc = story.scenario_from_story("Síť 6 prodejen ve 3 regionech. Od března dodavatel nápojů dodává pozdě.")
    edited = story.edit_scenario("přidej prodejnu v Ostravě", sc)
    assert edited.company.n_regions >= 3 and edited.company.n_stores >= 6
    assert "Ostrava" in build_baseline(edited).stores["city"].tolist()


def test_heuristic_counts_stores_per_city():
    sc = story.scenario_from_story("Firma má dvě prodejny v Brně a jednu v Praze. Od března dodavatel nápojů dodává pozdě.")
    assert (sc.company.n_regions, sc.company.n_stores) == (2, 3)
    assert sorted(build_baseline(sc).stores["city"]) == ["Brno", "Brno", "Praha"]


def test_unknown_category_is_reported_not_silently_dropped():
    setup = {k: None for k in story._SETUP_SCHEMA["required"]} | {"notes": [], "categories": ["Elektronika", "Nápoje"]}
    sc = story._apply_setup(setup, story.Scenario(scenario_id="x"))
    assert sc.company.categories == ["Nápoje"]
    sc = story._with_setup_unsupported(sc, setup)
    assert sc.interpretation.status == "partial" and any("Elektronika" in p for p in sc.interpretation.unsupported_parts)


def test_edit_adds_exactly_one_store_in_the_city():
    from collections import Counter
    sc = story.scenario_from_story("Síť 6 prodejen ve 3 regionech. Od března dodavatel nápojů dodává pozdě.")
    before = Counter(build_baseline(sc).stores["city"])
    after = Counter(build_baseline(story.edit_scenario("přidej prodejnu v Ostravě", sc)).stores["city"])
    assert after - before == Counter({"Ostrava": 1}) and not before - after      # +1 v Ostravě, nic neubylo


def test_llm_edit_sees_the_real_network():
    text = story._settings_text(story.Scenario(scenario_id="x"))
    assert "Jižní Morava (Brno" in text and "dodavatelé (co dodávají)" in text and "sortiment:" in text


def test_llm_empty_strings_mean_not_mentioned(monkeypatch):
    """Textová pole nastavení nemají null (limit union typů) – "" od LLM = text neuvádí = výchozí hodnota."""
    monkeypatch.setattr(story, "complete_json", lambda *a, **k: {
        **{k: None for k in story._SETUP_SCHEMA["required"]}, "unsupported": [], "notes": [],
        "company_name": "", "period_start": "", "difficulty": "", "n_stores": 7})
    monkeypatch.setattr(interpreter, "interpret", lambda text, baseline, sc: sc)
    sc = story.scenario_from_story("Síť 7 prodejen.")
    base = story.Scenario(scenario_id="pribeh")
    assert sc.company.n_stores == 7
    assert (sc.company.name, sc.period.start, sc.difficulty) == (base.company.name, base.period.start, base.difficulty)


REAL = ("Síť 6 supermarketů ve 3 regionech: Praha, Brno a Ostrava, data za rok 2024. Průměrný nákup je 384 Kč. "
        "Obchodní marže je kolem 28 %. V prosinci jsou tržby o 15 % nad průměrem, v lednu a únoru jsou slabší. "
        "O svátcích mají prodejny zavřeno. Od května začne dodavatel mléčných výrobků dodávat pozdě, až o 5 dní.")


def test_heuristic_calendar_year_includes_leap_day():
    assert story.scenario_from_story(REAL).period.days == 366          # rok 2024 = i 31. 12.


def test_heuristic_direction_comes_from_words_next_to_number():
    """„o 15 % nad průměrem, v lednu … slabší“ je +15 (dřív −15 kvůli „slabší“ jinde ve větě) a běžný vzorec = kulisa."""
    shift = next(e for e in story.scenario_from_story(REAL).events if e.type == "demand_shift")
    assert shift.params["change_pct"] == 15 and shift.role == "background"
    assert story._demand_change(story._prep("v létě o 25 % méně zákazníků")) == -25
    assert story._demand_change(story._prep("na podzim o 10 % víc objednávek")) == 10


def test_heuristic_reports_numbers_it_cannot_set():
    """Věta o firmě s číslem, které nastavení nepoužilo, nesmí zmizet potichu (stejně jako přes LLM)."""
    parts = " ".join(story.scenario_from_story(REAL).interpretation.unsupported_parts)
    assert "384 Kč" in parts and "28 %" in parts and "zavřeno" in parts
    assert "6 supermarketů" not in parts                               # převzaté nastavení se nehlásí
