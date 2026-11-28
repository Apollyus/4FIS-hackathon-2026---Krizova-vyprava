"""Text z libovolného oboru -> WorldSpec (přes LLM), úprava větou, fallback na vzorové světy.

LLM dostane popis formátu, pravidla a jeden celý vzorový svět. Výstup se validuje pydanticem
a `WorldSpec.problems()`; chyby jdou LLM zpět k opravě (nejvýš 2 opravné pokusy).
JSON schéma pro structured output se generuje z pydantic modelů (`strict_schema`), takže se
se specifikací nikdy nerozejde.
"""
from __future__ import annotations

import json
import types
import typing
import unicodedata
from datetime import date
from pathlib import Path
from typing import Literal, get_args, get_origin

from pydantic import BaseModel, ValidationError

from story2data.config import ROOT
from story2data.llm.client import LLMUnavailable, complete_json
from story2data.world.spec import MAX_FACT_ROWS, WorldSpec

WORLDS_DIR = ROOT / "contracts" / "worlds"
MAX_TOKENS = 20_000
TIMEOUT_S = 240.0


# ------------------------------------------------------------------ schéma z pydanticu
def _type_schema(tp) -> dict:
    origin = get_origin(tp)
    if origin in (typing.Union, types.UnionType):
        # volitelná pole nejsou v `required` (structured output snese jen pár nullable unionů)
        args = [a for a in get_args(tp) if a is not type(None)]
        return _type_schema(args[0])
    if origin is Literal:
        return {"type": "string", "enum": list(get_args(tp))}
    if origin is list:
        return {"type": "array", "items": _type_schema(get_args(tp)[0])}
    if isinstance(tp, type) and issubclass(tp, BaseModel):
        return strict_schema(tp)
    return {str: {"type": "string"}, int: {"type": "integer"}, float: {"type": "number"},
            bool: {"type": "boolean"}, date: {"type": "string", "description": "RRRR-MM-DD"}}[tp]


def strict_schema(model: type[BaseModel], exclude: tuple[str, ...] = ()) -> dict:
    """JSON schéma bez dalších polí: povinná jsou jen pole bez výchozí hodnoty, volitelná se vynechají."""
    fields = {name: f for name, f in model.model_fields.items() if name not in exclude}
    props = {name: _type_schema(f.annotation) for name, f in fields.items()}
    required = [name for name, f in fields.items() if f.is_required()]
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


# Structured output má limity (≤ 24 nepovinných polí, ≤ 16 unionů) a WorldSpec je mnohem bohatší.
# LLM proto vrací svět jako JSON v jediném řetězci; tvar hlídá pydantic + problems() s opravnými pokusy.
OUTPUT_SCHEMA = {"type": "object", "properties": {"world_json": {"type": "string"}},
                 "required": ["world_json"], "additionalProperties": False}
FIELD_REFERENCE = json.dumps(strict_schema(WorldSpec, exclude=("source_text",)), ensure_ascii=False)


