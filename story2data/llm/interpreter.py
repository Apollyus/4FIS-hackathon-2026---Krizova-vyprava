"""Text příběhu -> Scenario.  Vlastník: Michal.  MUST.

Prompt dostane: katalog mechanik (scenario.EVENT_PARAMS + popisy), Baseline.summary_for_llm()
(jací dodavatelé/regiony existují a co dodávají), JSON schema Scenario.
Pravidla:
  - LLM smí použít jen typy z SUPPORTED_EVENT_TYPES a jen existující ID.
  - Co nejde namapovat -> interpretation.unsupported_parts, status "partial"/"unsupported". NIKDY netiše přeložit na něco jiného.
  - Data převést na start_day offsety. Zachovat source_text.
  - Výstup vždy validovat Scenario.model_validate; při chybě 1 retry s chybovou hláškou, pak výjimka.
Fallback: když LLM není k dispozici, nabídnout nejbližší vzorový scénář z contracts/examples.

Návrh: LLM nevyplňuje celý Scenario (seed, company, scale… nejsou jeho věc), ale jen kompaktní
výstup `_OUTPUT_SCHEMA` (události + interpretace). Scénář pak složíme z `base` + tohoto výstupu,
zkontrolujeme ID proti baseline a validujeme přes Scenario.model_validate.
"""
from __future__ import annotations

import json
import unicodedata
from datetime import timedelta

from story2data.config import EXAMPLES_DIR
from story2data.data.baseline import summary_for_llm
from story2data.llm.client import LLMUnavailable, complete_json
from story2data.scenario import EVENT_BOUNDS, EVENT_OPTIONAL_PARAMS, EVENT_PARAMS, SUPPORTED_EVENT_TYPES, Scenario
from story2data.types import Baseline


class InterpretError(ValueError):
    """LLM odpovědělo, ale ani po opravě nevznikl platný scénář."""


_NUM_OR_NULL = {"type": ["number", "null"]}
_STR_OR_NULL = {"type": ["string", "null"]}
# strict structured output: všechna pole povinná, additionalProperties false, nepoužité parametry = null
_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "events": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "type": {"type": "string", "enum": list(SUPPORTED_EVENT_TYPES)},
                "role": {"type": "string", "enum": ["cause", "decoy", "background"]},
                "start_day": {"type": "integer"},
                "ramp_days": {"type": "integer"},
                "duration_days": {"type": ["integer", "null"]},
                "params": {
                    "type": "object",
                    "properties": {"supplier_id": _STR_OR_NULL, "max_delay_days": _NUM_OR_NULL,
                                   "region_id": _STR_OR_NULL, "price_cut_pct": _NUM_OR_NULL,
                                   "traffic_uplift_pct": _NUM_OR_NULL, "change_pct": _NUM_OR_NULL,
                                   "category_id": _STR_OR_NULL},
                    "required": ["supplier_id", "max_delay_days", "region_id", "price_cut_pct",
                                 "traffic_uplift_pct", "change_pct", "category_id"],
                    "additionalProperties": False,
                },
            },
            "required": ["type", "role", "start_day", "ramp_days", "duration_days", "params"],
            "additionalProperties": False,
        }},
        "status": {"type": "string", "enum": ["supported", "partial", "unsupported"]},
        "notes": {"type": "array", "items": {"type": "string"}},
        "unsupported_parts": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["events", "status", "notes", "unsupported_parts"],
    "additionalProperties": False,
}

