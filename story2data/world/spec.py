"""WorldSpec = obecný popis „světa“ firmy z libovolného oboru.  Vlastník: Vojta.

Na rozdíl od story2data.scenario (pevná maloobchodní síť se 3–5 mechanikami) si tady datový model
navrhuje sám popis (typicky LLM z textu): posilovna, e-shop, škola, nemocnice, autoservis…

Svět má tři vrstvy:
  entity  – kmenové tabulky s pevným počtem řádků (členové, pobočky, trenéři, produkty).
            Volitelně platnost řádku (active_from / active_to = sloupce s datem): fakta smí
            odkazovat jen na řádek platný v den faktu (pobočka otevřená až v květnu, zrušené členství).
  fakta   – tabulky událostí v čase (návštěvy, objednávky, rezervace). Počet řádků za den =
            základ × týdenní profil × měsíční profil × efekty. Volitelně hodinový profil -> sloupec time.
  efekty  – změny v čase nebo podle podmínky: násobí počet řádků (rate), hodnotu sloupce (value),
            nebo mění podíl kategorie (share). Role: cause (příčina k nalezení), background (kulisa,
            běžný vzorec), decoy (falešná stopa). Kontrafaktuál = stejný svět bez efektů s rolí cause.

Podmínky efektů (`where`) se ptají na sloupce faktu, na vestavěné `weekday` (0 = pondělí), `month`,
`hour`, nebo přes odkaz na atribut entity: `member_id.membership_type`.

Validace je přísná (`WorldSpec.problems()`), protože spec často píše LLM: chyby se vrací jako seznam
vět, které jdou LLM poslat zpět k opravě.
"""
from __future__ import annotations

import ast
import re
from datetime import date, timedelta
from typing import Literal, Optional

from pydantic import BaseModel, Field

ColumnKind = Literal["ref", "category", "number", "integer", "bool", "date", "text", "copy", "time",
                     "end_time", "formula"]
TextKind = Literal["person_name", "first_name", "last_name", "email", "phone", "city", "street", "company",
                   "product_name", "word", "code"]
Dist = Literal["normal", "lognormal", "uniform"]

_IDENT = re.compile(r"^[a-z][a-z0-9_]{0,40}$")
BUILTINS = ("weekday", "month", "hour", "day")
MAX_ENTITY_ROWS = 200_000
MAX_FACT_ROWS = 3_000_000


class Choice(BaseModel):
    value: str
    weight: float = Field(1.0, ge=0)


class Column(BaseModel):
    """Jeden sloupec. Které pole se použije, určuje `kind`; ostatní mohou být null."""
    name: str
    kind: ColumnKind
    label: Optional[str] = None                 # český popis pro UI
    # pevné hodnoty po řádcích (jen entity): řádek i dostane cycle_values[i % len] – číselníky jako pobočky
    cycle_values: Optional[list[str]] = None
    # ref: odkaz na entitu (cizí klíč). U faktu: výběr řádku úměrně `ref_weight_column` entity (jinak rovnoměrně).
    ref_table: Optional[str] = None
    # category: hodnoty a váhy
    choices: Optional[list[Choice]] = None
    # number / integer / end_time (minuty) / date s `after` (dny): rozdělení
    dist: Optional[Dist] = None
    mean: Optional[float] = None
    sd: Optional[float] = None
    min: Optional[float] = None
    max: Optional[float] = None
    decimals: Optional[int] = Field(None, ge=0, le=4)
    # bool: pravděpodobnost True
    p_true: Optional[float] = Field(None, ge=0, le=1)
    # date (jen entity): rovnoměrně mezi start_offset_days..end_offset_days od začátku období,
    # váženo month_weights (12 čísel, leden..prosinec); nebo `after` = jiný datumový sloupec + posun (dist v dnech)
    start_offset_days: Optional[int] = None
    end_offset_days: Optional[int] = None
    month_weights: Optional[list[float]] = None
    after: Optional[str] = None
    null_pct: Optional[float] = Field(None, ge=0, le=100)   # podíl prázdných (např. „nikdy nezrušil“)
    # text: generátor
    text: Optional[TextKind] = None
    # copy (jen fakta): hodnota atributu odkazované entity, např. "member_id.home_branch_id"
    source: Optional[str] = None
    # formula: aritmetika nad číselnými sloupci téhož řádku, např. "quantity * unit_price"
    formula: Optional[str] = None