# ------------------------------------------------------------------ prompt
FORMAT = """\
Navrhuješ datový model a chování firmy z libovolného oboru tak, aby z něj šla vygenerovat realistická,
propojená data (SQLite) pro výuku datové analýzy. Odpovídáš objektem {"world_json": "<WorldSpec jako JSON text>"};
pole, která nepotřebuješ, vynech.

STAVEBNÍ BLOKY
1) Tabulky kind="entity" (kmenová data s pevným počtem řádků: zákazníci, pobočky, produkty, zaměstnanci…)
   - rows, id_column (např. member_id), id_prefix (2–4 velká písmena)
   - active_from / active_to = názvy datumových sloupců: fakta smí odkazovat jen na řádek platný v den faktu
     (pobočka otevřená až v květnu, zrušené členství, vyřazený produkt)
   - ref_weight_column = číselný sloupec „jak často se entita objevuje ve faktech“ (návštěvy týdně, oblíbenost)
2) Tabulky kind="fact" (události v čase: objednávky, návštěvy, rezervace, platby, hovory…). Mají vestavěný
   sloupec date (a time, když mají hour_profile) – NEPŘIDÁVEJ je do columns.
   - počet řádků za den = daily_rows, NEBO per_table (entita) + per_row_daily_rate (průměr na řádek entity za den,
     váženo ref_weight_column; „2,5× týdně“ = 2.5/7 ≈ 0.357, pokud váha = návštěvy týdně, dej 1/7 = 0.142857)
   - weekday_profile (7 násobků po–ne), month_profile (12 násobků led–pro), hour_profile (24 vah po hodinách)
3) Sloupce (columns), kind:
   ref (cizí klíč, ref_table = entita) · category (choices s vahami) · number / integer (dist normal|lognormal|uniform,
   mean, sd, min, max, decimals) · bool (p_true) · date (jen entity: start_offset_days..end_offset_days od začátku
   období, month_weights; nebo after = dřívější datum + posun ve dnech dist/mean/sd/min/max, null_pct = podíl prázdných)
   · text (text = person_name|first_name|last_name|email|phone|city|street|company|product_name|word|code)
   · copy (jen fakta: source = "ref_sloupec.atribut", převezme atribut odkazované entity, např. cenu nebo pobočku)
   · end_time (jen fakta s hour_profile: konec = time + minuty z dist) · formula (aritmetika dřívějších číselných
   sloupců, např. "quantity * unit_price")
   - cycle_values (jen entity): pevné hodnoty po řádcích – na malé číselníky s konkrétními názvy (pobočky, typy).
   Sloupce jsou v pořadí: pozdější smí navazovat jen na dřívější.
4) Efekty (effects) – vše, co se v čase mění nebo platí jen pro část dat:
   - kind="rate": násobí počet řádků faktu (factor 0.7 = −30 %, 5 = pětkrát, 0 = nic)
   - kind="value": násobí číselný sloupec faktu (zdražení 990→1190 Kč = 1.202)
   - kind="share": nastaví podíl kategorie (share_value) ve sloupci na share (0–1), např. no-show 25 %
   - start/end (RRRR-MM-DD, null = celé období), ramp_days = postupný náběh
   - where = podmínky: sloupec faktu, builtin weekday (0 = po) | month | hour | day, nebo "ref_sloupec.atribut"
     (např. member_id.segment). value jako text; in/between používají values.
   - role: "cause" = mimořádná změna, kterou má analytik v datech najít (a její přímé důsledky);
     "background" = běžné vzorce (sezóna, víkendy, rozdíly mezi segmenty, ceny podle typu);
     "decoy" = souběžná věc, která nic nevysvětluje (falešná stopa).
5) data_issues: záměrné chyby – missing / typo (sloupec) nebo duplicate (celé řádky entity, nová ID).

PRAVIDLA
- Modeluj obor tak, jak ho text popisuje: tabulky, sloupce a hodnoty pojmenuj podle oboru (názvy tabulek a
  sloupců anglicky snake_case, hodnoty kategorií a label česky).
- Každou věc z textu se pokus vyjádřit bloky výše; drobné odchylky zapiš do notes. Do unsupported_parts dej jen
  to, co bloky opravdu vyjádřit nejde (např. přesná kapacita s frontou, vztahy mezi dvěma fakty, texty recenzí).
- Hodnoty, které text neuvádí, zvol realisticky pro obor a stručně je zmiň v notes.
- Období (start, days) pokryj všechny zmíněné termíny; bez roku ber 2026; bez délky celý rok (365).
- Velikost: všechna fakta dohromady nejvýš ~1 500 000 řádků (odhad = denní řádky × dny).
- Konkrétní čísla z textu dodrž (podíly, násobky, ceny, časy, data).
- Každý efekt musí mít smysluplný label česky; aspoň jeden efekt s rolí "cause", pokud text popisuje nějakou změnu.
- notes: krátké české poznámky pro uživatele k důležitým rozhodnutím (bez technických názvů polí).
- world_id: krátký slug oboru (např. "posilovna"); name = název firmy; domain = obor česky."""

EDIT_RULES = """\
REŽIM ÚPRAVY: Dostaneš současný svět (JSON) a pokyn uživatele. Vrať CELÝ nový svět: co pokyn nezmiňuje,
nech přesně beze změny (tabulky, sloupce, efekty, seed). notes = jen to, co jsi změnil."""


def _example() -> str:
    spec = WorldSpec.model_validate_json((WORLDS_DIR / "posilovna.json").read_text(encoding="utf-8"))
    return (f"VZOR (text -> svět)\nText: {spec.source_text}\nSvět: "
            + json.dumps(spec.model_dump(mode="json", exclude={"source_text"}, exclude_none=True), ensure_ascii=False))