_CATALOG = """\
- supplier_delay: dodavatel začne dodávat pozdě. params: supplier_id (SUPxx), max_delay_days (1 až 10).
  Zpoždění naběhne lineárně za ramp_days.
- competitor_price_war: konkurence v jednom regionu zlevní. params: region_id (REGx), price_cut_pct (3 až 30).
  Zasáhne hlavně cenově citlivé kategorie.
- marketing_campaign: naše marketingová kampaň krátkodobě zvedne návštěvnost.
  params: traffic_uplift_pct (2 až 25), region_id (REGx, nebo null = celá síť). Typicky role "decoy".
- demand_shift: OBECNÝ posun poptávky o change_pct % (−90 až +900) v časovém okně. Použij na sezónnost
  („v létě o 25 % méně“ = −25 na červenec–srpen), svátky a akce („Black Friday 5× víc objednávek“ = +400
  na ten den), počasí, módní vlnu, pandemii, otevření/zavření konkurence bez cen… params: change_pct,
  region_id (REGx nebo null = celá síť), category_id (CATxx nebo null = všechny kategorie). Bez kategorie
  mění návštěvnost, s kategorií jen nákupy té kategorie.
- price_change: změna NAŠÍ prodejní ceny o change_pct % (−70 až +100; sleva záporně, zdražení kladně).
  Výprodej, akční sleva, Black Friday sleva, zdražení kvůli inflaci. params: change_pct, region_id, category_id
  (null = vše). Poptávka sama zareaguje podle cenové citlivosti kategorie – NEpřidávej k tomu demand_shift,
  pokud text neříká, že poptávka vzrostla víc než jen kvůli ceně.

Jedna věta může dát víc událostí („Black Friday: 5× víc objednávek, sleva 20 %“ = demand_shift +400 a
price_change −20, oba se stejným dnem a duration_days 1)."""

_RULES = """\
Pravidla:
1. Použij JEN typy událostí z katalogu a JEN ID, která existují ve firmě níže. Nevymýšlej ID.
   Když text popisuje dodavatele slovy („dodavatel mléka“), najdi SUP podle kategorie, kterou dodává;
   když tomu odpovídá víc dodavatelů, vyber prvního a napiš to do notes.
2. Jevy, které se projeví jen jako víc/méně poptávky (sezóna, počasí, svátek, akce), převeď na demand_shift.
   Co ale potřebuje data, která simulace nemá (vratky zboží, předplatné, dopravci a doručení, rušení
   objednávek, krádeže, stávky, nemoc personálu, platby), NEPŘEKLÁDEJ na podobnou mechaniku. Dej to do
   unsupported_parts jako krátkou citaci z textu. Popis velikosti firmy, období a chyb v datech
   (duplicity, chybějící hodnoty, překlepy) NENÍ nepodporovaný – zpracuje ho jiný krok, jen ho přeskoč.
   status: "supported" = vše pokryto; "partial" = část pokryta, část v unsupported_parts;
   "unsupported" = nic z příběhu nejde namapovat (events = []).
3. Čas: start_day je počet dní od začátku období (den 0 = {start}). Období má {days} dní, start_day < {days}.
   Měsíce převeď na offset (např. „od března“ = první den března). „Postupně“, „čím dál víc“ = ramp_days 14 až 21,
   náhlá změna = ramp_days 0 až 3. duration_days = null, když událost trvá do konce období.
4. role: "cause" = skutečná příčina příběhu (mimořádná událost, kterou má analytik najít);
   "decoy" = falešná stopa, která jen probíhá současně („zároveň běží kampaň“, „mezitím“);
   "background" = běžný opakovaný vzorec, se kterým firma počítá (sezónnost, pravidelné svátky, víkendy).
   Když text popisuje jen „jak firma funguje“ bez jedné mimořádné události, dej všem role "background"
   kromě nejvýraznější jednorázové události (ta je "cause").
5. Parametry, které daný typ nepoužívá, nastav na null. Chybí-li v textu velikost, zvol rozumnou
   střední hodnotu a napiš ji do notes.
6. notes: krátké česky psané poznámky k rozhodnutím (např. „‚od jara‘ převedeno na 1. 3.“). Čte je
   uživatel: žádné technické názvy (demand_shift, category_id, role cause, den 330), ale „posun poptávky“,
   „změna naší ceny“, „celá síť“, „všechny kategorie“, „příčina“, „kulisa“, „27. 11.“. Nepiš o velikosti
   firmy, období ani chybách v datech a nepiš, co „zpracuje jiný krok“."""


def _example_block() -> str:
    """Vzorové scénáře jako ukázky text -> události (krátce, bez company/seed)."""
    out = []
    for path in sorted(EXAMPLES_DIR.glob("*.json")):
        sc = Scenario.load(str(path))
        events = [e.model_dump(exclude={"event_id"}) for e in sc.events]
        out.append(f"Text: {sc.interpretation.source_text}\nUdálosti: {json.dumps(events, ensure_ascii=False)}")
    return "\n\n".join(out)


