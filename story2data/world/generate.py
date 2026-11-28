"""Generátor dat z WorldSpec.  Vlastník: Vojta.

Entity: řádky s pevným počtem, sloupce v pořadí (pozdější smí navazovat na dřívější).
Fakta (vektorizovaně přes celé období):
  1. horní mez B_d = Π max(1, f_e(d)) přes rate efekty CELÉHO světa (i příčin) – kontrafaktuál dostane
     stejnou mez, takže losuje úplně stejné kandidáty (common random numbers),
  2. počet kandidátů za den ~ Poisson(základ × týdenní × měsíční profil × B_d),
  3. každému kandidátovi se vylosuje čas a sloupce (každý sloupec vlastní stream pevné délky),
     value/share efekty upraví hodnoty hned po vzniku sloupce,
  4. kandidát se přijme s pravděpodobností Π f_e(d, řádek) / B_d a jen když všechny odkazované
     entity v ten den platí (active_from ≤ datum ≤ active_to).
Svět bez příčin se tak liší JEN tam, kde příčiny působí.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

import numpy as np
import pandas as pd

from story2data.rng import gen
from story2data.world.spec import Column, Condition, Effect, Table, WorldSpec, eval_formula

# ------------------------------------------------------------------ zásobníky textů
_FIRST_M = ["Jan", "Petr", "Tomáš", "Martin", "Jakub", "Lukáš", "David", "Ondřej", "Filip", "Michal", "Adam",
            "Vojtěch", "Matěj", "Daniel", "Josef", "Pavel", "Marek", "Jiří", "Karel", "Roman"]
_FIRST_F = ["Jana", "Petra", "Lucie", "Kateřina", "Tereza", "Eva", "Anna", "Klára", "Veronika", "Barbora",
            "Markéta", "Michaela", "Lenka", "Hana", "Zuzana", "Adéla", "Natálie", "Eliška", "Kristýna", "Martina"]
_LAST_M = ["Novák", "Svoboda", "Novotný", "Dvořák", "Černý", "Procházka", "Kučera", "Veselý", "Horák", "Němec",
           "Pokorný", "Marek", "Pospíšil", "Hájek", "Král", "Jelínek", "Růžička", "Beneš", "Fiala", "Sedláček"]
_LAST_F = ["Nováková", "Svobodová", "Novotná", "Dvořáková", "Černá", "Procházková", "Kučerová", "Veselá",
           "Horáková", "Němcová", "Pokorná", "Marková", "Pospíšilová", "Hájková", "Králová", "Jelínková",
           "Růžičková", "Benešová", "Fialová", "Sedláčková"]
_CITIES = ["Praha", "Brno", "Ostrava", "Plzeň", "Liberec", "Olomouc", "České Budějovice", "Hradec Králové",
           "Pardubice", "Ústí nad Labem", "Zlín", "Kladno", "Jihlava", "Opava", "Karlovy Vary", "Teplice"]
_STREETS = ["Hlavní", "Nádražní", "Školní", "Zahradní", "Masarykova", "Husova", "Palackého", "Komenského",
            "Lipová", "Polní", "Družstevní", "Sokolská", "Jiráskova", "Krátká", "Luční"]
_WORDS = ["alfa", "beta", "gama", "delta", "nova", "terra", "luna", "sol", "vita", "forte", "prima", "duo"]
_PRODUCT = ["Classic", "Premium", "Basic", "Plus", "Max", "Mini", "Eco", "Pro", "Select", "Original"]
_COMPANY = ["Alfa", "Beta", "Delta", "Nova", "Prima", "Terra", "Vita", "Forte", "Optima", "Sigma"]


def _ascii(s: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))


@dataclass
class Generated:
    tables: dict[str, pd.DataFrame]
    hours: dict[str, np.ndarray] = field(default_factory=dict)     # hodina řádku faktu (pro kontroly)


# ------------------------------------------------------------------ pomocné
def _draw_numeric(c: Column, g: np.random.Generator, n: int) -> np.ndarray:
    z = g.standard_normal(n)
    u = g.random(n)
    lo = c.min if c.min is not None else -np.inf
    hi = c.max if c.max is not None else np.inf
    if c.dist == "uniform" or c.mean is None:
        a = c.min if c.min is not None else 0.0
        b = c.max if c.max is not None else a + 1.0
        v = a + u * (b - a)
    elif c.dist == "lognormal":
        mean, sd = max(c.mean, 1e-9), (c.sd if c.sd is not None else c.mean * 0.5)
        s2 = np.log(1 + (sd / mean) ** 2)
        v = np.exp(np.log(mean) - s2 / 2 + np.sqrt(s2) * z)
    else:
        v = c.mean + (c.sd if c.sd is not None else abs(c.mean) * 0.2) * z
    v = np.clip(v, lo, hi)
    if c.kind == "integer":
        return np.round(v).astype(np.int64)
    return np.round(v, c.decimals if c.decimals is not None else 2)


def _weighted(g: np.random.Generator, weights: np.ndarray, n: int) -> np.ndarray:
    w = np.asarray(weights, dtype=float)
    cdf = np.cumsum(w / w.sum())
    return np.minimum(np.searchsorted(cdf, g.random(n), side="right"), len(w) - 1)


def _text(c: Column, g: np.random.Generator, n: int, row: dict) -> np.ndarray:
    female = g.random(n) < 0.5
    i1, i2, i3 = g.integers(0, 20, n), g.integers(0, 20, n), g.integers(0, 10_000, n)
    first = np.where(female, np.array(_FIRST_F, dtype=object)[i1], np.array(_FIRST_M, dtype=object)[i1])
    last = np.where(female, np.array(_LAST_F, dtype=object)[i2], np.array(_LAST_M, dtype=object)[i2])
    k = c.text
    if k == "person_name":
        return np.array([f"{a} {b}" for a, b in zip(first, last)], dtype=object)
    if k == "first_name":
        return first
    if k == "last_name":
        return last
    if k == "email":
        # z jména ve stejném řádku, pokud existuje (row = dosud vygenerované texty podle druhu generátoru)
        fn = row.get("first_name")
        ln = row.get("last_name")
        pn = row.get("person_name")
        if pn is not None:
            parts = [str(x).split(" ", 1) + [""] for x in pn]
            fn, ln = [p[0] for p in parts], [p[1] for p in parts]
        fn = fn if fn is not None else first
        ln = ln if ln is not None else last
        dom = np.array(["seznam.cz", "gmail.com", "email.cz", "centrum.cz", "outlook.com"], dtype=object)[i3 % 5]
        return np.array([f"{_ascii(a)}.{_ascii(b)}{x % 100}@{d}".replace(" ", "") for a, b, x, d in zip(fn, ln, i3, dom)],
                        dtype=object)
    if k == "phone":
        return np.array([f"+420 {600 + x % 200} {(x * 37) % 1000:03d} {(x * 91) % 1000:03d}" for x in i3], dtype=object)
    if k == "city":
        return np.array(_CITIES, dtype=object)[i3 % len(_CITIES)]
    if k == "street":
        return np.array([f"{_STREETS[x % len(_STREETS)]} {1 + x % 180}" for x in i3], dtype=object)
    if k == "company":
        return np.array([f"{_COMPANY[x % 10]} {['s.r.o.', 'a.s.', 'spol. s r.o.'][x % 3]}" for x in i3], dtype=object)
    if k == "product_name":
        return np.array([f"{(c.label or c.name).split()[0].capitalize()} {_PRODUCT[x % 10]} {x % 90 + 10}" for x in i3],
                        dtype=object)
    if k == "code":
        return np.array([f"{chr(65 + x % 26)}{chr(65 + (x // 26) % 26)}-{x % 1000:03d}" for x in i3], dtype=object)
    return np.array(_WORDS, dtype=object)[i3 % len(_WORDS)]


def _ids(prefix: str, n: int, start: int = 1) -> np.ndarray:
    width = max(4, len(str(start + n)))
    return np.array([f"{prefix}{i:0{width}d}" for i in range(start, start + n)], dtype=object)


def entity_order(spec: WorldSpec) -> list[Table]:
    """Entity seřazené tak, aby odkazovaná byla dřív. Cyklus -> ValueError."""
    ents = {t.name: t for t in spec.entities()}
    deps = {n: {c.ref_table for c in t.columns if c.kind == "ref"} for n, t in ents.items()}
    out, done = [], set()
    while len(out) < len(ents):
        ready = [n for n in ents if n not in done and deps[n] <= done]
        if not ready:
            raise ValueError("Entity na sebe odkazují dokola: " + ", ".join(sorted(set(ents) - done)))
        for n in sorted(ready):
            out.append(ents[n])
            done.add(n)
    return out


# ------------------------------------------------------------------ entity
def _entity(spec: WorldSpec, t: Table, frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    n = t.rows or 0
    data: dict[str, np.ndarray] = {t.id_column: _ids(t.id_prefix, n)}
    texts: dict[str, np.ndarray] = {}
    start = pd.Timestamp(spec.start)
    for c in t.columns:
        g = gen(spec.seed, f"world:{t.name}:{c.name}")
        if c.cycle_values:
            vals = np.array(c.cycle_values, dtype=object)[np.arange(n) % len(c.cycle_values)]
            if c.kind == "integer":
                vals = vals.astype(float).astype(np.int64)
            elif c.kind == "number":
                vals = vals.astype(float)
            elif c.kind == "date":
                vals = np.array([pd.Timestamp(x).date() for x in vals], dtype=object)
            elif c.kind == "bool":
                vals = np.array([str(x).lower() in ("true", "1", "ano") for x in vals])
            data[c.name] = vals
            continue
        if c.kind == "ref":
            target = frames[c.ref_table]
            idx = g.integers(0, len(target), n)
            data[c.name] = target.iloc[:, 0].to_numpy(dtype=object)[idx]
        elif c.kind == "category":
            vals = np.array([x.value for x in c.choices], dtype=object)
            data[c.name] = vals[_weighted(g, [x.weight for x in c.choices], n)]
        elif c.kind in ("number", "integer"):
            data[c.name] = _draw_numeric(c, g, n)
        elif c.kind == "bool":
            data[c.name] = g.random(n) < (c.p_true or 0)
        elif c.kind == "date":
            if c.after:
                base = pd.to_datetime(pd.Series(data[c.after]))
                off = _draw_numeric(c.model_copy(update={"kind": "integer"}), g, n)
                v = base + pd.to_timedelta(off, unit="D")
            else:
                lo = c.start_offset_days if c.start_offset_days is not None else -730
                hi = c.end_offset_days if c.end_offset_days is not None else spec.days - 1
                days = pd.date_range(start + timedelta(days=lo), start + timedelta(days=max(lo, hi)), freq="D")
                w = np.ones(len(days)) if not c.month_weights else np.array(c.month_weights, float)[days.month - 1]
                if w.sum() <= 0:
                    w = np.ones(len(days))
                v = pd.Series(days[_weighted(g, w, n)])
            v = np.array(v.dt.date.to_numpy(dtype=object), dtype=object)
            if c.null_pct:
                v[gen(spec.seed, f"world:{t.name}:{c.name}:null").random(n) < c.null_pct / 100] = None
            data[c.name] = v
        elif c.kind == "text":
            data[c.name] = _text(c, g, n, texts)
            texts.setdefault(c.text, data[c.name])
    return pd.DataFrame(data)


# ------------------------------------------------------------------ fakta
def _intensity_by_day(e: Effect, dates: pd.DatetimeIndex) -> np.ndarray:
    return np.array([e.intensity(d) for d in dates.date])


@dataclass
class _Cand:
    """Kandidáti jednoho faktu (před přijetím) – podřízená fakta se losují pro kandidáty rodiče (CRN)."""
    table: Table
    cols: dict
    day_idx: np.ndarray
    hours: np.ndarray | None
    keep: np.ndarray
    final_ids: np.ndarray | None = None        # ID po seřazení, None u nepřijatých
    parent: "_Cand | None" = None
    pidx: np.ndarray | None = None             # index kandidáta rodiče
    rank: np.ndarray | None = None             # pořadí přijatého kandidáta ve výsledné tabulce


def _resolve(spec: WorldSpec, cand: _Cand, col: str, frames: dict, dates: pd.DatetimeIndex) -> np.ndarray:
    t, cols, day_idx, hours = cand.table, cand.cols, cand.day_idx, cand.hours
    if col == "weekday":
        return dates.day_of_week.to_numpy()[day_idx]
    if col == "month":
        return dates.month.to_numpy()[day_idx]
    if col == "day":
        return day_idx
    if col == "date":
        return np.array([d.isoformat() for d in dates.date], dtype=object)[day_idx]
    if col == "hour":
        return hours if hours is not None else np.zeros(len(day_idx), dtype=int)
    if "." in col:
        ref, attr = col.split(".", 1)
        if cand.parent is not None and ref == cand.parent.table.id_column:
            return _resolve(spec, cand.parent, attr, frames, dates)[cand.pidx]
        rc = next(c for c in t.columns if c.name == ref)
        target = spec.table(rc.ref_table)
        if attr == target.id_column:
            return cols[ref]
        return frames[rc.ref_table].set_index(target.id_column)[attr].reindex(cols[ref]).to_numpy()
    return cols[col]


def _match(spec, cand: _Cand, conds: list[Condition], frames, dates) -> np.ndarray:
    m = np.ones(len(cand.day_idx), dtype=bool)
    for w in conds:
        v = np.asarray(_resolve(spec, cand, w.column, frames, dates))
        numeric = np.issubdtype(v.dtype, np.number) and not np.issubdtype(v.dtype, np.bool_)
        if w.column == "time":                               # minuty -> porovnání s "HH:MM"
            v = np.array([f"{int(x) // 60:02d}:{int(x) % 60:02d}" for x in v], dtype=object)
            numeric = False

        def cast(x):
            return float(x) if numeric else str(x)
        sv = v if numeric else np.array([str(x).lower() if isinstance(x, (bool, np.bool_)) else ("" if x is None else str(x))
                                         for x in v], dtype=object)
        if w.op == "eq":
            r = sv == cast(w.value)
        elif w.op == "ne":
            r = sv != cast(w.value)
        elif w.op == "in":
            r = np.isin(sv, [cast(x) for x in w.values])
        elif w.op == "between":
            lo, hi = cast(w.values[0]), cast(w.values[-1])
            r = (sv >= lo) & (sv <= hi)
        else:
            x = cast(w.value)
            r = {"lt": sv < x, "lte": sv <= x, "gt": sv > x, "gte": sv >= x}[w.op]
        m &= np.asarray(r, dtype=bool)
    return m


def rate_bounds(spec: WorldSpec, table: str) -> np.ndarray:
    """Horní mez násobku počtu řádků po dnech přes VŠECHNY rate efekty tabulky (pro CRN)."""
    dates = pd.date_range(spec.start, periods=spec.days, freq="D")
    b = np.ones(spec.days)
    for e in spec.effects:
        if e.table == table and e.kind == "rate":
            f = 1 + (e.factor - 1) * _intensity_by_day(e, dates)
            b *= np.maximum(1.0, f)
    return b


def fact_order(spec: WorldSpec) -> list[Table]:
    facts = {t.name: t for t in spec.facts()}
    out, done = [], set()
    while len(out) < len(facts):
        ready = [t for n, t in facts.items() if n not in done and (not t.parent_table or t.parent_table in done)]
        if not ready:
            raise ValueError("Podřízená fakta na sebe odkazují dokola.")
        for t in ready:
            out.append(t)
            done.add(t.name)
    return out


def _candidates(spec: WorldSpec, t: Table, frames: dict[str, pd.DataFrame], bounds: np.ndarray,
                parent: _Cand | None) -> _Cand:
    dates = pd.date_range(spec.start, periods=spec.days, freq="D")
    seed = spec.seed
    cols: dict[str, np.ndarray] = {}
    pidx = None
    if parent is not None:
        # počet podřízených řádků na kandidáta rodiče: 1 + Poisson(mean − 1), nejvýš per_parent_max
        g = gen(seed, f"world:{t.name}:n")
        k = 1 + g.poisson(max(0.0, (t.per_parent_mean or 1) - 1), len(parent.day_idx))
        k = np.minimum(k, t.per_parent_max or 20)
        pidx = np.repeat(np.arange(len(parent.day_idx)), k)
        day_idx = parent.day_idx[pidx]
        hours = parent.hours[pidx] if parent.hours is not None else None
        if "time" in parent.cols:
            cols["time"] = parent.cols["time"][pidx]
    else:
        if t.per_table:
            ent = frames[t.per_table]
            et = spec.table(t.per_table)
            w = ent[et.ref_weight_column].to_numpy(float) if et.ref_weight_column else np.ones(len(ent))
            base = (t.per_row_daily_rate or 0) * w.sum()
        else:
            base = t.daily_rows or 0
        wk = np.array(t.weekday_profile, float)[dates.day_of_week] if t.weekday_profile else np.ones(spec.days)
        mo = np.array(t.month_profile, float)[dates.month - 1] if t.month_profile else np.ones(spec.days)
        counts = gen(seed, f"world:{t.name}:n").poisson(base * wk * mo * bounds)
        day_idx = np.repeat(np.arange(spec.days), counts)
        hours = None
        if t.hour_profile:
            g = gen(seed, f"world:{t.name}:time")
            hours = _weighted(g, t.hour_profile, len(day_idx))
            cols["time"] = hours * 60 + g.integers(0, 60, len(day_idx))   # minuty od půlnoci
    n = len(day_idx)
    cand = _Cand(table=t, cols=cols, day_idx=day_idx, hours=hours, keep=np.ones(n, dtype=bool),
                 parent=parent, pidx=pidx)
    effects = [e for e in spec.effects if e.table == t.name]
    day_int = {e.id: _intensity_by_day(e, dates) for e in effects}
    refs_active: list[tuple[str, str]] = []                    # (sloupec, entita) s platností

    for c in t.columns:
        g = gen(seed, f"world:{t.name}:{c.name}")
        if c.kind == "ref":
            ent = frames[c.ref_table]
            et = spec.table(c.ref_table)
            w = ent[et.ref_weight_column].to_numpy(float) if et.ref_weight_column else np.ones(len(ent))
            if w.sum() <= 0:
                w = np.ones(len(ent))
            cols[c.name] = ent[et.id_column].to_numpy(dtype=object)[_weighted(g, w, n)]
            if et.active_from or et.active_to:
                refs_active.append((c.name, c.ref_table))
        elif c.kind == "copy":
            ref, attr = c.source.split(".", 1)
            if parent is not None and ref == parent.table.id_column:
                cols[c.name] = np.asarray(_resolve(spec, parent, attr, frames, dates))[pidx]
            else:
                rc = next(x for x in t.columns if x.name == ref)
                et = spec.table(rc.ref_table)
                cols[c.name] = frames[rc.ref_table].set_index(et.id_column)[attr].reindex(cols[ref]).to_numpy()
                src = next((x for x in et.columns if x.name == attr), None)
                if src is not None and src.kind == "ref":
                    tt = spec.table(src.ref_table)
                    if tt.active_from or tt.active_to:
                        refs_active.append((c.name, src.ref_table))
        elif c.kind == "category":
            vals = np.array([x.value for x in c.choices], dtype=object)
            cols[c.name] = vals[_weighted(g, [x.weight for x in c.choices], n)]
        elif c.kind in ("number", "integer"):
            cols[c.name] = _draw_numeric(c, g, n)
        elif c.kind == "bool":
            cols[c.name] = g.random(n) < (c.p_true or 0)
        elif c.kind == "text":
            cols[c.name] = _text(c, g, n, {})
        elif c.kind == "end_time":
            dur = _draw_numeric(c.model_copy(update={"kind": "integer", "min": max(c.min or 1, 1)}), g, n)
            cols[c.name] = np.minimum(cols["time"] + dur, 23 * 60 + 59)
        elif c.kind == "formula":
            env = {k: np.asarray(v, dtype=float) for k, v in cols.items() if k != "time" and np.asarray(v).dtype != object}
            cols[c.name] = np.round(np.asarray(eval_formula(c.formula, env), dtype=float), c.decimals if c.decimals is not None else 2)
        # value / share efekty na tento sloupec (podmínky jen na dřívější sloupce)
        for e in effects:
            if e.column != c.name or e.kind == "rate":
                continue
            inten = day_int[e.id][day_idx]
            m = _match(spec, cand, e.where, frames, dates) & (inten > 0)
            if e.kind == "value":
                f = 1 + (e.factor - 1) * inten
                v = np.asarray(cols[c.name], dtype=float)
                v = np.where(m, v * f, v)
                cols[c.name] = np.round(v).astype(np.int64) if c.kind == "integer" else np.round(v, c.decimals if c.decimals is not None else 2)
            else:
                cols[c.name] = _apply_share(c, e, cols[c.name], m, inten, gen(seed, f"world:share:{e.id}").random((2, n)))

    # přijetí: rate efekty, platnost entit, přijatý rodič
    p = np.ones(n)
    for e in effects:
        if e.kind != "rate":
            continue
        inten = day_int[e.id][day_idx]
        m = _match(spec, cand, e.where, frames, dates) & (inten > 0)
        p = np.where(m, p * (1 + (e.factor - 1) * inten), p)
    p = p / bounds[day_idx]
    keep = gen(seed, f"world:{t.name}:accept").random(n) < p
    if parent is not None:
        keep &= parent.keep[pidx]
    day_dates = dates.date
    for col, ent_name in refs_active:
        et = spec.table(ent_name)
        ent = frames[ent_name].set_index(et.id_column)
        d = pd.to_datetime(pd.Series(day_dates[day_idx]))
        ok = np.ones(n, dtype=bool)
        if et.active_from:
            af = pd.to_datetime(pd.Series(ent[et.active_from].reindex(cols[col]).to_numpy()))
            ok &= ~(af > d).to_numpy()
        if et.active_to:
            at = pd.to_datetime(pd.Series(ent[et.active_to].reindex(cols[col]).to_numpy()))
            ok &= ~(at < d).to_numpy()
        keep &= ok
    cand.keep = keep
    return cand


def _finalize(spec: WorldSpec, cand: _Cand) -> tuple[pd.DataFrame, np.ndarray]:
    """Přijaté kandidáty -> tabulka seřazená podle data/času (podřízené podle rodiče), s ID."""
    t, keep = cand.table, cand.keep
    dates = pd.date_range(spec.start, periods=spec.days, freq="D").date
    kept = np.nonzero(keep)[0]
    out: dict[str, np.ndarray] = {}
    if cand.parent is not None:
        out[cand.parent.table.id_column] = cand.parent.final_ids[cand.pidx[kept]]
    out["date"] = dates[cand.day_idx[kept]]
    has_time = "time" in cand.cols
    if has_time:
        out["time"] = cand.cols["time"][kept]
    for c in t.columns:
        out[c.name] = np.asarray(cand.cols[c.name])[kept]
    df = pd.DataFrame(out)
    if cand.parent is not None:
        # pořadí rodiče, uvnitř pořadí vzniku
        order = np.lexsort((np.arange(len(kept)), _rank_of(cand.parent, cand.pidx[kept])))
    else:
        order = np.lexsort((df["time"].to_numpy() if has_time else np.zeros(len(df)), cand.day_idx[kept]))
    df = df.iloc[order].reset_index(drop=True)
    kept_sorted = kept[order]
    for c in t.columns:                                      # minuty -> HH:MM
        if c.kind == "end_time":
            df[c.name] = [f"{m // 60:02d}:{m % 60:02d}" for m in df[c.name].astype(int)]
    if has_time:
        df["time"] = [f"{m // 60:02d}:{m % 60:02d}" for m in df["time"].astype(int)]
    ids = _ids(t.id_prefix, len(df))
    df.insert(0, t.id_column, ids)
    cand.final_ids = np.full(len(keep), None, dtype=object)
    cand.final_ids[kept_sorted] = ids
    cand.rank = np.full(len(keep), -1, dtype=np.int64)
    cand.rank[kept_sorted] = np.arange(len(kept_sorted))
    hours = cand.hours[kept_sorted] if cand.hours is not None else np.array([], dtype=int)
    return df, hours


def _rank_of(cand: _Cand, idx: np.ndarray) -> np.ndarray:
    return cand.rank[idx]


def _apply_share(c: Column, e: Effect, values: np.ndarray, m: np.ndarray, inten: np.ndarray, u: np.ndarray) -> np.ndarray:
    """Podíl kategorie `share_value` v řádcích `m` posune k `share` (s intenzitou)."""
    if c.kind == "bool":
        target_val, others, weights = (str(e.share_value).lower() in ("true", "1", "ano")), None, None
        is_t = values == target_val
        p0 = c.p_true or 0
    else:
        target_val = e.share_value
        is_t = values == target_val
        total = sum(x.weight for x in c.choices)
        p0 = next(x.weight for x in c.choices if x.value == target_val) / total
        others = [x for x in c.choices if x.value != target_val]
        weights = np.array([x.weight for x in others], float)
    s = p0 + (e.share - p0) * inten
    out = values.copy()
    up = m & ~is_t & (s > p0) & (u[0] < (s - p0) / max(1e-9, 1 - p0))
    down = m & is_t & (s < p0) & (u[0] < (p0 - s) / max(1e-9, p0))
    out[up] = target_val
    if down.any():
        if c.kind == "bool":
            out[down] = not target_val
        elif len(others):
            cdf = np.cumsum(weights / weights.sum())
            pick = np.minimum(np.searchsorted(cdf, u[1][down], side="right"), len(others) - 1)
            out[down] = np.array([x.value for x in others], dtype=object)[pick]
    return out


# ------------------------------------------------------------------ veřejné API
def generate(spec: WorldSpec, bound_spec: WorldSpec | None = None) -> Generated:
    """Všechny tabulky světa. `bound_spec` = svět, ze kterého se počítají horní meze (pro kontrafaktuál
    se předá původní svět, aby kandidáti byli shodní)."""
    bound_spec = bound_spec or spec
    frames: dict[str, pd.DataFrame] = {}
    for t in entity_order(spec):
        frames[t.name] = _entity(spec, t, frames)
    hours, cands = {}, {}
    for t in fact_order(spec):
        parent = cands.get(t.parent_table) if t.parent_table else None
        cand = _candidates(spec, t, frames, rate_bounds(bound_spec, t.name), parent)
        frames[t.name], hours[t.name] = _finalize(spec, cand)
        cands[t.name] = cand
    ordered = {t.name: frames[t.name] for t in spec.tables}
    return Generated(tables=ordered, hours=hours)
