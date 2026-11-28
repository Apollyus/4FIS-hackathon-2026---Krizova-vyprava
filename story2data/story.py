"""Pár vět -> celý dataset.  Vlastník: Vojta (orchestrace nad interpretem a pipeline).

    generate("Síť 20 prodejen v 5 regionech, data za rok 2025. Od května začne dodavatel mléčných
              výrobků postupně dodávat pozdě, až o 8 dní. Zároveň běží reklamní kampaň.")

Kroky:
  1. setup   – z textu nastavení firmy a období (počty prodejen/regionů/dodavatelů…, období, obtížnost, seed)
  2. baseline – firma podle setupu (ID dodavatelů a regionů závisí na velikosti firmy, proto až teď)
  3. události – Michalův llm.interpreter.interpret(text, baseline, base)
  4. pipeline.run(scenario) -> dataset, ground truth, kontroly

S LLM: krok 1 jde přes structured output, krok 3 přes interpreter.
Bez LLM (není klíč / LLM_PROVIDER=none / výpadek): oba kroky dělá heuristika níže (čísla, klíčová
slova, měsíce, města, kategorie). Výsledek má vždy status "partial" a poznámku, že šlo o heuristiku –
uživatel to v UI vidí. Nic se netiše nepřekládá: nepodporované věty jdou do unsupported_parts.
"""
from __future__ import annotations

import calendar
import json
import re
import unicodedata
from datetime import date

from story2data.data.baseline import _TRADE, build_baseline
from story2data.llm.client import LLMUnavailable, complete_json
from story2data.scenario import EVENT_BOUNDS, Company, DataIssues, Scenario
from story2data.types import Baseline, RunResult

# Meze = meze v scenario.Company / Period (přetečení se ořízne, ne odmítne).
_BOUNDS = {"n_regions": (1, 8), "n_stores": (2, 60), "n_suppliers": (2, 30), "n_categories": (3, 20),
           "n_products": (20, 1000), "n_customers": (100, 200_000), "period_days": (28, 730)}

# ======================================================================================= helpers
def _norm(s: str) -> str:
    """Malá písmena bez diakritiky."""
    return "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))


def _clamp(key: str, v: int | None) -> int | None:
    if v is None:
        return None
    lo, hi = _BOUNDS[key]
    return int(min(hi, max(lo, v)))


_WORD_NUMS = {"jeden": 1, "jedna": 1, "dva": 2, "dve": 2, "tri": 3, "ctyri": 4, "pet": 5, "sest": 6,
              "sedm": 7, "osm": 8, "devet": 9, "deset": 10, "dvanact": 12, "patnact": 15, "dvacet": 20,
              "tricet": 30, "ctyricet": 40, "padesat": 50, "sto": 100}


def _prep(text: str) -> str:
    """Normalizace pro regexy: bez diakritiky, slovní čísla -> číslice, '6 000' -> '6000'."""
    t = re.sub(r"[\u2010\u2011\u2012\u2013\u2014\u2212]", "-", _norm(text))   # různé pomlčky -> "-"
    t = re.sub(r"(?<=\d)[  ](?=\d{3}\b)", "", t)
    return re.sub(r"\b(" + "|".join(_WORD_NUMS) + r")\b", lambda m: str(_WORD_NUMS[m.group(1)]), t)


def _sentences(text: str) -> list[str]:
    # tečka za číslem před dalším číslem je datum („27. 11.“), ne konec věty
    return [s.strip() for s in re.split(r"(?<=;)\s*|(?<=[.!?])\s+(?=[^\d\s])|\n+", text) if s and s.strip()]


def _clauses(text: str) -> list[str]:
    """Věty dál rozdělené na části „…, a pak …“ – jedna část = nejvýš jedna událost v čase."""
    out = []
    for sent in _sentences(text):
        out += [c.strip(" ,") for c in re.split(r",?\s+(?:a\s+)?(?:pak|potom|později|následně|zatímco|načež)\s+", sent) if c.strip(" ,")]
    return out


# Klíčová slova (normalizovaná, bez diakritiky; hledá se jako začátek slova)
_KW = {
    "supplier_delay": ["dodavatel", "dodav", "zpozd", "pozde", "logistik", "nedoraz", "nedodav", "nestih"],
    "competitor_price_war": ["konkurenc", "zlevn", "cenov", "diskont", "podsek", "levnejs"],
    "marketing_campaign": ["kampan", "reklam", "marketing", "letak", "propagac"],
    "demand_shift": ["black friday", "cyber monday", "vanoc", "velikonoc", "svatk", "sezon", "slabsi", "silnejsi",
                     "vic objednav", "mene objednav", "vic zakazn", "mene zakazn", "narust", "propad", "pokles poptav",
                     "pocasi", "vedr", "mraz", "horko", "pandem", "covid", "moda", "trend", "viral"],
    "price_change": ["slev", "zlevn", "zdraz", "vyprodej", "akcni cen", "akce", "inflac", "nase cen", "cenik"],
    "none": ["nic se nestal", "nic mimoradn", "kontrolni", "bez udalost", "vse normal"],
}
_UNSUPPORTED = ["krad", "kradez", "stavk", "nemoc", "pozar", "povoden", "hacker", "kyber",
                "odchod manazer", "propust", "vyhodil",
                # e-shop a služby, které simulace nemá (vratky, předplatné, doprava, platby)
                "vrac", "vratk", "reklamac", "predplat", "dopravc", "zasilkovn", "ppl", "doruc", "kuryr",
                "zrusen", "storn", "platb", "platebn",
                # zavřené prodejny simulace neumí (posun poptávky má mez −90 %)
                "zavreno", "zavrene"]
# věty, které popisují firmu, období nebo chyby v datech – nejsou to události ani „nepodporované“
_SETUP_STEMS = ["firma", "firm", "sit ", "retez", "e-shop", "eshop", "obchod", "prodej", "poboc", "region",
                "zakazn", "produkt", "polozek", "sortiment", "dodavatel", "kategori", "obdobi", "data za",
                "rok ", "mesic", "tyd", "objednav", "obtizn", "seed", "duplic", "preklep", "chybejic",
                "prazdn", "chybi mest", "nevyplnen", "spinav"]
_EVENT_KINDS = ("supplier_delay", "competitor_price_war", "marketing_campaign", "demand_shift", "price_change")

_MONTHS = [("ledn", 1), ("unor", 2), ("brez", 3), ("dub", 4), ("kvet", 5), ("cervenec", 7), ("cervenc", 7), ("cerven", 6),
           ("cervn", 6), ("srp", 8), ("zari", 9), ("rij", 10), ("listopad", 11), ("prosin", 12)]

# synonyma kategorií (stemy) – klíč = normalizovaný název kategorie z baseline
_CAT_SYNONYMS = {
    "pecivo": ["peciv", "pekar", "chleb", "rohlik", "housk"],
    "mlecne": ["mlec", "mlek", "jogurt", "syr", "masl", "tvaroh"],
    "napoje": ["napoj", "piti", "limonad", "pivo", "minerak", "dzus"],
    "ovoce a zelenina": ["ovoc", "zelenin", "brambor", "banan"],
    "maso": ["maso", "masn", "uzenin", "kure", "vepr"],
    "drogerie": ["droger", "cistic", "pracich", "hygien"],
    "trvanlive": ["trvanliv", "testovin", "ryz", "mouk"],
    "mrazene": ["mrazen", "zmrzlin"],
    "sladkosti": ["sladkost", "cokolad", "susenk", "bonbon"],
    "slane snacky": ["snack", "chips", "slane"],
    "lahudky": ["lahud", "salat", "pomazank"],
    "kava a caj": ["kav", "caj"],
    "detske zbozi": ["detsk", "plen"],
    "zvirata": ["zvir", "psi ", "kock", "granul"],
    "alkohol": ["alkohol", "vino", "lihovin"],
}


def _has(t: str, stems: list[str]) -> bool:
    return any(re.search(r"\b" + re.escape(s), t) for s in stems)