class Table(BaseModel):
    name: str
    label: Optional[str] = None
    kind: Literal["entity", "fact"]
    id_column: str
    id_prefix: str = Field(..., min_length=1, max_length=6)
    columns: list[Column] = Field(default_factory=list)
    # entity
    rows: Optional[int] = Field(None, ge=1)
    active_from: Optional[str] = None           # název datumového sloupce
    active_to: Optional[str] = None
    ref_weight_column: Optional[str] = None     # číselný sloupec = „jak často se tahle entita objevuje ve faktech“
    # fakta
    daily_rows: Optional[float] = Field(None, ge=0)        # očekávaný počet řádků za běžný den
    per_table: Optional[str] = None                         # nebo: rate na řádek entity za den
    per_row_daily_rate: Optional[float] = Field(None, ge=0)
    weekday_profile: Optional[list[float]] = None           # 7 násobků, pondělí..neděle
    month_profile: Optional[list[float]] = None             # 12 násobků
    hour_profile: Optional[list[float]] = None              # 24 vah -> sloupec `time` (HH:MM)
    # podřízený fakt (položky objednávky, řádky faktury, účastníci lekce): 1 + Poisson(mean − 1) řádků
    # na každý řádek rodiče, zdědí jeho date/time a dostane sloupec s jeho ID (název = id_column rodiče)
    parent_table: Optional[str] = None
    per_parent_mean: Optional[float] = Field(None, ge=1, le=50)
    per_parent_max: Optional[int] = Field(None, ge=1, le=200)


class Condition(BaseModel):
    column: str                                  # sloupec faktu, builtin, nebo "ref_col.attr"
    op: Literal["eq", "ne", "in", "lt", "lte", "gt", "gte", "between"]
    value: Optional[str] = None                  # pro eq/ne/lt/…; čísla jako text
    values: Optional[list[str]] = None           # pro in / between (2 hodnoty)


class Effect(BaseModel):
    id: str
    label: str                                   # česky, pro UI a řešení
    role: Literal["cause", "background", "decoy"] = "background"
    table: str                                   # fakt, na který působí
    kind: Literal["rate", "value", "share"]
    start: Optional[date] = None                 # None = od začátku období
    end: Optional[date] = None                   # None = do konce období (včetně)
    ramp_days: int = Field(0, ge=0)
    where: list[Condition] = Field(default_factory=list)
    factor: Optional[float] = Field(None, ge=0)  # rate / value: násobek (0.7 = −30 %, 5 = pětkrát)
    column: Optional[str] = None                 # value / share: cílový sloupec
    share_value: Optional[str] = None            # share: která kategorie
    share: Optional[float] = Field(None, ge=0, le=1)   # share: cílový podíl té kategorie

    def intensity(self, d: date) -> float:
        if self.start and d < self.start:
            return 0.0
        if self.end and d > self.end:
            return 0.0
        if not self.start or self.ramp_days == 0:
            return 1.0
        return min(1.0, ((d - self.start).days + 1) / self.ramp_days)


class DataIssue(BaseModel):
    table: str
    column: Optional[str] = None                 # missing / typo: sloupec; duplicate: None
    kind: Literal["missing", "typo", "duplicate"]
    pct: float = Field(..., gt=0, le=30)