def build_system_prompt(baseline: Baseline, base: Scenario) -> str:
    p = base.period
    return "\n\n".join([
        "Převádíš český příběh o firmě na parametry simulace. Simulace je síť prodejen; e-shop ber jako "
        "síť s jednou „prodejnou“ na region: objednávky = nákupy (účtenky), zákazníci = zákazníci. "
        "Odpovídáš JSONem podle schématu.",
        f"Katalog podporovaných událostí (nic jiného neexistuje):\n{_CATALOG}",
        _RULES.format(start=p.start.isoformat(), days=p.days),
        f"Období: {p.start.isoformat()} až {(p.start + timedelta(days=p.days - 1)).isoformat()} ({p.days} dní).",
        f"Firma:\n{summary_for_llm(baseline)}",
        f"Ukázky (start 2026-01-01, 180 dní):\n{_example_block()}",
    ])


# ---------------------------------------------------------------- složení a kontrola výstupu
def _assemble(out: dict, text: str, baseline: Baseline, base: Scenario) -> Scenario:
    """Výstup LLM + base -> Scenario. Vyhodí ValueError s popisem, co je špatně (jde do retry)."""
    suppliers = set(baseline.suppliers["supplier_id"])
    regions = set(baseline.regions["region_id"])
    categories = set(baseline.categories["category_id"])
    events, errors = [], []
    for i, ev in enumerate(out.get("events", [])):
        typ = ev.get("type")
        if typ not in EVENT_PARAMS:
            errors.append(f"událost {i + 1}: neznámý typ {typ!r}")
            continue
        raw = ev.get("params") or {}
        optional = EVENT_OPTIONAL_PARAMS.get(typ, ())
        params = {k: raw.get(k) for k in (*EVENT_PARAMS[typ], *optional)}
        for k, v in params.items():
            if v is None and k not in optional:
                errors.append(f"událost {i + 1} ({typ}): chybí parametr {k}")
        for k, v in params.items():               # síla do mezí katalogu (ořez, ne chyba)
            lo_hi = EVENT_BOUNDS.get(f"{typ}.{k}") or EVENT_BOUNDS.get(k)
            if lo_hi and isinstance(v, (int, float)):
                params[k] = min(lo_hi[1], max(lo_hi[0], v))
        if typ == "supplier_delay" and params.get("supplier_id") not in suppliers:
            errors.append(f"událost {i + 1}: dodavatel {params.get('supplier_id')!r} neexistuje "
                          f"(platné: {', '.join(sorted(suppliers))})")
        if params.get("category_id") is not None and params["category_id"] not in categories:
            errors.append(f"událost {i + 1}: kategorie {params['category_id']!r} neexistuje "
                          f"(platné: {', '.join(sorted(categories))})")
        if params.get("region_id") is not None and params["region_id"] not in regions:
            errors.append(f"událost {i + 1}: region {params['region_id']!r} neexistuje "
                          f"(platné: {', '.join(sorted(regions))})")
        events.append({"event_id": f"E{len(events) + 1}", "type": typ, "role": ev.get("role", "cause"),
                       "start_day": ev.get("start_day"), "ramp_days": ev.get("ramp_days", 0),
                       "duration_days": ev.get("duration_days"), "params": params})
    if errors:
        raise ValueError("; ".join(errors))

    status = out.get("status", "supported")
    unsupported = [str(x) for x in out.get("unsupported_parts", [])]
    if not events and (unsupported or status == "unsupported"):
        status = "unsupported"                       # příběh něco chtěl, ale nic z toho simulace neumí
    elif not events:
        # „nic mimořádného se nestalo“ = platný klidný svět (kontrola, že analýza nehlásí falešný poplach)
        out = {**out, "notes": [*out.get("notes", []), "Žádná událost: vznikne klidný svět bez zásahů."]}
    elif unsupported and status == "supported":
        status = "partial"                           # nikdy netvrdit „vše pokryto“, když něco chybí

    data = base.model_dump(mode="json")
    data["events"] = events
    data["interpretation"] = {"status": status, "source_text": text,
                              "notes": [str(x) for x in out.get("notes", [])],
                              "unsupported_parts": unsupported}
    return Scenario.model_validate(data)            # validace typů, parametrů a období (pydantic)