def _num(pattern: str, t: str) -> int | None:
    m = re.search(pattern, t)
    return int(m.group(1)) if m else None


# ======================================================================================= 1. setup
_SETUP_SCHEMA = {
    "type": "object",
    "properties": {
        **{k: {"type": ["integer", "null"]} for k in
           ("n_regions", "n_stores", "n_suppliers", "n_categories", "n_products", "n_customers", "period_days", "seed")},
        # texty bez null: "" = text neuvádí (_from_llm převede na None). Anthropic structured output
        # povoluje nejvýš 16 parametrů s union typem (["x", "null"] nebo anyOf); nad limitem vrátí 400
        # a příběh by potichu spadl na heuristiku. Hlídá tests/test_llm.py::test_llm_schemas_union_limit.
        "company_name": {"type": "string"},
        "period_start": {"type": "string", "description": "YYYY-MM-DD, nebo \"\""},
        "difficulty": {"type": "string", "enum": ["", "easy", "medium", "hard"]},
        # kontext firmy z příběhu (None = text ho neuvádí, doplní se výchozí číselníky)
        "regions": {"anyOf": [{"type": "array", "items": {
            "type": "object",
            "properties": {"name": {"type": "string"}, "store_cities": {"type": "array", "items": {"type": "string"}}},
            "required": ["name", "store_cities"], "additionalProperties": False}}, {"type": "null"}]},
        "categories": {"anyOf": [{"type": "array", "items": {"type": "string"}}, {"type": "null"}]},
        "suppliers": {"anyOf": [{"type": "array", "items": {
            "type": "object",
            "properties": {"name": {"type": "string"}, "categories": {"type": "array", "items": {"type": "string"}}},
            "required": ["name", "categories"], "additionalProperties": False}}, {"type": "null"}]},
        "unsupported": {"type": "array", "items": {"type": "string"}},
        **{k: {"type": ["number", "null"]} for k in ("duplicate_customers_pct", "missing_values_pct", "typos_pct")},
        "notes": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["n_regions", "n_stores", "n_suppliers", "n_categories", "n_products", "n_customers",
                 "period_days", "seed", "company_name", "period_start", "difficulty",
                 "regions", "categories", "suppliers", "unsupported",
                 "duplicate_customers_pct", "missing_values_pct", "typos_pct", "notes"],
    "additionalProperties": False,
}

_SETUP_SYSTEM = """\
Z českého popisu firmy (síť prodejen, e-shop, jakýkoli obchod) vytáhni JEN nastavení simulace
(velikost firmy, období, obtížnost, chyby v datech). Události příběhu (zpoždění, cenová válka, kampaň, sezóna,
Black Friday, slevy…) IGNORUJ – zpracuje je jiný krok.
V notes o událostech NIC nepiš (ani že je ignoruješ). Co v textu není, nastav na null, u company_name,
period_start a difficulty na prázdný řetězec "" (doplní se výchozí hodnoty). Nevymýšlej čísla.
Simulace je síť prodejen: e-shop = 1 výdejní místo na region; když text regiony ani prodejny neuvádí,
nastav e-shopu n_regions = 4 a n_stores = 4.
- Období musí pokrýt všechny termíny, které text zmiňuje (měsíce, svátky, Black Friday, Vánoce, konkrétní data):
  bez uvedeného roku a délky nastav period_days = 365 (period_start nech null). Rok uvedený v textu -> ten rok.
Přibližná čísla („~2 000“, „asi 40“) ber jako přesná.
- n_regions 1–8, n_stores 2–60, n_suppliers 2–30, n_categories 3–20, n_products 20–1000, n_customers 100–200000
- period_start = začátek sledovaného období (např. „data za rok 2025“ -> 2025-01-01). NE začátek události.
- period_days 28–730 („půl roku“ = 182, „rok“ = 365; konkrétní kalendářní rok = jeho počet dní, „rok 2024“ = 366)
- difficulty: easy („jednoduché“, „pro začátečníky“), hard („těžké“, „zákeřné“), jinak ""
- regions: jen když text jmenuje místa. Jeden záznam na region: name = název regionu (když text region
  nejmenuje, použij region z číselníku níže, kam město patří, např. Brno -> „Jižní Morava“; neznámé město
  = samo sobě regionem), store_cities = město každé prodejny, kterou text v regionu výslovně uvádí
  („dvě prodejny v Brně“ -> ["Brno", "Brno"]). Jinak null.
- categories: jen když text jmenuje sortiment; názvy VÝHRADNĚ z katalogu kategorií níže. Jinak null.
- suppliers: jen dodavatelé, které text jmenuje (název přesně jako v textu). categories = co podle textu
  dodává (z katalogu kategorií, nejvýš 2; když to z názvu či textu jasně plyne, např. „Mlékárna X“ -> Mléčné).
  Kategorie dodavatelů zahrň i do categories. Jinak null.
- Počty musí sedět s kontextem: n_regions >= počet regions, n_stores >= součet store_cities, n_suppliers >=
  počet suppliers, n_categories >= počet categories. Uvádí-li text počet, ten má přednost.
- unsupported: krátké citace částí popisu firmy, které simulace neumí (sortiment mimo katalog…); jinak [].
- chyby v datech (jen když je text zmiňuje, jinak null): duplicate_customers_pct 0–20 (duplicitní zákazníci),
  missing_values_pct 0–30 (chybějící/prázdné hodnoty, např. město), typos_pct 0–30 (překlepy v textech, e-mailech,
  názvech). Bez čísla v textu zvol 3.
- notes: krátké poznámky česky k tomu, co jsi převedl nebo nastavil (např. „Brno zařazeno do regionu Jižní Morava“),
  bez technických názvů polí. Nepiš o událostech ani o tom, co přeskakuješ.

Číselník regionů (region: města): {regions}
Katalog kategorií: {categories}"""


_EMPTY_IS_NONE = ("company_name", "period_start", "difficulty")


def _from_llm(setup: dict) -> dict:
    """Odpověď LLM -> stejný tvar jako z heuristiky: "" u textových polí = text neuvádí = None."""
    return {**setup, **{k: None for k in _EMPTY_IS_NONE if setup.get(k) == ""}}


def _setup_system() -> str:
    from story2data.data.baseline import _CATEGORIES, _REGIONS
    regions = "; ".join(f"{name}: {', '.join(cities)}" for name, cities in _REGIONS)
    return _SETUP_SYSTEM.format(regions=regions, categories=", ".join(c[0] for c in _CATEGORIES))


def _cities_heuristic(t: str) -> list[dict] | None:
    """Známá města z (normalizovaného) textu -> regiony s jednou prodejnou na zmíněné město.
    Město se pozná celým názvem („Brno“) nebo skloněné po předložce („v Brně“, „do Plzně“)."""
    from story2data.data.baseline import _REGIONS
    found: list[tuple[int, int, str]] = []                 # (pozice v textu, index regionu, město)
    for ri, (_, cities) in enumerate(_REGIONS):
        for city in cities:
            tok = _norm(city)
            stem = "praz" if tok == "praha" else tok[:max(3, len(tok) - 2)] if len(tok) > 5 else tok[:3]
            m = re.search(r"\b" + re.escape(tok) + r"\b", t) or re.search(r"\b(?:v|ve|z|ze|do|u|na)\s+" + re.escape(stem), t)
            if m:
                # „2 prodejny v brne“, „2 v brne“ (po _prep jsou slovní čísla číslicemi): počet prodejen ve městě
                n = re.search(r"\b(\d{1,2})\s+(?:prodej\w*\s+|poboc\w*\s+|obchod\w*\s+)?(?:v|ve|na)\s+" + re.escape(stem), t)
                count = min(int(n.group(1)), 60) if n else 1
                found += [(m.start(), ri, city)] * max(count, 1)
    if not found:
        return None
    regions: dict[int, dict] = {}
    for _, ri, city in sorted(found):
        regions.setdefault(ri, {"name": _REGIONS[ri][0], "store_cities": []})["store_cities"].append(city)
    return list(regions.values())


def _setup_heuristic(text: str) -> dict:
    """Nastavení firmy z textu bez LLM. Bere jen věty, které nepopisují událost."""
    setup_sents = [s for s in _sentences(text)
                   if not any(_has(_prep(s), _KW[k]) for k in _EVENT_KINDS)]
    t_setup = " ".join(_prep(s) for s in setup_sents)
    t_all = _prep(text)
    out: dict = {k: None for k in _SETUP_SCHEMA["required"]}
    out["notes"] = []
    # počty klidně i z vět s událostí ("20 prodejen" se nikde jinde neplete)
    out["n_stores"] = _num(r"(\d+)\s*(?:prodej|poboc|pobock|obchod|filial|supermarket|market)", t_all)
    out["n_regions"] = _num(r"(\d+)\s*(?:region|kraj|oblast)", t_all)
    out["n_suppliers"] = _num(r"(\d+)\s*dodavatel", t_all)
    out["n_categories"] = _num(r"(\d+)\s*kategori", t_all)
    out["n_products"] = _num(r"(\d+)\s*(?:produkt|polozek|polozk|sku|druh)", t_all)
    m = re.search(r"(\d+)\s*(tisic|tis\.?)?\s*(?:zakazn|klient|stalych)", t_all)
    if m:
        out["n_customers"] = int(m.group(1)) * (1000 if m.group(2) else 1)
    # obrácené pořadí „Zákazníci (~2 000)“, „Produkty: asi 40“
    _after = r"\w*\s*[(:\-–]?\s*(?:~|cca\.?|asi|zhruba|priblizne)?\s*(\d+)"
    for key, stem in (("n_customers", r"(?:zakazn|klient)"), ("n_products", r"(?:produkt|polozk)"),
                      ("n_stores", r"(?:prodejn|poboc)"), ("n_regions", r"region"), ("n_suppliers", r"dodavatel")):
        if out[key] is None:
            out[key] = _num(r"\b" + stem + _after, t_all)
    if out["n_stores"] is None and _has(t_all, ["e-shop", "eshop", "internetov"]):
        out["n_stores"] = out["n_regions"] or 4         # e-shop = 1 „prodejna“ na region
        out["notes"].append("E-shop: simulován jako 1 výdejní místo na region.")
    # chyby v datech
    if _has(t_all, ["duplic"]):
        out["duplicate_customers_pct"] = _num(r"(\d+)\s*%[^.;]{0,30}duplic", t_all) or 3
    if _has(t_all, ["chybejic", "chybi mest", "prazdn", "nevyplnen"]):
        out["missing_values_pct"] = 5
    if _has(t_all, ["preklep"]):
        out["typos_pct"] = 3
    seed = _num(r"\bseed\D{0,3}(\d+)", t_all)
    out["seed"] = seed
    # období jen z vět bez událostí (jinak "10 týdnů cenové války" = délka období)
    if re.search(r"\b(pul ?roku|pulrok)", t_setup):
        out["period_days"] = 182
    elif (n := _num(r"(\d+)\s*rok", t_setup)) and n <= 2:
        out["period_days"] = 365 * n
    elif re.search(r"\b(cely rok|za rok|jeden rok|rocni|na rok|rok 20\d\d)\b", t_setup):
        out["period_days"] = 365
    elif n := _num(r"(\d+)\s*mesic", t_setup):
        out["period_days"] = round(n * 30.4)
    elif n := _num(r"(\d+)\s*tyd", t_setup):
        out["period_days"] = 7 * n
    elif n := _num(r"(\d+)\s*(?:dni|dnu)\b", t_setup):
        out["period_days"] = n
    if y := _num(r"\b(20[1-3]\d)\b", t_setup):          # rok, ne „~2 000 zákazníků“
        out["period_start"] = f"{y}-01-01"
        if out["period_days"] == 365 and calendar.isleap(y):   # „data za rok 2024“ = celý rok i s 31. 12.
            out["period_days"] = 366
    # text mluví o konkrétních dnech/měsících napříč rokem (Black Friday, léto, Vánoce) -> celý rok dat
    months = {m for stem, m in _MONTHS if re.search(r"\b" + stem, t_all)}
    if out["period_days"] is None and (len(months) >= 2 or _has(t_all, ["black friday", "vanoc", "cyber monday"])
                                       or re.search(r"\b\d{1,2}\.\s*\d{1,2}\.", t_all)):
        out["period_days"] = 365
        out["notes"].append("Text zmiňuje termíny napříč rokem – období nastaveno na celý rok.")
    if _has(t_all, ["lehk", "snadn", "jednoduch", "pro zacatecnik"]):
        out["difficulty"] = "easy"
    elif _has(t_all, ["tezk", "obtizn", "slozit", "zakern", "hardcore"]):
        out["difficulty"] = "hard"
    out["regions"] = _cities_heuristic(t_setup)
    if out["regions"]:
        out["notes"].append("Města z textu: " + ", ".join(f"{c} ({r['name']})" for r in out["regions"] for c in r["store_cities"]))
    nm = re.search(r"[„\"']([^“\"']{2,40})[“\"']", text) or re.search(
        r"\b(?:[Ff]irma|[Řř]etězec|[Ss]íť)\s+([A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ][\w\-]+(?:\s+(?:s\.r\.o\.|a\.s\.|[A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ][\w\-]+))*)", text)
    if nm:
        out["company_name"] = nm.group(1).strip()
    return out


def _merge_regions(old: list[dict] | None, new: list[dict]) -> list[dict]:
    """Úprava větou: nové regiony a města přidat ke stávajícím (stejný název regionu = přidat jeho města)."""
    out = [dict(r, store_cities=list(r["store_cities"])) for r in old or []]
    for r in new:
        same = next((x for x in out if _norm(x["name"]) == _norm(r["name"])), None)
        if same:
            same["store_cities"] += r["store_cities"]
        else:
            out.append(r)
    return out


def _apply_setup(setup: dict, base: Scenario, edit: bool = False) -> Scenario:
    """Setup (z LLM nebo heuristiky) -> nový base scénář. Ořízne meze a zajistí, že baseline jde postavit.

    edit=False (nový příběh): města, sortiment a dodavatele určuje JEN tento text; kontext z base
    (předchozí příběh ve formuláři) se nedědí. edit=True (úprava větou): nový kontext se ke stávajícímu přidá.
    Poznámky k rozhodnutím o firmě přidává do setup["notes"].
    """
    notes = setup.setdefault("notes", [])
    setup["unsupported"] = [str(x) for x in setup.get("unsupported") or []]
    # nový příběh: firma jen z textu + výchozí hodnoty (nic z předchozího příběhu ve formuláři);
    # z base zůstává seed, období a obtížnost, pokud je text neurčí
    comp = base.company.model_dump() if edit else Company().model_dump()
    for k in ("n_regions", "n_stores", "n_suppliers", "n_categories", "n_products", "n_customers"):
        if setup.get(k) is not None:
            comp[k] = _clamp(k, int(setup[k]))
    if setup.get("company_name"):
        comp["name"] = str(setup["company_name"])[:60]
    # kontext z příběhu: regiony s městy, sortiment, dodavatelé (prázdné = neuvedeno)
    regions = [{"name": str(r.get("name", "")).strip(), "store_cities": [str(c).strip() for c in r.get("store_cities") or [] if str(c).strip()]}
               for r in setup.get("regions") or [] if str(r.get("name", "")).strip()][:_BOUNDS["n_regions"][1]]
    categories = [str(c).strip() for c in setup.get("categories") or [] if str(c).strip()]
    suppliers = [{"name": str(s.get("name", "")).strip()[:80], "categories": [str(c).strip() for c in s.get("categories") or []][:2]}
                 for s in setup.get("suppliers") or [] if str(s.get("name", "")).strip()][:_BOUNDS["n_suppliers"][1]]
    for s in suppliers:                                  # co dodavatelé dodávají, musí firma prodávat
        categories += [c for c in s["categories"] if c not in categories]
    categories = list(dict.fromkeys(categories))[:_BOUNDS["n_categories"][1]]
    # sortiment mimo katalog simulace neumí: nezahazovat potichu (poznámka + unsupported_parts)
    from story2data.data.baseline import _CATEGORIES
    catalog = {_norm(c[0]) for c in _CATEGORIES}
    unknown = [c for c in categories if _norm(c) not in catalog]
    if unknown:
        categories = [c for c in categories if _norm(c) in catalog]
        for s in suppliers:
            s["categories"] = [c for c in s["categories"] if _norm(c) in catalog]
        notes.append(f"Sortiment mimo katalog simulace vynechán: {', '.join(unknown)}.")
        setup.setdefault("unsupported", []).extend(f"sortiment „{c}“" for c in unknown)
    if regions and edit:
        # „přidej prodejnu v Ostravě“ = celá současná síť (každá prodejna se svým městem) + nové prodejny;
        # jinak by se nová prodejna jen přeznačila na už existující prodejnu ve stejném městě
        current = build_baseline(base)
        by_region = current.stores.groupby("region_id")["city"].apply(list).to_dict()
        network = [{"name": name, "store_cities": list(by_region.get(rid, []))}
                   for rid, name in zip(current.regions["region_id"], current.regions["name"])]
        regions = _merge_regions(network, regions)
        comp["regions"] = regions
        comp["n_regions"] = _clamp("n_regions", len(regions))
        comp["n_stores"] = _clamp("n_stores", sum(len(r["store_cities"]) for r in regions))
    elif regions:
        named = sum(len(r["store_cities"]) for r in regions)
        if setup.get("n_stores") is not None and int(setup["n_stores"]) < named:
            # „dvě prodejny v Brně a jednu v Praze“: číslo patřilo městu, ne celé síti (celek < vyjmenované)
            setup["n_stores"] = None
            comp["n_stores"] = base.company.n_stores if edit else Company().n_stores
        # text vyjmenoval všechny prodejny („jedna v Praze, jedna v Brně“) -> síť jsou jen tato města;
        # jinak je zmíněné město jen část sítě („20 prodejen, jedna z nich v Brně“) a síť se nezmenšuje
        complete = all(r["store_cities"] for r in regions) and setup.get("n_stores") in (None, named)
        comp["regions"] = regions
        if setup.get("n_regions"):
            comp["n_regions"] = max(comp["n_regions"], len(regions))
        elif complete:
            comp["n_regions"] = len(regions)
        else:
            comp["n_regions"] = max(comp["n_regions"], len(regions))
            if comp["n_regions"] > len(regions):
                notes.append(f"Text jmenuje {len(regions)} z {comp['n_regions']} regionů; ostatní doplněny z číselníku.")
        comp["n_stores"] = max(comp["n_stores"], named)
        if setup.get("n_stores") is None and complete:
            comp["n_stores"] = max(2, named)
    if categories:
        if edit:
            categories = list(dict.fromkeys([*(comp.get("categories") or []), *categories]))
        comp["categories"] = categories
        comp["n_categories"] = _clamp("n_categories", max(comp["n_categories"], len(categories)))
    if suppliers:
        if edit:
            known = {_norm(s["name"]) for s in suppliers}
            suppliers = [s for s in comp.get("suppliers") or [] if _norm(s["name"]) not in known] + suppliers
        comp["suppliers"] = suppliers
        comp["n_suppliers"] = _clamp("n_suppliers", max(comp["n_suppliers"], len(suppliers)))
    # soudržnost: aspoň 1 prodejna na region, aspoň 2 produkty na kategorii a 2 dodavatelé na kategorii
    comp["n_stores"] = _clamp("n_stores", max(comp["n_stores"], comp["n_regions"]))
    comp["n_products"] = max(comp["n_products"], 4 * comp["n_categories"])
    comp["n_suppliers"] = max(comp["n_suppliers"], 2)
    # kontext převzatý z base (dřívější text), který s novými počty nesedí, zahodit
    if comp.get("regions") and (len(comp["regions"]) > comp["n_regions"]
                                or sum(len(r["store_cities"]) for r in comp["regions"]) > comp["n_stores"]):
        comp["regions"] = None
        notes.append("Jmenovaná města se do nové velikosti sítě nevejdou; regiony a prodejny jsou z číselníku.")
    if comp.get("categories") and len(comp["categories"]) > comp["n_categories"]:
        comp["categories"] = None
        notes.append("Jmenovaný sortiment se do nového počtu kategorií nevejde; kategorie jsou z katalogu.")
    if comp.get("suppliers") and len(comp["suppliers"]) > comp["n_suppliers"]:
        comp["suppliers"] = None
        notes.append("Jmenovaní dodavatelé se do nového počtu dodavatelů nevejdou; dodavatelé jsou výchozí.")
    data = base.model_dump(mode="json")
    data["company"] = Company(**comp).model_dump(mode="json")
    if setup.get("period_days"):
        data["period"]["days"] = _clamp("period_days", int(setup["period_days"]))
    if setup.get("period_start"):
        try:
            data["period"]["start"] = date.fromisoformat(str(setup["period_start"])).isoformat()
        except ValueError:
            pass
    if setup.get("difficulty") in ("easy", "medium", "hard"):
        data["difficulty"] = setup["difficulty"]
    if setup.get("seed") is not None:
        data["seed"] = int(setup["seed"])
    keys = ("duplicate_customers_pct", "missing_values_pct", "typos_pct")
    if any(setup.get(k) is not None for k in keys):
        cur = (base.data_issues or DataIssues()).model_dump()
        bounds = {k: DataIssues.model_fields[k].metadata for k in keys}
        for k in keys:
            if setup.get(k) is not None:
                hi = next(m.le for m in bounds[k] if hasattr(m, "le"))
                cur[k] = float(min(hi, max(0.0, float(setup[k]))))
        data["data_issues"] = cur if any(cur.values()) else None
    data["events"] = []
    return Scenario.model_validate(data)


# ======================================================================================= 3. události bez LLM
def _month_day(t: str, sc: Scenario) -> int | None:
    """První zmíněný měsíc v textu -> offset od začátku období (v roce období; když už byl, tak další rok)."""
    best = None
    for stem, m in _MONTHS:
        hit = re.search(r"\b" + stem, t)
        if hit and (best is None or hit.start() < best[0]):
            best = (hit.start(), m)
    if best is None:
        for stem, m in (("na jar", 3), ("jaro", 3), ("v lete", 6), ("leto", 6), ("v letn", 6), ("na podzim", 9), ("podzim", 9)):
            if re.search(r"\b" + stem, t):
                best = (0, m)
                break
    if best is None:
        return None
    start = sc.period.start
    d = date(start.year, best[1], 1)
    if d < start:
        d = date(start.year + 1, best[1], 1)
    day = (d - start).days
    return day if day < sc.period.days else None


def _region_for(t: str, baseline: Baseline) -> str | None:
    if m := re.search(r"\breg\s?(\d+)\b", t):
        rid = f"REG{int(m.group(1))}"
        return rid if rid in set(baseline.regions["region_id"]) else None
    stores = baseline.stores
    for rid, rname in zip(baseline.regions["region_id"], baseline.regions["name"]):
        names = [rname] + list(stores.loc[stores["region_id"] == rid, "city"].unique())
        for name in names:
            for tok in _norm(name).replace("-", " ").split():
                if len(tok) < 3 or tok in ("nad", "pod"):
                    continue
                stem = tok[:max(3, len(tok) - 2)] if len(tok) > 5 else tok[:3]
                if re.search(r"\b" + re.escape(stem), t) or (tok == "praha" and re.search(r"\bpraz", t)):
                    return rid
    return None


def _supplier_for(t: str, baseline: Baseline) -> tuple[str | None, str]:
    if m := re.search(r"\bsup\s?(\d+)\b", t):
        sid = f"SUP{int(m.group(1)):02d}"
        if sid in set(baseline.suppliers["supplier_id"]):
            return sid, f"dodavatel {sid} zadán přímo"
    cats = dict(zip(baseline.categories["category_id"], baseline.categories["name"]))
    for cid, cname in cats.items():
        stems = _CAT_SYNONYMS.get(_norm(cname), [_norm(cname)[:5]])
        if _has(t, stems):
            sups = baseline.products.loc[baseline.products["category_id"] == cid, "supplier_id"]
            if len(sups):
                sid = sups.value_counts().index[0]
                return sid, f"„{cname}“ dodává hlavně {sid}"
    return None, ""


def _in_period(d: date, sc: Scenario) -> int | None:
    day = (d - sc.period.start).days
    return day if 0 <= day < sc.period.days else None


def _date_window(t: str, sc: Scenario) -> tuple[int, int | None] | None:
    """Konkrétní den („27. 11.“, „27.11.2025“) -> (den, 1); dva a víc měsíců („červenec a srpen“,
    „od června do srpna“) -> (první den prvního, počet dní do konce posledního). Jinak None."""
    if m := re.search(r"\b(\d{1,2})\.\s*(\d{1,2})\.(?:\s*(20\d\d))?", t):
        dd, mm = int(m.group(1)), int(m.group(2))
        years = [int(m.group(3))] if m.group(3) else [sc.period.start.year, sc.period.start.year + 1]
        for y in years:
            try:
                day = _in_period(date(y, mm, dd), sc)
            except ValueError:
                day = None
            if day is not None:
                return day, 1
    at: dict[int, int] = {}
    for stem, m in _MONTHS:                       # „cervenc“ je v seznamu před „cerven“ -> na jedné pozici vyhraje
        for hit in re.finditer(r"\b" + stem, t):
            at.setdefault(hit.start(), m)
    ms = []
    for _, m in sorted(at.items()):
        if m not in ms:
            ms.append(m)
    if len(ms) >= 2:
        first, last = ms[0], ms[-1]
        for y in (sc.period.start.year, sc.period.start.year + 1):
            start = _in_period(date(y, first, 1), sc)
            if start is None:
                continue
            ly = y if last >= first else y + 1
            end = date(ly + (last == 12), last % 12 + 1, 1)
            return start, max(1, (end - date(y, first, 1)).days)
    return None


def _black_friday(sc: Scenario) -> tuple[int, int] | None:
    """Black Friday = pátek po čtvrtém čtvrtku v listopadu (v roce období nebo následujícím)."""
    for y in (sc.period.start.year, sc.period.start.year + 1):
        nov1 = date(y, 11, 1)
        thursday = 1 + (3 - nov1.weekday()) % 7 + 21
        day = _in_period(date(y, 11, thursday + 1), sc)
        if day is not None:
            return day, 1
    return None


def _demand_change(t: str) -> float:
    """„5× víc“ -> +400, „o 25 % méně“ / „slabší o 25 %“ -> −25, „dvojnásobek“ -> +100."""
    lo, hi = EVENT_BOUNDS["demand_shift.change_pct"]
    if m := re.search(r"(\d+(?:[.,]\d+)?)\s*(?:x|×|krat|nasob)", t):
        v = (float(m.group(1).replace(",", ".")) - 1) * 100
    elif _has(t, ["dvojnasob"]):
        v = 100.0
    else:
        m = re.search(r"(\d+)\s*(?:%|procent)", t)
        pct = int(m.group(1)) if m else 20
        # směr podle slov u čísla, ne v celé větě: „o 15 % nad průměrem, v lednu jsou slabší“ = +15
        near = t[max(0, m.start() - 30):m.end() + 30] if m else t
        down_words = ["mene", "slabsi", "pokles", "propad", "nizsi", "ubyl", "klesl", "klesa", "pod prumer", "pod obvykl"]
        up_words = ["vic", "vice", "nad", "vyssi", "silnejsi", "narust", "rust", "stoup", "vzrost"]
        down = _has(near, down_words) and not _has(near, up_words) if m else _has(t, down_words)
        v = -pct if down else pct
    return float(min(hi, max(lo, v)))


def _category_for(t: str, baseline: Baseline) -> str | None:
    if m := re.search(r"\bcat\s?(\d+)\b", t):
        cid = f"CAT{int(m.group(1)):02d}"
        return cid if cid in set(baseline.categories["category_id"]) else None
    for cid, cname in zip(baseline.categories["category_id"], baseline.categories["name"]):
        if _has(t, _CAT_SYNONYMS.get(_norm(cname), [_norm(cname)[:5]])):
            return cid
    return None


def _setup_numbers(sc: Scenario) -> set[str]:
    """Čísla, která nastavení firmy z textu převzalo (počty, rok, délka období, seed, chyby v datech).
    Číslo ve větě o firmě mimo tuto množinu = údaj, který simulace nastavit neumí."""
    c, days = sc.company, sc.period.days
    nums = {c.n_regions, c.n_stores, c.n_suppliers, c.n_categories, c.n_products, c.n_customers, sc.seed,
            sc.period.start.year, days, round(days / 30.4), days // 7, days // 365}
    for r in c.regions or []:                                # „2 prodejny v Brně“
        nums.add(len(r.store_cities))
        nums.update(r.store_cities.count(city) for city in r.store_cities)
    if sc.data_issues:
        nums.update(int(v) for v in sc.data_issues.model_dump().values())
    return {str(n) for n in nums if n is not None}


def _events_heuristic(text: str, sc: Scenario, baseline: Baseline) -> Scenario:
    events, notes, unsupported = [], ["Bez LLM: události rozpoznány jednoduchou heuristikou (klíčová slova)."], []
    default_day = sc.period.days // 3
    for sent in _clauses(text):
        t = _prep(sent)
        kinds = [k for k in _EVENT_KINDS if _has(t, _KW[k])]
        if _has(t, _UNSUPPORTED):
            unsupported.append(sent)
            continue
        # slevy a zdražení: konkurence, nebo my?
        if "price_change" in kinds and "competitor_price_war" in kinds:
            kinds.remove("price_change" if _has(t, ["konkurenc", "diskont", "podsek"]) else "competitor_price_war")
        if "price_change" in kinds and "supplier_delay" in kinds and not _has(t, ["zpozd", "pozde", "nedoraz", "nestih"]):
            kinds.remove("supplier_delay")
        if not kinds:
            if not _has(t, _SETUP_STEMS) and not _has(t, _KW["none"]):
                unsupported.append(sent)                     # nic nepoznáno – říct to, ne mlčet
            elif set(re.findall(r"\d+", t)) - _setup_numbers(sc):
                # věta o firmě s číslem, které nastavení nepoužilo („průměrný nákup 384 Kč“) – nahlásit
                unsupported.append(sent)
            continue
        # "zlevnění konkurence" vyhrává nad "dodavatel" jen když není řeč o zpoždění
        if "supplier_delay" in kinds and "competitor_price_war" in kinds and not _has(t, ["zpozd", "pozde", "nedoraz", "nestih"]):
            kinds.remove("supplier_delay")
        window = _date_window(t, sc)
        day = window[0] if window else _month_day(t, sc)
        if window is None and day is None and any(k in kinds for k in ("demand_shift", "price_change")) \
                and _has(t, ["black friday"]):
            window = _black_friday(sc)
            day = window[0] if window else None
        if day is not None:
            start = day
        elif events and _has(t, ["zarove", "soucasn", "mezitim", "ve stejn", "behem", "take"]):
            start = max(0, events[-1]["start_day"] - 7)       # "zároveň" = kolem začátku předchozí události
            notes.append(f"„{sent[:40]}…“: probíhá zároveň s předchozí událostí, začátek den {start}.")
        else:
            start = default_day
            notes.append(f"„{sent[:40]}…“: začátek neuveden, zvolen den {start}.")
        ramp = 21 if _has(t, ["postupn", "cim dal", "pomalu", "plizive"]) else 2 if _has(t, ["nahl", "ze dne na den", "okamzit", "najednou"]) else 10
        dur_weeks, dur_months = _num(r"(\d+)\s*tyd", t), _num(r"(\d+)\s*mesic", t)
        duration = dur_weeks * 7 if dur_weeks else round(dur_months * 30.4) if dur_months else None
        if window and window[1] is not None:
            duration = window[1]
        for kind in kinds:
            ev = {"event_id": f"E{len(events) + 1}", "type": kind, "start_day": start, "ramp_days": ramp,
                  "duration_days": duration, "role": "cause"}
            if kind == "supplier_delay":
                sid, why = _supplier_for(t, baseline)
                if sid is None:
                    sid = "SUP03" if "SUP03" in set(baseline.suppliers["supplier_id"]) else baseline.suppliers["supplier_id"].iloc[0]
                    why = f"dodavatel neurčen, zvolen {sid}"
                notes.append(why)
                delay = _num(r"(\d+)\s*(?:dn|den|dny)", t)
                ev["params"] = {"supplier_id": sid, "max_delay_days": min(10, delay) if delay else 6}
            elif kind == "competitor_price_war":
                rid = _region_for(t, baseline)
                if rid is None:
                    rid = "REG2" if "REG2" in set(baseline.regions["region_id"]) else baseline.regions["region_id"].iloc[0]
                    notes.append(f"region cenové války neurčen, zvolen {rid}")
                pct = _num(r"(\d+)\s*(?:%|procent)", t)
                ev["params"] = {"region_id": rid, "price_cut_pct": min(30, max(3, pct)) if pct else 15}
            elif kind == "demand_shift":
                ev["params"] = {"change_pct": _demand_change(t), "region_id": _region_for(t, baseline),
                                "category_id": _category_for(t, baseline)}
                ev["ramp_days"] = 0 if window else ramp
                # běžný vzorec firmy (sezóna, „v prosinci nad průměrem“) = kulisa, ne mimořádná příčina
                seasonal = _has(t, ["sezon", "leto", "lete", "letn", "zim", "kazdy rok", "pravideln", "vikend",
                                    "nad prumer", "pod prumer", "kazdorocn", "bezne"])
                ev["role"] = "background" if seasonal else "cause"
                if duration is None and _has(t, ["black friday", "cyber monday"]):
                    ev["duration_days"] = 1
                notes.append(f"posun poptávky {ev['params']['change_pct']:+g} % ({'kulisa' if seasonal else 'příčina'})")
            elif kind == "price_change":
                pct = _num(r"(\d+)\s*(?:%|procent)", t) or 10
                up = _has(t, ["zdraz", "inflac", "drazs"])
                lo, hi = EVENT_BOUNDS["price_change.change_pct"]
                ev["params"] = {"change_pct": float(min(hi, max(lo, pct if up else -pct))),
                                "region_id": _region_for(t, baseline), "category_id": _category_for(t, baseline)}
                ev["ramp_days"] = 0
                if duration is None and _has(t, ["black friday", "cyber monday"]):
                    ev["duration_days"] = 1
                notes.append(f"naše cena {ev['params']['change_pct']:+g} %")
            else:
                pct = _num(r"(\d+)\s*(?:%|procent)", t)
                ev["params"] = {"traffic_uplift_pct": min(25, max(2, pct)) if pct else 8,
                                "region_id": _region_for(t, baseline)}
                ev["ramp_days"], ev["duration_days"] = 0, duration or 14
                # kampaň je falešná stopa, pokud věta netvrdí, že něco způsobila
                ev["role"] = "cause" if _has(t, ["kvuli kampan", "diky kampan", "zpusobil"]) else "decoy"
            ev["duration_days"] = ev["duration_days"] if ev["duration_days"] is None else min(ev["duration_days"], sc.period.days - start)
            events.append(ev)
    data = sc.model_dump(mode="json")
    data["events"] = events
    nothing = _has(_prep(text), _KW["none"])
    status = "partial"
    if not events and not nothing:
        status = "unsupported"
    data["interpretation"] = {"status": status, "source_text": text, "notes": notes,
                              "unsupported_parts": unsupported}
    return Scenario.model_validate(data)


# ======================================================================================= veřejné API
def scenario_from_story(text: str, base: Scenario | None = None) -> Scenario:
    """Pár vět -> kompletní Scenario (firma, období, obtížnost, události). Nic nespouští."""
    # nový text = nový příběh: ID vzoru, ze kterého formulář vyšel, by běh mylně pojmenovalo („Zpoždění dodavatele“)
    base = (base or Scenario(scenario_id="pribeh")).model_copy(update={"scenario_id": "pribeh"})
    try:
        setup = _from_llm(complete_json(_setup_system(), f"Popis:\n{text.strip()}", _SETUP_SCHEMA))
        llm_ok = True
    except LLMUnavailable:
        setup, llm_ok = _setup_heuristic(text), False
    sc = _apply_setup(setup, base)                      # nový příběh: kontext firmy jen z tohoto textu
    baseline = build_baseline(sc)
    if llm_ok:
        from story2data.llm.interpreter import interpret     # Michal; při výpadku LLM sám spadne na vzor
        sc = interpret(text, baseline, sc)
    else:
        sc = _events_heuristic(text, sc, baseline)
    # poznámky k firmě (města, doplněné regiony…) v obou cestách, i bez LLM
    notes = [str(n) for n in setup.get("notes", [])] + list(sc.interpretation.notes)
    sc.interpretation = sc.interpretation.model_copy(update={"notes": notes})
    return _with_setup_unsupported(sc, setup)


def _with_setup_unsupported(sc: Scenario, setup: dict) -> Scenario:
    """Co ze zadání firmy simulace neumí (např. sortiment mimo katalog) -> unsupported_parts, status nejvýš partial."""
    extra = [str(x) for x in setup.get("unsupported") or []]
    if not extra:
        return sc
    status = "partial" if sc.interpretation.status == "supported" else sc.interpretation.status
    sc.interpretation = sc.interpretation.model_copy(update={
        "status": status, "unsupported_parts": list(sc.interpretation.unsupported_parts) + extra})
    return sc


def generate(text: str, base: Scenario | None = None, force: bool = False) -> tuple[Scenario, RunResult]:
    """Pár vět -> scénář -> celý dataset (pipeline.run, s cache). Vrací (scenario, run_result)."""
    from story2data.pipeline import run
    sc = scenario_from_story(text, base)
    if sc.interpretation.status == "unsupported":
        # Text nezamítáme: vznikne firma podle popisu bez událostí („nic se nestalo“) a UI ukáže,
        # co simulace vynechala (unsupported_parts). Nic se netiše nepřekládá na jinou událost.
        it = sc.interpretation
        note = ("Žádnou z popsaných událostí simulace zatím neumí, data jsou bez událostí. "
                "Podporované jsou: zpoždění dodavatele, cenová válka konkurence, marketingová kampaň, "
                "posun poptávky (sezóna, svátky, akce) a změna naší ceny.")
        sc = sc.model_copy(update={"interpretation": it.model_copy(update={
            "status": "partial", "notes": [note] + list(it.notes),
            "unsupported_parts": list(it.unsupported_parts) or [text.strip()]})})
    return sc, run(sc, force=force)


# ======================================================================================= úprava větou
# Krok po kroku v UI: uživatel má hotový scénář a napíše jednu větu, co změnit („30 prodejen“,
# „přidej kampaň v dubnu“, „zpoždění jen 4 dny“, „bez cenové války“). Výsledek = celý nový scénář;
# co věta nezmiňuje, zůstane beze změny.

_EDIT_SETUP_SYSTEM = """\
Upravuješ nastavení simulace maloobchodní sítě podle pokynu uživatele. Dostaneš současné nastavení a pokyn.
Vrať JEN hodnoty, které pokyn mění. Všechno, co pokyn nezmiňuje, nastav na null, u company_name, period_start
a difficulty na prázdný řetězec "" (zůstane beze změny).
Pokyny k událostem (dodavatel, konkurence, kampaň, zpoždění, zlevnění…) IGNORUJ – zpracuje je jiný krok.
Relativní pokyny přepočítej ze současné hodnoty („dvakrát víc prodejen“, „o 2 regiony víc“, „o měsíc delší“).
- n_regions 1–8, n_stores 2–60, n_suppliers 2–30, n_categories 3–20, n_products 20–1000, n_customers 100–200000
- period_start YYYY-MM-DD = začátek sledovaného období; period_days 28–730 („půl roku“ = 182, „rok“ = 365)
- difficulty easy | medium | hard; seed = číslo náhody
- regions: jen když pokyn PŘIDÁVÁ prodejny ve městech („přidej prodejnu v Ostravě“ -> [{{"name": "Severní Morava",
  "store_cities": ["Ostrava"]}}]). Uveď JEN nové prodejny (ke stávajícím se přidají) a n_stores zvyš o jejich počet.
- suppliers: jen když pokyn jmenuje dodavatele nebo mění, co dodává (název přesně jako v současném nastavení,
  categories z katalogu). Stejný název = úprava stávajícího dodavatele.
- categories: jen když pokyn přidává sortiment, názvy výhradně z katalogu.
- unsupported: co z pokynu o firmě simulace neumí (např. odebrat konkrétní prodejnu nebo město, sortiment mimo
  katalog) jako krátké citace; jinak [].
- notes: jedna krátká poznámka česky ke každé změněné hodnotě; o událostech ani o tom, co se nemění, nepiš nic.

Číselník regionů (region: města): {regions}
Katalog kategorií: {categories}"""

_EDIT_EVENTS_RULES = """\
REŽIM ÚPRAVY: Dostaneš současné události scénáře a pokyn uživatele. Vrať KOMPLETNÍ nový seznam událostí:
- události, kterých se pokyn netýká, vrať PŘESNĚ beze změny (stejný typ, role, dny i parametry);
- „přidej…“ = nová událost navíc; „odeber/zruš/bez…“ = událost vynech; „změň/ať je/posuň…“ = uprav jen zmíněná pole;
- když se změnilo období nebo firma a některá událost už nesedí (start_day mimo období, neexistující ID),
  oprav ji co nejméně (nejbližší platná hodnota) a napiš to do notes;
- pokyn, který se týká jen velikosti firmy/období/obtížnosti, NENÍ nepodporovaný – události nech beze změny;
- status: "supported" = pokyn jsi provedl celý (i když vede k nule událostí); "partial" = jen část
  (zbytek do unsupported_parts); "unsupported" = z pokynu nešlo udělat nic.
- notes: krátce česky jen to, co jsi u událostí opravdu změnil (přidal, odebral, upravil, opravil);
  nepiš nic o firmě/období ani o událostech, které zůstaly beze změny. Bez změny událostí = prázdné notes."""


def _edit_setup_system() -> str:
    from story2data.data.baseline import _CATEGORIES, _REGIONS
    regions = "; ".join(f"{name}: {', '.join(cities)}" for name, cities in _REGIONS)
    return _EDIT_SETUP_SYSTEM.format(regions=regions, categories=", ".join(c[0] for c in _CATEGORIES))


def _settings_text(sc: Scenario) -> str:
    """Současný stav pro LLM úpravu: počty i skutečná síť (města prodejen, sortiment, kdo co dodává)."""
    c, p = sc.company, sc.period
    b = build_baseline(sc)
    cities = b.stores.groupby("region_id")["city"].apply(list).to_dict()
    regions = "; ".join(f"{name} ({', '.join(cities.get(rid, []))})" for rid, name in zip(b.regions["region_id"], b.regions["name"]))
    supplied = {sid: ", ".join(sorted(cats)) for sid, (_, cats) in _supplier_profile(b).items()}
    suppliers = "; ".join(f"{name} ({supplied[sid]})" for sid, name in zip(b.suppliers["supplier_id"], b.suppliers["name"]))
    return (f"firma „{c.name}“, regionů {c.n_regions}, prodejen {c.n_stores}, dodavatelů {c.n_suppliers}, "
            f"kategorií {c.n_categories}, produktů {c.n_products}, zákazníků {c.n_customers}; "
            f"období od {p.start.isoformat()}, {p.days} dní; obtížnost {sc.difficulty}; seed {sc.seed}\n"
            f"regiony a města prodejen: {regions}\nsortiment: {', '.join(b.categories['name'])}\n"
            f"dodavatelé (co dodávají): {suppliers}")


def _events_text(sc: Scenario) -> str:
    events = [e.model_dump(exclude={"event_id"}) for e in sc.events]
    return json.dumps(events, ensure_ascii=False) if events else "(žádné události)"


def _with_setup(setup: dict, current: Scenario) -> Scenario:
    """_apply_setup v režimu úpravy + současné události přesměrované na stejné dodavatele/regiony
    v nové firmě (ID se po změně firmy, seedu nebo sortimentu můžou přeskupit)."""
    sc = _apply_setup(setup, current, edit=True)
    sc = sc.model_copy(update={"events": current.events})
    return _follow_entities(current, sc, setup["notes"])


def _supplier_profile(baseline: Baseline) -> dict[str, tuple[str, frozenset[str]]]:
    """SUPxx -> (název, názvy kategorií, které opravdu dodává)."""
    cat = dict(zip(baseline.categories["category_id"], baseline.categories["name"]))
    supplied = baseline.products.groupby("supplier_id")["category_id"].apply(lambda s: frozenset(cat[c] for c in s))
    return {sid: (name, supplied.get(sid, frozenset())) for sid, name in zip(baseline.suppliers["supplier_id"], baseline.suppliers["name"])}


def _follow_entities(old: Scenario, new: Scenario, notes: list[str]) -> Scenario:
    """Událost patří konkrétnímu dodavateli/regionu, ne číslu ID. Když změna firmy přeskupí, co kdo dodává
    nebo kde je který region, přesune událost na dodavatele se stejným zbožím (případně stejným názvem)
    a na region se stejným názvem. Co nejde dohledat, zůstane a dostane poznámku."""
    if not old.events or old.company == new.company and old.seed == new.seed:
        return new
    b_old, b_new = build_baseline(old), build_baseline(new)
    sup_old, sup_new = _supplier_profile(b_old), _supplier_profile(b_new)
    reg_old = dict(zip(b_old.regions["region_id"], b_old.regions["name"]))
    reg_new = {name: rid for rid, name in zip(b_new.regions["region_id"], b_new.regions["name"])}
    events = []
    for e in new.events:
        ev = e.model_dump(mode="json")
        p = ev["params"]
        sid = p.get("supplier_id")
        if ev["type"] == "supplier_delay" and sid in sup_old:
            name, cats = sup_old[sid]
            # hlavní zboží = kategorie, podle které se dodavatel jmenuje („Mlékárna a potraviny…“ -> Mléčné)
            primary = next((c for c in cats if name.startswith(_TRADE.get(c, c))), None)
            same_name = next((k for k, (n, _) in sup_new.items() if n == name), None)
            best = same_name or max(sup_new, key=lambda k: (primary in sup_new[k][1], len(sup_new[k][1] & cats), k == sid))
            if not sup_new[best][1] & cats:
                notes.append(f"Dodavatel {sid} ({name}) ve změněné firmě nemá obdobu; událost zůstala na {sid}.")
            elif best != sid:
                p["supplier_id"] = best
                notes.append(f"Zpoždění dodavatele přesunuto z {sid} na {best} ({sup_new[best][0]}): "
                             f"po změně firmy dodává stejné zboží ({', '.join(sorted(cats & sup_new[best][1]))}).")
            elif sup_new[sid][1] != cats:
                notes.append(f"Dodavatel {sid} po změně firmy dodává {', '.join(sorted(sup_new[sid][1]))} "
                             f"(dřív {', '.join(sorted(cats))}).")
        rid = p.get("region_id")
        if rid is not None and rid in reg_old:
            target = reg_new.get(reg_old[rid])
            if target is None:
                notes.append(f"Region {reg_old[rid]} ve změněné firmě není; událost zůstala na {rid}.")
            elif target != rid:
                p["region_id"] = target
                notes.append(f"{EVENT_LABEL[ev['type']].capitalize()}: region {reg_old[rid]} má po změně ID {target}.")
        events.append(ev)
    # jen události (období mohlo zkrátit; vypadnutí řeší až _repair_events / krok událostí)
    return new.model_copy(update={"events": [type(new.events[0]).model_validate(ev) for ev in events]})


def _repair_events(sc: Scenario, baseline: Baseline, notes: list[str]) -> list[dict]:
    """Události po změně firmy/období: mimo období vypadnou, neexistující ID -> první platné."""
    suppliers, regions = list(baseline.suppliers["supplier_id"]), list(baseline.regions["region_id"])
    out = []
    for e in sc.events:
        ev = e.model_dump(mode="json")
        if ev["start_day"] >= sc.period.days:
            notes.append(f"Událost {EVENT_LABEL[ev['type']]} začínala až po konci období, vypadla.")
            continue
        if ev["duration_days"] is not None:
            ev["duration_days"] = max(1, min(ev["duration_days"], sc.period.days - ev["start_day"]))
        p = ev["params"]
        if ev["type"] == "supplier_delay" and p.get("supplier_id") not in suppliers:
            notes.append(f"Dodavatel {p.get('supplier_id')} ve firmě není, použit {suppliers[0]}.")
            p["supplier_id"] = suppliers[0]
        if p.get("region_id") is not None and p["region_id"] not in regions:
            notes.append(f"Region {p['region_id']} ve firmě není, použit {regions[0]}.")
            p["region_id"] = regions[0]
        out.append(ev)
    return out


EVENT_LABEL = {"supplier_delay": "zpoždění dodavatele", "competitor_price_war": "cenová válka",
               "marketing_campaign": "kampaň", "demand_shift": "posun poptávky", "price_change": "změna naší ceny"}
_MAIN_PARAM = {"supplier_delay": "max_delay_days", "competitor_price_war": "price_cut_pct",
               "marketing_campaign": "traffic_uplift_pct", "demand_shift": "change_pct", "price_change": "change_pct"}
_REMOVE = ["odeber", "odstran", "smaz", "zrus", "vyhod", "bez ", "zadn", "nech pryc"]
_ADD = ["pridej", "pridat", "dalsi", "navic", "nov", "jeste", "i "]


def _edit_heuristic(instruction: str, current: Scenario) -> Scenario:
    """Úprava větou bez LLM: setup z věty, události přidat / odebrat / změnit hlavní číslo. Vždy "partial"."""
    setup = _setup_heuristic(instruction)
    setup["company_name"] = None                     # heuristika by jméno hádala z uvozovek – při úpravě radši ne
    sc = _with_setup(setup, current)
    baseline = build_baseline(sc)
    notes = ["Bez LLM: úprava rozpoznána jednoduchou heuristikou (čísla, klíčová slova)."] + list(setup["notes"])
    events = _repair_events(sc, baseline, notes)
    t = _prep(instruction)
    kinds = [k for k in _EVENT_KINDS if _has(t, _KW[k])]
    unsupported = [instruction] if _has(t, _UNSUPPORTED) else []
    if _has(t, _REMOVE) and (kinds or _has(t, ["udalost", "vsechno", "vse"])):
        drop = set(kinds) or set(_MAIN_PARAM)
        events = [e for e in events if e["type"] not in drop]
        notes.append("Odebráno: " + ", ".join(EVENT_LABEL[k] for k in sorted(drop)) + ".")
    elif kinds and not unsupported:
        new = _events_heuristic(instruction, sc.model_copy(update={"events": []}), baseline)
        for ev in (e.model_dump(mode="json") for e in new.events):
            same = next((e for e in events if e["type"] == ev["type"]), None)
            if same is None or _has(t, _ADD):
                events.append(ev)
                notes.append(f"Přidáno: {EVENT_LABEL[ev['type']]}.")
                continue
            # změna existující události: jen to, co věta opravdu obsahuje (číslo, měsíc)
            key = _MAIN_PARAM[ev["type"]]
            if re.search(r"\d+\s*(?:%|procent|dn|den|dny)", t):
                same["params"][key] = ev["params"][key]
                notes.append(f"Změněno: {EVENT_LABEL[ev['type']]}, síla {ev['params'][key]}.")
            if _month_day(t, sc) is not None:
                same["start_day"] = ev["start_day"]
                notes.append(f"Změněno: {EVENT_LABEL[ev['type']]}, začátek den {ev['start_day']}.")
    for i, ev in enumerate(events, 1):
        ev["event_id"] = f"E{i}"
    changed = any(setup.get(k) is not None for k in _SETUP_SCHEMA["required"] if k != "notes")
    status = "partial" if (changed or kinds) else "unsupported"
    data = sc.model_dump(mode="json")
    data["events"] = events
    data["interpretation"] = {"status": status, "source_text": current.interpretation.source_text,
                              "notes": notes, "unsupported_parts": unsupported}
    return _with_setup_unsupported(Scenario.model_validate(data), setup)


def edit_scenario(instruction: str, current: Scenario) -> Scenario:
    """Současný scénář + věta, co změnit -> nový scénář. Nic nespouští.

    S LLM: 1) setup (jen změněné hodnoty, null = beze změny), 2) události přes prompt interpreteru
    v režimu úpravy (dostane současné události). Výstup kontroluje interpreterův _assemble (ID, období,
    parametry) s jedním opravným pokusem. Bez LLM: _edit_heuristic.
    """
    from story2data.llm import interpreter as interp      # Michal: prompt, schéma a kontrola událostí

    instruction = instruction.strip()
    try:
        setup = _from_llm(complete_json(_edit_setup_system(),
                                        f"Současné nastavení: {_settings_text(current)}\n\nPokyn:\n{instruction}",
                                        _SETUP_SCHEMA))
    except LLMUnavailable:
        return _edit_heuristic(instruction, current)
    sc = _with_setup(setup, current)
    baseline = build_baseline(sc)
    system = interp.build_system_prompt(baseline, sc) + "\n\n" + _EDIT_EVENTS_RULES
    # události už přesměrované na dodavatele/regiony změněné firmy (stejné zboží, stejné město)
    user = f"Současné události:\n{_events_text(sc)}\n\nPokyn:\n{instruction}"
    try:
        out = interp.complete_json(system, user, interp._OUTPUT_SCHEMA)
        try:
            result = interp._assemble(out, current.interpretation.source_text, baseline, sc)
        except ValueError as e:                          # 1 retry s chybovou hláškou
            out = interp.complete_json(system, f"{user}\n\nTvoje předchozí odpověď:\n{json.dumps(out, ensure_ascii=False)}"
                                               f"\n\nByla neplatná: {e}\nOprav ji podle pravidel.", interp._OUTPUT_SCHEMA)
            try:
                result = interp._assemble(out, current.interpretation.source_text, baseline, sc)
            except ValueError as e2:
                raise interp.InterpretError(f"Úpravu se nepodařilo provést: {e2}") from e2
    except LLMUnavailable:
        return _edit_heuristic(instruction, current)
    unsupported = list(result.interpretation.unsupported_parts)
    status = "partial" if unsupported else ("unsupported" if out.get("status") == "unsupported" else "supported")
    notes = [str(n) for n in setup.get("notes", [])] + list(result.interpretation.notes)
    result.interpretation = result.interpretation.model_copy(update={"status": status, "notes": notes})
    return _with_setup_unsupported(result, setup)