class WorldSpec(BaseModel):
    world_id: str = "svet"
    name: str
    domain: str = ""                             # „posilovna“, „e-shop s kávou“…
    description: str = ""
    seed: int = 42
    start: date = date(2026, 1, 1)
    days: int = Field(365, ge=7, le=730)
    tables: list[Table]
    effects: list[Effect] = Field(default_factory=list)
    data_issues: list[DataIssue] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    unsupported_parts: list[str] = Field(default_factory=list)
    source_text: str = ""

    # ------------------------------------------------------------------ pomůcky
    @property
    def end(self) -> date:
        return self.start + timedelta(days=self.days - 1)

    def table(self, name: str) -> Table:
        for t in self.tables:
            if t.name == name:
                return t
        raise KeyError(name)

    def entities(self) -> list[Table]:
        return [t for t in self.tables if t.kind == "entity"]

    def facts(self) -> list[Table]:
        return [t for t in self.tables if t.kind == "fact"]

    def counterfactual(self) -> "WorldSpec":
        return self.model_copy(update={"effects": [e for e in self.effects if e.role != "cause"]})

    def content_hash(self) -> str:
        import hashlib
        import json
        payload = self.model_dump(mode="json", exclude={"notes", "unsupported_parts", "source_text",
                                                        "description", "world_id"})
        return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:8]

    def run_id(self) -> str:
        return f"{self.world_id}-s{self.seed}-{self.content_hash()}"

    def parent(self, t: Table) -> Optional[Table]:
        return self.table(t.parent_table) if t.parent_table else None

    def copy_source(self, t: Table, c: Column) -> tuple[Optional[Table], Optional[Column]]:
        """Pro copy sloupec: (tabulka, ze které se kopíruje, její sloupec) – sloupec None u id/date/time."""
        ref, attr = c.source.split(".", 1)
        par = self.parent(t) if t.parent_table else None
        if par is not None and ref == par.id_column:
            src_t = par
        else:
            rc = next(x for x in t.columns if x.name == ref)
            src_t = self.table(rc.ref_table)
        src_c = next((x for x in src_t.columns if x.name == attr), None)
        if src_c is not None and src_c.kind == "copy":         # kopie kopie (rodič zkopíroval z entity)
            return self.copy_source(src_t, src_c)
        return src_t, src_c

    def has_time(self, t: Table) -> bool:
        while t.parent_table:
            t = self.table(t.parent_table)
        return bool(t.hour_profile)

    def column_names(self, t: Table) -> list[str]:
        base = [t.id_column]
        if t.kind == "fact":
            if t.parent_table and t.parent_table in [x.name for x in self.tables]:
                base.append(self.table(t.parent_table).id_column)
            base.append("date")
            if self.has_time(t):
                base.append("time")
        return base + [c.name for c in t.columns]

    def expected_rows(self, t: Table) -> float:
        """Hrubý odhad počtu řádků faktu (bez efektů) – na hlídání velikosti."""
        if t.parent_table:
            return self.expected_rows(self.table(t.parent_table)) * (t.per_parent_mean or 1)
        if t.per_table:
            ent = self.table(t.per_table)
            per_day = (t.per_row_daily_rate or 0) * (ent.rows or 0)
        else:
            per_day = t.daily_rows or 0
        wk = sum(t.weekday_profile) / 7 if t.weekday_profile else 1.0
        mo = sum(t.month_profile) / 12 if t.month_profile else 1.0
        return per_day * wk * mo * self.days

    # ------------------------------------------------------------------ validace
    def problems(self) -> list[str]:
        """Seznam chyb česky (prázdný = v pořádku). Nikdy nevyhodí výjimku – spec často píše LLM."""
        try:
            return self._problems()
        except Exception as e:                       # pojistka: neznámá kombinace chyb
            return [f"Svět je nekonzistentní ({type(e).__name__}: {e}). Zkontroluj odkazy mezi tabulkami a sloupci."]

    def _problems(self) -> list[str]:
        out: list[str] = []
        names = [t.name for t in self.tables]
        if not self.tables:
            return ["Svět nemá žádné tabulky."]
        if len(set(names)) != len(names):
            out.append("Názvy tabulek se opakují.")
        if not self.facts():
            out.append("Chybí aspoň jedna tabulka faktů (kind=fact) – bez ní nejsou žádná data v čase.")
        tables = {t.name: t for t in self.tables}
        for t in self.tables:
            p = f"Tabulka {t.name}"
            if not _IDENT.match(t.name):
                out.append(f"{p}: název musí být malými písmeny anglicky_s_podtržítky.")
            cols = self.column_names(t)
            if len(set(cols)) != len(cols):
                out.append(f"{p}: názvy sloupců se opakují ({', '.join(cols)}); 'date' a 'time' jsou u faktů vyhrazené.")
            for c in t.columns:
                if not _IDENT.match(c.name):
                    out.append(f"{p}.{c.name}: neplatný název sloupce.")
                out += [f"{p}.{c.name}: {m}" for m in _column_problems(c, t, tables)]
            if t.kind == "entity":
                if not t.rows:
                    out.append(f"{p}: entita potřebuje rows.")
                elif t.rows > MAX_ENTITY_ROWS:
                    out.append(f"{p}: nejvýš {MAX_ENTITY_ROWS} řádků.")
                for attr in ("active_from", "active_to"):
                    col = getattr(t, attr)
                    if col and not any(c.name == col and c.kind == "date" for c in t.columns):
                        out.append(f"{p}: {attr} musí být datumový sloupec této tabulky.")
                if t.ref_weight_column and not any(c.name == t.ref_weight_column and c.kind in ("number", "integer")
                                                   for c in t.columns):
                    out.append(f"{p}: ref_weight_column musí být číselný sloupec této tabulky.")
                if t.daily_rows or t.per_table or t.hour_profile:
                    out.append(f"{p}: entita nemá daily_rows/per_table/hour_profile (to patří faktům).")
            elif t.parent_table:
                par = tables.get(t.parent_table)
                if par is None or par.kind != "fact" or par.name == t.name:
                    out.append(f"{p}: parent_table musí být jiný fakt.")
                if t.per_parent_mean is None:
                    out.append(f"{p}: podřízený fakt potřebuje per_parent_mean (průměr řádků na řádek rodiče).")
                if t.daily_rows or t.per_table or t.hour_profile or t.weekday_profile or t.month_profile:
                    out.append(f"{p}: podřízený fakt nemá vlastní daily_rows/per_table/profily – počet a čas dědí z rodiče.")
            else:
                if t.per_table:
                    if t.per_table not in tables or tables[t.per_table].kind != "entity":
                        out.append(f"{p}: per_table musí být entita.")
                    if t.per_row_daily_rate is None:
                        out.append(f"{p}: s per_table je potřeba per_row_daily_rate.")
                    if not any(c.kind == "ref" and c.ref_table == t.per_table for c in t.columns):
                        out.append(f"{p}: s per_table musí mít sloupec typu ref na {t.per_table}.")
                elif t.daily_rows is None:
                    out.append(f"{p}: fakt potřebuje daily_rows, nebo per_table + per_row_daily_rate.")
                for attr, n in (("weekday_profile", 7), ("month_profile", 12), ("hour_profile", 24)):
                    v = getattr(t, attr)
                    if v is not None and (len(v) != n or min(v) < 0 or (attr == "hour_profile" and sum(v) <= 0)):
                        out.append(f"{p}: {attr} musí mít {n} nezáporných čísel.")
                if t.rows:
                    out.append(f"{p}: fakt nemá rows (počet určuje daily_rows).")
        if not out:
            total = sum(self.expected_rows(t) for t in self.facts())
            if total > MAX_FACT_ROWS:
                out.append(f"Odhadem {total:,.0f} řádků faktů – nejvýš {MAX_FACT_ROWS:,}; sniž daily_rows nebo období.")
        out += self._effect_problems(tables)
        for di in self.data_issues:
            if di.table not in tables:
                out.append(f"Chyba v datech: tabulka {di.table} neexistuje.")
                continue
            t = tables[di.table]
            if di.kind == "duplicate" and t.kind != "entity":
                out.append(f"Chyba v datech: duplicity jen u entit, ne u {t.name}.")
            if di.kind != "duplicate":
                col = next((c for c in t.columns if c.name == di.column), None)
                if col is None:
                    out.append(f"Chyba v datech: sloupec {di.table}.{di.column} neexistuje.")
                elif col.kind in ("ref", "formula") or di.column in (t.active_from, t.active_to):
                    out.append(f"Chyba v datech: {di.table}.{di.column} je klíč/vzorec/platnost – kazit jde jen popisné sloupce.")
                elif di.kind == "typo" and col.kind not in ("text", "category"):
                    out.append(f"Chyba v datech: překlepy jen v textových sloupcích, ne v {di.table}.{di.column}.")
        return out

    def _effect_problems(self, tables: dict[str, Table]) -> list[str]:
        out = []
        ids = [e.id for e in self.effects]
        if len(set(ids)) != len(ids):
            out.append("ID efektů se opakují.")
        for e in self.effects:
            p = f"Efekt {e.id}"
            t = tables.get(e.table)
            if t is None or t.kind != "fact":
                out.append(f"{p}: table musí být tabulka faktů.")
                continue
            if e.start and e.start > self.end or e.end and e.end < self.start:
                out.append(f"{p}: leží celý mimo období {self.start}–{self.end}.")
            if e.start and e.end and e.end < e.start:
                out.append(f"{p}: end je před start.")
            if e.kind in ("rate", "value") and e.factor is None:
                out.append(f"{p}: {e.kind} potřebuje factor.")
            col = next((c for c in t.columns if c.name == e.column), None) if e.column else None
            if e.kind == "value" and (col is None or col.kind not in ("number", "integer", "copy")):
                out.append(f"{p}: value potřebuje column = číselný sloupec faktu.")
            if e.kind == "share":
                if col is None or col.kind not in ("category", "bool"):
                    out.append(f"{p}: share potřebuje column = kategorii (nebo bool) faktu.")
                elif e.share_value is None or e.share is None:
                    out.append(f"{p}: share potřebuje share_value a share (0–1).")
                elif col.kind == "category" and e.share_value not in [c.value for c in col.choices or []]:
                    out.append(f"{p}: hodnota {e.share_value!r} není mezi kategoriemi {e.column}.")
            for w in e.where:
                msg = self.condition_problem(t, w, before=e.column if e.kind != "rate" else None)
                if msg:
                    out.append(f"{p}: {msg}")
        return out

    def condition_problem(self, t: Table, w: Condition, before: str | None = None) -> str | None:
        """Podmínka musí mířit na builtin, na sloupec faktu (u value/share jen na dřívější), nebo ref.attr."""
        if w.op in ("in", "between") and not w.values:
            return f"podmínka {w.column} {w.op} potřebuje values."
        if w.op not in ("in", "between") and w.value is None:
            return f"podmínka {w.column} {w.op} potřebuje value."
        if w.column in BUILTINS or (w.column == "time" and self.has_time(t)):
            return None
        names = [c.name for c in t.columns]
        if "." in w.column:
            ref, attr = w.column.split(".", 1)
            par = self.parent(t) if t.parent_table in [x.name for x in self.tables] else None
            if par is not None and ref == par.id_column:
                if attr not in self.column_names(par) and attr not in BUILTINS:
                    return f"{w.column}: rodič {par.name} nemá sloupec {attr}."
                return None
            rc = next((c for c in t.columns if c.name == ref and c.kind == "ref"), None)
            if rc is None:
                return f"{w.column}: {ref} není ref sloupec tabulky {t.name}."
            if rc.ref_table not in [x.name for x in self.tables]:
                return f"{w.column}: tabulka {rc.ref_table} neexistuje."
            ent = self.table(rc.ref_table)
            if attr not in self.column_names(ent):
                return f"{w.column}: entita {ent.name} nemá sloupec {attr}."
            col_name = ref
        else:
            if w.column not in names:
                return f"sloupec {w.column} v {t.name} neexistuje."
            col_name = w.column
        if before and col_name in names and before in names and names.index(col_name) >= names.index(before):
            return f"podmínka na {w.column} musí odkazovat na sloupec uvedený PŘED {before}."
        return None