def system_prompt(edit: bool = False) -> str:
    parts = [FORMAT, f"SCHÉMA WorldSpec (JSON Schema, nepovinná pole vynech):\n{FIELD_REFERENCE}", _example()]
    if edit:
        parts.append(EDIT_RULES)
    return "\n\n".join(parts)


# ------------------------------------------------------------------ úklid výstupu
def _fit_size(spec: WorldSpec) -> WorldSpec:
    """Moc velký svět zmenší (denní řádky a rate) a napíše to do notes."""
    total = sum(spec.expected_rows(t) for t in spec.facts())
    limit = MAX_FACT_ROWS * 0.8
    if total <= limit:
        return spec
    k = limit / total
    tables = []
    for t in spec.tables:
        if t.kind == "fact":
            t = t.model_copy(update={"daily_rows": t.daily_rows * k if t.daily_rows else t.daily_rows,
                                     "per_row_daily_rate": t.per_row_daily_rate * k if t.per_row_daily_rate else t.per_row_daily_rate})
        tables.append(t)
    note = f"Data by měla ~{total:,.0f} řádků; počty událostí zmenšeny na {k:.0%}, aby generování zůstalo rychlé."
    return spec.model_copy(update={"tables": tables, "notes": spec.notes + [note.replace(",", " ")]})


def _parse(out: dict, text: str) -> WorldSpec:
    """dict z LLM -> WorldSpec. ValueError s popisem chyb (pro opravný pokus)."""
    raw = out.get("world_json", out)
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as e:
            raise ValueError(f"world_json není platný JSON: {e}") from e
    if not isinstance(raw, dict):
        raise ValueError("world_json musí být JSON objekt")
    out = dict(raw)
    out["source_text"] = text
    try:
        spec = WorldSpec.model_validate(out)
    except ValidationError as e:
        msgs = [f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()[:15]]
        raise ValueError("; ".join(msgs)) from e
    spec = _fit_size(spec)
    problems = spec.problems()
    if problems:
        raise ValueError(" ".join(problems[:20]))
    return spec


def _ask(system: str, user: str, text: str) -> WorldSpec:
    out = complete_json(system, user, OUTPUT_SCHEMA, timeout_s=TIMEOUT_S, max_tokens=MAX_TOKENS)
    for attempt in range(2):
        try:
            return _parse(out, text)
        except ValueError as e:
            if attempt == 1:
                raise WorldError(f"Svět se nepodařilo sestavit ani po opravě: {e}") from e
            prev = out.get("world_json", json.dumps(out, ensure_ascii=False))
            fix = (f"{user}\n\nTvoje předchozí odpověď (world_json):\n{prev}\n\n"
                   f"Byla neplatná: {e}\nOprav ji (vrať celý svět).")
            out = complete_json(system, fix, OUTPUT_SCHEMA, timeout_s=TIMEOUT_S, max_tokens=MAX_TOKENS)
    raise AssertionError("nedosažitelné")


class WorldError(ValueError):
    """LLM odpovědělo, ale ani po opravách nevznikl platný svět."""


# ------------------------------------------------------------------ veřejné API
def examples() -> list[WorldSpec]:
    return [WorldSpec.model_validate_json(p.read_text(encoding="utf-8")) for p in sorted(WORLDS_DIR.glob("*.json"))]


def world_from_text(text: str) -> WorldSpec:
    text = text.strip()
    try:
        return _ask(system_prompt(), f"Text:\n{text}", text)
    except LLMUnavailable as e:
        return fallback(text, str(e))


def edit_world(instruction: str, current: WorldSpec) -> WorldSpec:
    current_json = json.dumps(current.model_dump(mode="json", exclude={"source_text"}), ensure_ascii=False)
    try:
        spec = _ask(system_prompt(edit=True), f"Současný svět:\n{current_json}\n\nPokyn:\n{instruction.strip()}",
                    current.source_text)
    except LLMUnavailable as e:
        raise WorldError(f"Úprava větou potřebuje LLM ({e}). Upravte svět v JSON editoru.") from e
    return spec


def _norm(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))