def interpret(text: str, baseline: Baseline, base: Scenario | None = None) -> Scenario:
    """`base` = výchozí nastavení firmy/období (z UI); LLM doplní hlavně events a případně company/period."""
    base = base or Scenario(scenario_id="pribeh")
    system = build_system_prompt(baseline, base)
    user = f"Příběh:\n{text.strip()}"
    try:
        out = complete_json(system, user, _OUTPUT_SCHEMA)
        try:
            return _assemble(out, text, baseline, base)
        except ValueError as e:                      # 1 retry s chybovou hláškou
            retry_user = (f"{user}\n\nTvoje předchozí odpověď:\n{json.dumps(out, ensure_ascii=False)}\n\n"
                          f"Byla neplatná: {e}\nOprav ji podle pravidel.")
            out = complete_json(system, retry_user, _OUTPUT_SCHEMA)
            try:
                return _assemble(out, text, baseline, base)
            except ValueError as e2:
                raise InterpretError(f"LLM ani po opravě nevrátilo platný scénář: {e2}") from e2
    except LLMUnavailable as e:
        return fallback_example(text, base, reason=str(e))


# ---------------------------------------------------------------- fallback bez LLM
def _norm(s: str) -> str:
    """Malá písmena bez diakritiky – ať „zpoždění“ i „zpozdeni“ najdou totéž."""
    return "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))


_KEYWORDS = {
    "supplier_delay": ["dodavatel", "dodav", "zpozd", "pozde", "logistik", "zasob", "vypadek", "chybi zbozi"],
    "competitor_price_war": ["konkurenc", "cenov", "zlevn", "slev", "levnej", "diskont", "cenova valka"],
}


def fallback_example(text: str, base: Scenario | None = None, reason: str = "") -> Scenario:
    """Nejbližší vzor z contracts/examples podle klíčových slov. Status vždy "partial":
    vzor příběh jen přibližuje, uživatel to v UI musí vidět."""
    t = _norm(text)
    hit = {k: any(w in t for w in words) for k, words in _KEYWORDS.items()}
    if hit["supplier_delay"] and hit["competitor_price_war"]:
        name = "combo"
    elif hit["supplier_delay"]:
        name = "supplier_delay"
    elif hit["competitor_price_war"]:
        name = "price_war"
    else:
        name = "no_event"
    sc = Scenario.load(str(EXAMPLES_DIR / f"{name}.json"))
    notes = [f"LLM není k dispozici ({reason}). Použit nejbližší vzorový scénář „{name}“." if reason
             else f"Použit nejbližší vzorový scénář „{name}“."]
    if base is not None:
        # firma a období z UI; události vzoru musí do období zapadnout a odkazovat na existující ID
        sc = sc.model_copy(update={"scenario_id": base.scenario_id, "seed": base.seed, "period": base.period,
                                   "company": base.company, "scale": base.scale, "difficulty": base.difficulty})
        dropped = [e for e in sc.events if e.start_day >= base.period.days]
        if dropped:
            notes.append(f"Vynechány události vzoru, které začínají po konci období: {len(dropped)}.")
        from story2data.data.baseline import build_baseline
        b = build_baseline(sc)
        suppliers, regions = list(b.suppliers["supplier_id"]), list(b.regions["region_id"])
        events = []
        for e in (e for e in sc.events if e.start_day < base.period.days):
            p = dict(e.params)
            if "supplier_id" in p and p["supplier_id"] not in suppliers:
                notes.append(f"Dodavatel {p['supplier_id']} ze vzoru ve firmě není, použit {suppliers[0]}.")
                p["supplier_id"] = suppliers[0]
            if p.get("region_id") is not None and p["region_id"] not in regions:
                notes.append(f"Region {p['region_id']} ze vzoru ve firmě není, použit {regions[-1]}.")
                p["region_id"] = regions[-1]
            events.append(e.model_copy(update={"params": p}))
        sc.events = events
    sc.interpretation = sc.interpretation.model_copy(update={
        "status": "partial", "source_text": text, "notes": notes, "unsupported_parts": []})
    return Scenario.model_validate(sc.model_dump(mode="json"))