def _column_problems(c: Column, t: Table, tables: dict[str, Table]) -> list[str]:
    out = []
    names = [x.name for x in t.columns]
    k = c.kind
    if c.cycle_values is not None:
        if t.kind != "entity":
            return ["cycle_values jen u entit."]
        if not c.cycle_values:
            return ["cycle_values nesmí být prázdné."]
        if k in ("number", "integer"):
            try:
                [float(x) for x in c.cycle_values]
            except ValueError:
                return ["cycle_values musí být čísla."]
        if k == "date":
            try:
                [date.fromisoformat(x) for x in c.cycle_values]
            except ValueError:
                return ["cycle_values musí být data RRRR-MM-DD."]
        if k == "ref" and c.ref_table in tables:
            return []                                # ID ověří generátor
        if k in ("category", "text", "number", "integer", "date", "ref", "bool"):
            return []
        return [f"cycle_values nejde u {k}."]
    if k == "ref":
        if c.ref_table not in tables or tables[c.ref_table].kind != "entity":
            out.append(f"ref_table {c.ref_table!r} musí být entita.")
        elif c.ref_table == t.name:
            out.append("odkaz sám na sebe není podporovaný.")
    elif k == "category":
        if not c.choices or sum(x.weight for x in c.choices) <= 0:
            out.append("category potřebuje choices s kladnými vahami.")
    elif k in ("number", "integer", "end_time"):
        if c.mean is None and not (c.min is not None and c.max is not None):
            out.append("potřebuje mean (a sd), nebo min a max.")
        if k == "end_time" and not (t.hour_profile or t.parent_table):
            out.append("end_time jen u faktu s hour_profile.")
    elif k == "bool":
        if c.p_true is None:
            out.append("bool potřebuje p_true.")
    elif k == "date":
        if t.kind != "entity":
            out.append("date sloupce jen u entit (fakta mají vestavěný sloupec date).")
        if c.after:
            if c.after not in names or names.index(c.after) >= names.index(c.name):
                out.append(f"after={c.after!r} musí být dřívější datumový sloupec.")
            if c.mean is None and not (c.min is not None and c.max is not None):
                out.append("date s after potřebuje mean/sd nebo min/max (dny).")
        if c.month_weights is not None and (len(c.month_weights) != 12 or sum(c.month_weights) <= 0):
            out.append("month_weights musí mít 12 nezáporných čísel.")
    elif k == "text":
        if c.text is None:
            out.append("text potřebuje text (generátor).")
    elif k == "copy":
        if t.kind != "fact":
            out.append("copy jen u faktů.")
        elif not c.source or "." not in c.source:
            out.append("copy potřebuje source ve tvaru ref_sloupec.atribut.")
        elif t.parent_table and t.parent_table in tables and c.source.split(".", 1)[0] == tables[t.parent_table].id_column:
            par = tables[t.parent_table]
            attr = c.source.split(".", 1)[1]
            if attr not in [x.name for x in par.columns] + ["date", "time", par.id_column]:
                out.append(f"source: rodič {par.name} nemá sloupec {attr}.")
        else:
            ref, attr = c.source.split(".", 1)
            rc = next((x for x in t.columns if x.name == ref and x.kind == "ref"), None)
            if rc is None or names.index(ref) >= names.index(c.name):
                out.append(f"source: {ref} musí být dřívější ref sloupec.")
            elif rc.ref_table in tables and attr not in [x.name for x in tables[rc.ref_table].columns] + [tables[rc.ref_table].id_column]:
                out.append(f"source: entita {rc.ref_table} nemá sloupec {attr}.")
    elif k == "time":
        out.append("time je u faktů s hour_profile vestavěný, nepřidávej ho jako sloupec.")
    elif k == "formula":
        try:
            used = formula_names(c.formula or "")
        except ValueError as e:
            return [str(e)]
        for n in used:
            if n not in names or names.index(n) >= names.index(c.name):
                out.append(f"formula: {n} musí být dřívější sloupec.")
    return out


# --------------------------------------------------------------------- bezpečné vzorce
_ALLOWED = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.USub,
            ast.Constant, ast.Name, ast.Load)


def formula_names(expr: str) -> list[str]:
    """Jména sloupců ve vzorci; povolené jen + − × ÷, čísla a jména (žádná volání)."""
    if not expr.strip():
        raise ValueError("prázdný vzorec")
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as e:
        raise ValueError(f"neplatný vzorec {expr!r}") from e
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED) or (isinstance(node, ast.Constant) and not isinstance(node.value, (int, float))):
            raise ValueError(f"vzorec {expr!r}: povoleno jen + − * / a čísla")
    return sorted({n.id for n in ast.walk(tree) if isinstance(n, ast.Name)})


def eval_formula(expr: str, env: dict):
    tree = ast.parse(expr, mode="eval")

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant):
            return n.value
        if isinstance(n, ast.Name):
            return env[n.id]
        if isinstance(n, ast.UnaryOp):
            return -ev(n.operand)
        a, b = ev(n.left), ev(n.right)
        return {ast.Add: lambda: a + b, ast.Sub: lambda: a - b, ast.Mult: lambda: a * b,
                ast.Div: lambda: a / b}[type(n.op)]()
    return ev(tree)