_KEYWORDS = {
    "posilovna": ["posilov", "fitness", "gym", "trener", "permanentk", "lekc", "spinning", "cvic"],
    "eshop": ["e-shop", "eshop", "objednav", "kosik", "doprav", "zasilk", "vrac", "predplat"],
    "autoservis": ["servis", "auto", "oprav", "mechanik", "stk", "pneu", "zakazk"],
}


def fallback(text: str, reason: str = "") -> WorldSpec:
    """Bez LLM: nejbližší vzorový svět podle klíčových slov (uživatel to v poznámce uvidí)."""
    t = _norm(text)
    worlds = {w.world_id: w for w in examples()}
    best = max(_KEYWORDS, key=lambda k: sum(w in t for w in _KEYWORDS[k]))
    if not any(w in t for w in _KEYWORDS[best]) or best not in worlds:
        best = next(iter(worlds))
    spec = worlds[best]
    note = (f"LLM není k dispozici ({reason}). Použit nejbližší vzorový svět „{spec.domain}“ – "
            "upravte ho v editoru, nebo zkuste později.") if reason else f"Použit vzorový svět „{spec.domain}“."
    return spec.model_copy(update={"notes": [note], "source_text": text, "unsupported_parts": []})


# ------------------------------------------------------------------ který generátor? (jedno textové pole pro všechno)
# Síť prodejen má hotový model (story2data/story), cokoli jiného jde do obecného světa. Uživatel nic nevolí:
# „Z pár vět“ se nejdřív zeptá tady. Jednoznačné texty se rozhodnou podle slov bez LLM, sporné rozhodne LLM.
_RETAIL = ["prodejn", "supermarket", "obchod", "pobock", "maloobchod", "dodavatel", "regal", "sortiment", "potravin"]
_OTHER = [w for words in _KEYWORDS.values() for w in words] + [
    "skol", "knihovn", "nemocnic", "ordinac", "hotel", "restaurac", "kavarn", "kino", "divadl", "banka", "pojist",
    "letist", "doprav", "taxi", "kadernic", "salon", "bazen", "lyzar", "ubytov", "aplikac", "saas", "uzivatel",
    "klinik", "pacient", "student", "call centr", "hrist", "vyrob", "tovarn", "sklad",
]
_CLASSIFY_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {"retail": {"type": "boolean"}, "domain": {"type": "string"}},
    "required": ["retail", "domain"],
}
_CLASSIFY_SYSTEM = (
    "Rozhodni, jestli text popisuje síť kamenných prodejen se zbožím (supermarkety, potraviny, drogerie, "
    "obchody s regiony, dodavateli zboží, cenami a konkurencí) – pak retail=true. Cokoli jiného (posilovna, "
    "e-shop, servis, škola, hotel, aplikace, výroba…) je retail=false. Když text obor neuvádí a mluví jen o "
    "prodejnách, regionech, dodávkách, slevách nebo kampaních, je to retail=true. "
    "domain = obor 1–3 slovy česky (např. „síť prodejen“, „posilovna“)."
)


def classify(text: str) -> dict:
    """Text -> {"retail": bool, "domain": str, "source": "keywords"|"llm"|"fallback"}."""
    t = _norm(text)
    retail_hits = sum(w in t for w in _RETAIL)
    other_hits = sum(w in t for w in _OTHER)
    if retail_hits and not other_hits:
        return {"retail": True, "domain": "síť prodejen", "source": "keywords"}
    try:
        out = complete_json(_CLASSIFY_SYSTEM, f"Text:\n{text.strip()}", _CLASSIFY_SCHEMA, timeout_s=30.0, max_tokens=200)
        return {"retail": bool(out.get("retail")), "domain": str(out.get("domain") or ""), "source": "llm"}
    except LLMUnavailable:
        # bez LLM: jiný obor jen při jasné stopě, jinak hotový model sítě prodejen (ten má i offline fallback)
        retail = not (other_hits > retail_hits)
        return {"retail": retail, "domain": "síť prodejen" if retail else "jiný obor", "source": "fallback"}


def load_example(world_id: str) -> WorldSpec:
    path = WORLDS_DIR / f"{world_id}.json"
    if not path.exists() or path.parent != WORLDS_DIR:
        raise FileNotFoundError(world_id)
    return WorldSpec.model_validate_json(Path(path).read_text(encoding="utf-8"))
