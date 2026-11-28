"""Analytika nad obecným světem ve STEJNÉM tvaru jako u sítě prodejen.  Vlastník: Vojta.

Stránky Průzkum dat a Mapa (komponenty Verdict, Decomposition, Traces, Truth, DataMap) tak ukazují svět
z libovolného oboru beze změny vzhledu. Co je „tržba“, „region“ nebo „kategorie“, se odvodí z datového
modelu – nikdy z efektů (příčin), aby analýza neviděla skrytou pravdu:

- hlavní metrika = součet peněžního sloupce faktu (amount, price, total…), jinak počet řádků
  největší tabulky událostí;
- skupiny pro rozklad = textové sloupce hlavního faktu s 2–30 hodnotami (pobočka, typ…) a kategoriální
  atributy odkazovaných entit (segment člena…);
- zlomy hledá stejná detekce jako u sítě prodejen (analytics.changepoint.detect, týdny po–ne, jen celé);
- stopy = ostatní tabulky událostí (počty) a číselné sloupce hlavního faktu (průměry);
- hypotézy = nejsilnější zlomy po skupinách a stopách (důkaz pro / proti: síla, směr, časová shoda se
  zlomem celku). Pravda (efekty) se čte jen v truth() a counterfactual() – pro „Vyhodnotit analýzu“.
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import asdict, dataclass

import pandas as pd

from story2data.analytics.changepoint import Changepoint, detect
from story2data.world.spec import WorldSpec

MONEY = re.compile(r"amount|price|total|revenue|sales|cena|castka|částka|trzb|tržb|platb|fee|cost|sum", re.I)
BUILTIN = {"weekday", "month", "hour", "day", "date", "time"}
MAX_GROUPS = 30            # víc hodnot = identifikátor, ne skupina
MAX_LOCALIZED = 25
MAX_HYPOTHESES = 6
SYMPTOM_LAG_DAYS = 21
MAP_ITEMS = 150


# ------------------------------------------------------------------ co je metrika a co skupina
@dataclass
class Metric:
    table: str
    column: str | None      # None = počet řádků
    label: str              # „Tržby“, „Výpůjčky“
    money: bool


@dataclass
class Dim:
    key: str                # „branch_id“, „member_id.segment“
    label: str              # „Pobočky“, „Segment (Členové)“
    select: str             # SQL výraz pro skupinu
    join: str               # případný JOIN


def _numeric(spec: WorldSpec, table: str) -> list[str]:
    from story2data.world.pipeline import _numeric_columns
    return _numeric_columns(spec, table)


def main_metric(spec: WorldSpec) -> Metric:
    for t in spec.facts():
        num = _numeric(spec, t.name)
        if num and MONEY.search(num[0]):          # první číselný sloupec = ten, který má i svět bez příčin
            return Metric(t.name, num[0], "Tržby", True)
    top = [t for t in spec.facts() if not t.parent_table] or spec.facts()
    t = max(top, key=spec.expected_rows)
    return Metric(t.name, None, t.label or t.name, False)


def _label(spec: WorldSpec, table: str, column: str) -> str:
    t = spec.table(table)
    c = next((x for x in t.columns if x.name == column), None)
    if c is not None and c.kind == "ref":
        return spec.table(c.ref_table).label or c.ref_table
    return (c.label if c is not None and c.label else column).capitalize()


def dims(spec: WorldSpec, conn: sqlite3.Connection, table: str) -> list[Dim]:
    t = spec.table(table)
    out: list[Dim] = []
    skip = {t.id_column, "date", "time"} | {c.name for c in t.columns if c.kind in ("end_time", "date", "bool")}
    for col in spec.column_names(t):
        if col in skip or col in _numeric(spec, table):
            continue
        n = conn.execute(f'SELECT COUNT(DISTINCT "{col}") FROM "{table}"').fetchone()[0]
        if 2 <= n <= MAX_GROUPS:
            out.append(Dim(col, _label(spec, table, col), f'f."{col}"', ""))
    # kategoriální atributy velkých odkazovaných entit (segment člena, žánr knihy…)
    for c in t.columns:
        if c.kind != "ref":
            continue
        ent = spec.table(c.ref_table)
        if (ent.rows or 0) <= MAX_GROUPS:
            continue
        copied = {x.source for x in t.columns if x.kind == "copy"}
        for a in ent.columns:
            if f"{c.name}.{a.name}" in copied:      # už je ve faktu jako zkopírovaný sloupec
                continue
            if a.kind == "category" and len(a.choices or []) <= MAX_GROUPS:
                out.append(Dim(f"{c.name}.{a.name}", f"{(a.label or a.name).capitalize()} ({ent.label or ent.name})",
                               f'e_{c.name}."{a.name}"',
                               f'JOIN "{ent.name}" e_{c.name} ON e_{c.name}."{ent.id_column}" = f."{c.name}"'))
    return out


def names(spec: WorldSpec, conn: sqlite3.Connection) -> dict[str, str]:
    """ID -> název z vlastních tabulek světa (pozorovatelná data)."""
    out: dict[str, str] = {}
    for t in spec.entities():
        col = next((c.name for c in t.columns if c.name in ("name", "full_name", "title")), None) \
            or next((c.name for c in t.columns if c.kind == "text" and c.text in ("person_name", "product_name", "company_name", "word")), None)
        if col and (t.rows or 0) <= 5000:
            out.update({str(i): str(n) for i, n in conn.execute(f'SELECT "{t.id_column}", "{col}" FROM "{t.name}"')})
    return out


# ------------------------------------------------------------------ týdny
def _weeks(spec: WorldSpec) -> list[str]:
    days = pd.date_range(spec.start, periods=spec.days, freq="D")
    mondays = days[days.day_of_week == 0]
    return [d.date().isoformat() for d in mondays if d + pd.Timedelta(days=6) <= days[-1]]


def _frame(conn: sqlite3.Connection, table: str, value: str, dim: Dim | None = None) -> pd.DataFrame:
    grp = dim.select if dim else "'total'"
    join = dim.join if dim else ""
    return pd.read_sql_query(
        f"SELECT date(f.date, '-6 days', 'weekday 1') AS period, {grp} AS grp, {value} AS v, COUNT(*) AS n "
        f'FROM "{table}" f {join} GROUP BY period, grp', conn)


def normal_level(spec: WorldSpec, conn: sqlite3.Connection, table: str) -> pd.Series:
    """Očekávaná týdenní úroveň tabulky bez jakékoli události (průměr 1): běžná sezónnost oboru z datového
    modelu (profil dnů v týdnu a měsíců) × počet platných záznamů entity, ze které fakt vzniká (aktivní
    členové podle data registrace a zrušení – pozorovatelné v datech). Řady se jí dělí, aby se jako zlom
    nehlásil lednový boom nebo letní útlum, ale změna proti normálu. Efekty (příčiny) se nečtou."""
    t = spec.table(table)
    while t.parent_table:
        t = spec.table(t.parent_table)
    dates = pd.date_range(spec.start, periods=spec.days, freq="D")
    level = pd.Series(1.0, index=dates)
    if t.weekday_profile:
        level *= pd.Series(t.weekday_profile, dtype=float).to_numpy()[dates.day_of_week]
    if t.month_profile:
        level *= pd.Series(t.month_profile, dtype=float).to_numpy()[dates.month - 1]
    if t.per_table:
        ent = spec.table(t.per_table)
        if ent.active_from or ent.active_to:
            q = lambda col: f'"{col}"' if col else "NULL"                    # noqa: E731
            rows = pd.read_sql_query(f'SELECT {q(ent.active_from)} AS a, {q(ent.active_to)} AS b, '
                                     f'{q(ent.ref_weight_column) if ent.ref_weight_column else 1} AS w FROM "{ent.name}"', conn)
            a = pd.to_datetime(rows["a"], errors="coerce").fillna(dates[0])
            b = pd.to_datetime(rows["b"], errors="coerce").fillna(dates[-1] + pd.Timedelta(days=1))
            active = pd.Series(0.0, index=dates)
            for start, end, weight in zip(a, b, rows["w"].astype(float)):
                active[(dates >= start) & (dates < end)] += weight
            level *= active.to_numpy()
    week = (dates - pd.to_timedelta(dates.day_of_week, unit="D")).strftime("%Y-%m-%d")
    weekly = level.groupby(week).sum()
    return weekly / weekly.mean() if weekly.mean() > 0 else weekly * 0 + 1


def _value(m: Metric) -> str:
    return f'SUM(f."{m.column}")' if m.column else "COUNT(*)"


def decompose(spec: WorldSpec, conn: sqlite3.Connection, by: str = "total") -> list[dict]:
    """DecompRow jako u sítě prodejen: revenue = hlavní metrika, visitors = transactions = počet záznamů,
    avg_basket = metrika na záznam, conversion se u obecného světa nepočítá (0)."""
    m = main_metric(spec)
    dim = None if by == "total" else next((d for d in dims(spec, conn, m.table) if d.key == by), None)
    if by != "total" and dim is None:
        raise KeyError(by)
    df = _frame(conn, m.table, _value(m), dim)
    weeks = _weeks(spec)
    df = df[df["period"].isin(weeks) & df["grp"].notna()]
    return [{"period": r.period, "group": str(r.grp), "revenue": round(float(r.v or 0), 2), "visitors": int(r.n),
             "transactions": int(r.n), "conversion": 0.0, "avg_basket": round(float(r.v or 0) / r.n, 2) if r.n else 0.0}
            for r in df.sort_values(["period", "grp"]).itertuples()]


def _series(df: pd.DataFrame, weeks: list[str], how: str, level: pd.Series | None = None) -> dict[str, pd.Series]:
    """{skupina: týdenní řada}; how = 'sum' (chybějící týden = 0) | 'mean' (chybějící = prázdno).
    level = normální úroveň (normal_level) – součty se jí dělí, takže řada je „proti normálu“."""
    out = {}
    for grp, part in df[df["period"].isin(weeks)].groupby("grp"):
        s = part.set_index("period")["v"].reindex(weeks, fill_value=0.0 if how == "sum" else None).astype(float)
        if level is not None and how == "sum":
            s = s / level.reindex(weeks).replace(0, float("nan"))
        out[str(grp)] = s
    return out


# ------------------------------------------------------------------ vyšetřování
SETTLE_WEEKS = 8           # po zlomu se nová úroveň usadí; další zlom se hledá proti ní


def detect_all(s: pd.Series, metric: str, group: str, limit: int = 3) -> list[Changepoint]:
    """Víc zlomů v jedné řadě: obecný svět mívá kulisu (léto, sezóna) i příčinu v jednom roce. Po nalezeném
    zlomu se hledá znovu od jeho začátku + SETTLE_WEEKS (baseline = nová úroveň). Stejná detekce jako u sítě
    prodejen (analytics.changepoint.detect), jen opakovaně."""
    out, rest = [], s.dropna()
    if (rest > 0).any():            # skupina vznikla až během období (nová pobočka): řada začíná prvním nenulovým týdnem
        rest = rest[rest.index >= rest[rest > 0].index[0]]
    while len(out) < limit and (cp := detect(rest, metric, group)):
        out.append(cp)
        rest = rest[rest.index >= (pd.Timestamp(cp.date) + pd.Timedelta(weeks=SETTLE_WEEKS)).strftime("%Y-%m-%d")]
    return out


def _points(s: pd.Series) -> list[dict]:
    return [{"date": d, "value": round(float(v), 4)} for d, v in s.dropna().items()]


def investigate(spec: WorldSpec, conn: sqlite3.Connection) -> dict:
    m = main_metric(spec)
    weeks = _weeks(spec)
    nm = names(spec, conn)
    label = lambda g: nm.get(g, g)                                  # noqa: E731
    level = normal_level(spec, conn, m.table)
    total = _series(_frame(conn, m.table, _value(m)), weeks, "sum", level).get("total")
    if total is None:
        return {"symptom": None, "localized": [], "mechanisms": [], "hypotheses": [], "series": {}}
    found = detect_all(total, "revenue", "total")
    symptom = max(found, key=lambda c: c.score) if found else None

    localized: list[Changepoint] = []
    dim_of: dict[str, Dim] = {}
    for d in dims(spec, conn, m.table):
        frame = _frame(conn, m.table, _value(m), d)
        counts = frame.assign(v=frame["n"])
        for metric, src in (("revenue", frame), ("visitors", counts)) if m.column else (("revenue", frame),):
            for grp, s in _series(src, weeks, "sum", level).items():
                for cp in detect_all(s, metric, grp):
                    localized.append(cp)
                    dim_of[grp] = d
    localized.sort(key=lambda c: -c.score)

    mechanisms: list[Changepoint] = []
    series: dict[str, list[dict]] = {}
    trace_label: dict[str, str] = {}
    for t in spec.facts():
        if t.name == m.table:
            continue
        trace_label[t.name] = t.label or t.name
        lvl = normal_level(spec, conn, t.name)
        tot = _series(_frame(conn, t.name, "COUNT(*)"), weeks, "sum", lvl)["total"]
        series[f"{t.name}|total"] = _points(tot)
        mechanisms += detect_all(tot, t.name, "total")
        for d in dims(spec, conn, t.name)[:3]:
            for grp, s in _series(_frame(conn, t.name, "COUNT(*)", d), weeks, "sum", lvl).items():
                for cp in detect_all(s, t.name, grp):
                    mechanisms.append(cp)
                    series[f"{t.name}|{grp}"] = _points(s)
                    dim_of.setdefault(grp, d)
    for col in _numeric(spec, m.table):
        if col == m.column:
            continue
        key = f"{m.table}.{col}"
        trace_label[key] = f"{_label(spec, m.table, col)} (průměr)"
        frame = _frame(conn, m.table, f'AVG(f."{col}")')
        s = _series(frame, weeks, "mean")["total"]
        series[f"{key}|total"] = _points(s)
        mechanisms += detect_all(s, key, "total")
    mechanisms.sort(key=lambda c: -c.score)

    metric_label = {"revenue": m.label.lower(), "visitors": "počet záznamů", **trace_label}
    hyps = _hypotheses(found, localized, mechanisms, metric_label, label, dim_of)
    return {"symptom": asdict(symptom) if symptom else None,
            "localized": [asdict(c) for c in localized[:MAX_LOCALIZED]],
            "mechanisms": [asdict(c) for c in mechanisms], "hypotheses": hyps, "series": series}


def _pct(c: Changepoint) -> str:
    return f"{'+' if c.magnitude_pct > 0 else '−' if c.magnitude_pct < 0 else ''}{abs(c.magnitude_pct):.1f} %".replace(".", ",")


def _hypotheses(totals, localized, mechanisms, metric_label, label, dim_of) -> list[dict]:
    """Jedna hypotéza na místo/stopu se zlomem: „pokles v X“. Pevné váhy, nelaďí se podle scénářů:
    síla zlomu + velikost změny + časová shoda s některým zlomem celku (totals)."""
    seen, out = set(), []
    for cp in sorted([*localized, *mechanisms], key=lambda c: -c.score):
        key = (cp.direction, cp.group if cp.group != "total" else cp.metric, cp.date[:7])
        if key in seen:
            continue
        seen.add(key)
        what = metric_label.get(cp.metric, cp.metric)
        where = "" if cp.group == "total" else f" – {dim_of[cp.group].label.lower()}: {label(cp.group)}" if cp.group in dim_of else f" – {label(cp.group)}"
        pro, con = [f"{what.capitalize()}{where} se od {cp.date} změnily o {_pct(cp)} proti dřívější úrovni."], []
        score = 0.35 + min(0.25, (cp.score - 5) / 80) + min(0.2, abs(cp.magnitude_pct) / 150)
        near = min(totals, key=lambda t: abs((pd.Timestamp(cp.date) - pd.Timestamp(t.date)).days), default=None)
        if near is not None:
            lag = (pd.Timestamp(cp.date) - pd.Timestamp(near.date)).days
            if abs(lag) <= SYMPTOM_LAG_DAYS and cp.direction == near.direction:
                pro.append(f"Shoduje se se zlomem celku ({_pct(near)} od {near.date}, {abs(lag)} dní {'po' if lag >= 0 else 'před'}).")
                score += 0.2
            elif abs(lag) > SYMPTOM_LAG_DAYS:
                con.append(f"Celek se v té době trvale nezlomil (nejbližší zlom celku {near.date}).")
                score -= 0.1
        elif totals == []:
            con.append("Hlavní metrika celkem se trvale nezměnila, jde jen o lokální posun.")
        out.append({"cause": f"{cp.direction}:{cp.metric}", "entity": None if cp.group == "total" else cp.group,
                    "support": pro, "against": con, "score": round(max(0.0, min(1.0, score)), 2), "date": cp.date})
    if not totals:
        out.append({"cause": "none", "entity": None, "support": ["V hlavní metrice není trvalý zlom (stejná detekce jako u sítě prodejen)."],
                    "against": [f"Lokální změny: {', '.join(label(c.group) for c in localized[:3])}."] if localized else [], "score": 0.9})
    out.sort(key=lambda h: -h["score"])
    return out[:MAX_HYPOTHESES]


def labels(spec: WorldSpec, conn: sqlite3.Connection) -> dict:
    """Popisky pro komponenty (co je metrika, jaké jsou skupiny, jak se jmenují stopy a příčiny)."""
    m = main_metric(spec)
    causes = {"none": "Nic mimořádného"}
    metric_label = {"revenue": m.label.lower(), "visitors": "počet záznamů"}
    for t in spec.facts():
        if t.name != m.table:
            metric_label[t.name] = (t.label or t.name).lower()
    for col in _numeric(spec, m.table):
        if col != m.column:
            metric_label[f"{m.table}.{col}"] = f"{_label(spec, m.table, col).lower()} (průměr)"
    for key, text in metric_label.items():
        causes[f"down:{key}"] = f"Pokles: {text}"
        causes[f"up:{key}"] = f"Nárůst: {text}"
    return {
        "metric": m.label, "money": m.money, "table": m.table,
        "count_label": f"Počet: {(spec.table(m.table).label or m.table).lower()}",
        "groups": [{"value": d.key, "label": d.label} for d in dims(spec, conn, m.table)],
        "metric_labels": metric_label, "causes": causes,
        "traces": [{"key": k, "title": v.capitalize()} for k, v in metric_label.items() if k not in ("revenue", "visitors")],
    }


# ------------------------------------------------------------------ pravda (jen pro vyhodnocení)
def _entity(e) -> str | None:
    for w in e.where:
        if w.column.split(".")[-1] in BUILTIN or w.op not in ("eq", "in"):
            continue
        return w.value if w.op == "eq" else (w.values or [None])[0]
    return None


def truth_events(spec: WorldSpec) -> list[dict]:
    """Efekty světa ve tvaru událostí sítě prodejen (eventAreas, Vyhodnotit analýzu). metric = klíč metriky,
    kterou efekt zasahuje (jako v hypotézách „down:<metric>“): hlavní fakt = revenue, jinak název tabulky."""
    main = main_metric(spec).table
    return [{"event_id": e.id, "type": e.label, "role": e.role, "start_date": (e.start or spec.start).isoformat(),
             "end_date": e.end.isoformat() if e.end else None, "entity": _entity(e), "table": e.table,
             "metric": "revenue" if e.table == main else e.table, "params": {}}
            for e in spec.effects]


def counterfactual(spec: WorldSpec, daily: pd.DataFrame) -> list[dict]:
    """CounterfactualRow (by=total) z denní pravdy hlavní metriky."""
    m = main_metric(spec)
    d = daily[daily["table"] == m.table]
    a, c = (d["sum_actual"], d["sum_cf"]) if m.column else (d["rows_actual"], d["rows_cf"])
    return [{"date": day, "group": "total", "revenue_actual": round(float(x), 2), "revenue_cf": round(float(y), 2),
             "gap_abs": round(float(x - y), 2), "gap_pct": round(float((x - y) / y * 100), 2) if y else 0.0}
            for day, x, y in zip(d["date"], a, c)]


# ------------------------------------------------------------------ mapa
def _copied_ref(spec: WorldSpec, t, col: str):
    """Zkopírovaný odkaz (branch_id = member_id.home_branch_id) -> entita, na kterou ukazuje (pobočky)."""
    c = next((x for x in t.columns if x.name == col and x.kind == "copy"), None)
    if c is None or "." not in (c.source or ""):
        return None
    ref, attr = c.source.split(".", 1)
    src = next((x for x in t.columns if x.name == ref and x.kind == "ref"), None)
    target = next((x for x in spec.table(src.ref_table).columns if x.name == attr), None) if src else None
    return spec.table(target.ref_table) if target is not None and target.kind == "ref" else None


def graph(spec: WorldSpec, conn: sqlite3.Connection) -> dict:
    """DataGraph sítě prodejen nad světem: „region“ = nejmenší odkazovaná entita (pobočky), „product“ =
    největší odkazovaná entita (top položky podle metriky), „category“ = její kategoriální atribut."""
    m = main_metric(spec)
    fact = spec.table(m.table)
    refs = [c for c in fact.columns if c.kind == "ref"]
    copies = [c for c in fact.columns if c.kind == "copy" and c.source and "." in c.source]
    if not refs:
        return {"nodes": [], "links": [], "labels": {}}
    nm = names(spec, conn)
    value = f'SUM(f."{m.column}")' if m.column else "COUNT(*)"
    small = lambda name: (spec.table(name).rows or 0) <= MAX_GROUPS               # noqa: E731
    big = [c for c in refs if not small(c.ref_table)]
    item = max(big or refs, key=lambda c: spec.table(c.ref_table).rows or 0)
    item_t = spec.table(item.ref_table)
    join_i = f'JOIN "{item_t.name}" i ON i."{item_t.id_column}" = f."{item.name}"'
    # „region“ = malá entita (pobočky): odkaz faktu, zkopírovaný odkaz, nebo odkaz položky (domovská pobočka člena)
    hub_sql, hub_t = None, None
    if (c := next((c for c in refs if small(c.ref_table) and c is not item), None)) is not None:
        hub_sql, hub_t = f'f."{c.name}"', spec.table(c.ref_table)
    elif (c := next((c for c in copies if _copied_ref(spec, fact, c.name) is not None), None)) is not None:
        hub_sql, hub_t = f'f."{c.name}"', _copied_ref(spec, fact, c.name)
    elif (c := next((c for c in item_t.columns if c.kind == "ref" and small(c.ref_table)), None)) is not None:
        hub_sql, hub_t = f'i."{c.name}"', spec.table(c.ref_table)
    cat_col = next((a.name for a in item_t.columns if a.kind == "category" and 2 <= len(a.choices or []) <= 10), None)
    labels = {"product": item_t.label or item_t.name}
    tables = {"product": item_t.name, "category": item_t.name}
    nodes, links = [], []
    if cat_col:
        labels["category"] = _label(spec, item_t.name, cat_col)
        for v, rev in conn.execute(f'SELECT i."{cat_col}", {value} FROM "{m.table}" f {join_i} GROUP BY 1'):
            nodes.append({"id": f"cat:{v}", "type": "category", "name": str(v), "category": f"cat:{v}", "revenue": float(rev or 0)})
    if hub_sql:
        labels["region"] = hub_t.label or hub_t.name
        tables["region"] = hub_t.name
        for v, rev in conn.execute(f'SELECT {hub_sql}, {value} FROM "{m.table}" f {join_i} GROUP BY 1'):
            nodes.append({"id": str(v), "type": "region", "name": nm.get(str(v), str(v)), "category": None, "revenue": float(rev or 0)})
        if cat_col:
            for h, v, rev in conn.execute(f'SELECT {hub_sql}, i."{cat_col}", {value} FROM "{m.table}" f {join_i} GROUP BY 1, 2'):
                links.append({"source": str(h), "target": f"cat:{v}", "type": "region_category", "revenue": float(rev or 0)})
    top = conn.execute(f'SELECT f."{item.name}", {value} AS v FROM "{m.table}" f GROUP BY 1 ORDER BY v DESC LIMIT {MAP_ITEMS}').fetchall()
    cats = dict(conn.execute(f'SELECT "{item_t.id_column}", "{cat_col}" FROM "{item_t.name}"').fetchall()) if cat_col else {}
    for i, rev in top:
        cat = f"cat:{cats[i]}" if i in cats else None
        nodes.append({"id": str(i), "type": "product", "name": nm.get(str(i), str(i)), "category": cat, "revenue": float(rev or 0)})
        if cat:
            links.append({"source": str(i), "target": cat, "type": "product_category", "revenue": float(rev or 0)})
    return {"nodes": nodes, "links": links, "labels": labels, "tables": tables, "metric": m.label, "money": m.money}


# ------------------------------------------------------------------ připravené pohledy a graf z textu
def _week_sql(col: str) -> str:
    return f"date({col}, '-' || ((CAST(strftime('%w', {col}) AS INTEGER) + 6) % 7) || ' days')"


def view_specs(spec: WorldSpec, conn: sqlite3.Connection) -> list[dict]:
    """Jedna role „Přehled“: hlavní metrika v čase a po skupinách, ostatní tabulky událostí v čase.
    Jen celé týdny (po–ne) uvnitř období; místo ID poboček jejich názvy."""
    m = main_metric(spec)
    unit = "Kč" if m.money else "záznamů"
    val = f'ROUND(SUM(f."{m.column}"))' if m.column else "COUNT(*)"
    w = _week_sql("f.date")
    weeks = _weeks(spec)
    full = f"f.date BETWEEN '{weeks[0]}' AND date('{weeks[-1]}', '+6 days')" if weeks else "1"
    fact = spec.table(m.table)

    def label_sql(d: Dim) -> tuple[str, str]:
        """Skupina čitelně: odkaz na entitu s názvem -> název (JOIN), jinak hodnota."""
        c = next((x for x in fact.columns if x.name == d.key and x.kind == "ref"), None)
        ent = spec.table(c.ref_table) if c is not None else _copied_ref(spec, fact, d.key)
        col = next((x.name for x in ent.columns if x.name in ("name", "title") or x.text in ("company_name", "product_name")), None) if ent else None
        if ent is None or col is None:
            return d.select, d.join
        return f'n."{col}"', f'{d.join} LEFT JOIN "{ent.name}" n ON n."{ent.id_column}" = {d.select}'

    out = [{"id": "w_total", "title": f"{m.label} po týdnech", "description": "Součet za týden.", "chart_type": "line",
            "sql": f'SELECT {w} AS tyden, {val} AS hodnota FROM "{m.table}" f WHERE {full} GROUP BY tyden ORDER BY tyden',
            "x": "tyden", "y": ["hodnota"], "series": None, "y_label": unit}]
    for d in dims(spec, conn, m.table)[:3]:
        sel, join = label_sql(d)
        out.append({"id": f"w_{d.key}", "title": f"{m.label} podle: {d.label.lower()}", "description": "Součet za týden po skupinách.",
                    "chart_type": "line", "sql": f'SELECT {w} AS tyden, {sel} AS skupina, {val} AS hodnota FROM "{m.table}" f {join} '
                                                  f"WHERE {full} GROUP BY tyden, skupina ORDER BY tyden",
                    "x": "tyden", "y": ["hodnota"], "series": "skupina", "y_label": unit})
        out.append({"id": f"b_{d.key}", "title": f"{m.label} celkem podle: {d.label.lower()}", "description": "Součet za celé období.",
                    "chart_type": "bar", "sql": f'SELECT {sel} AS skupina, {val} AS hodnota FROM "{m.table}" f {join} '
                                                 f"GROUP BY skupina ORDER BY hodnota DESC LIMIT 20",
                    "x": "skupina", "y": ["hodnota"], "series": None, "y_label": unit})
    for t in spec.facts():
        if t.name != m.table and not t.parent_table:
            out.append({"id": f"w_{t.name}", "title": f"{t.label or t.name} po týdnech", "description": "Počet záznamů za týden.",
                        "chart_type": "line", "sql": f'SELECT {w} AS tyden, COUNT(*) AS pocet FROM "{t.name}" f WHERE {full} GROUP BY tyden ORDER BY tyden',
                        "x": "tyden", "y": ["pocet"], "series": None, "y_label": "záznamů"})
    return out


def views(spec: WorldSpec, conn: sqlite3.Connection) -> list[dict]:
    from story2data.data.views import UnsafeSQL, run_sql
    out = []
    for v in view_specs(spec, conn):
        try:
            out.append({**v, "rows": run_sql(conn, v["sql"]), "error": None})
        except (sqlite3.Error, UnsafeSQL) as e:
            out.append({**v, "rows": [], "error": str(e)})
    return out


def schema_text(spec: WorldSpec, conn: sqlite3.Connection) -> str:
    lines = []
    for t in spec.tables:
        cols = ", ".join(f'{r[1]} {r[2]}' for r in conn.execute(f'PRAGMA table_info("{t.name}")'))
        fks = [f"{c.name} -> {c.ref_table}" for c in t.columns if c.kind == "ref"] + ([f"{spec.table(t.parent_table).id_column} -> {t.parent_table}"] if t.parent_table else [])
        lines.append(f"- {t.name} ({t.label or ''}): {cols}" + (f"  [FK: {'; '.join(fks)}]" if fks else ""))
    return "\n".join(lines)


# ------------------------------------------------------------------ Lab: porovnání a křivka dopadu
def _totals(spec: WorldSpec, tables: dict[str, pd.DataFrame]) -> dict:
    """Hlavní metrika celkem a po týdnech + počty řádků faktů (z tabulek v paměti)."""
    m = main_metric(spec)
    df = tables[m.table]
    vals = pd.to_numeric(df[m.column], errors="coerce") if m.column else pd.Series(1.0, index=df.index)
    dates = pd.to_datetime(df["date"])
    week = (dates - pd.to_timedelta(dates.dt.day_of_week, unit="D")).dt.strftime("%Y-%m-%d")
    weekly = vals.groupby(week).sum().reindex(_weeks(spec)).fillna(0.0)
    return {"metric": float(vals.sum()), "rows": len(df), "weekly": weekly,
            "facts": {t.name: len(tables[t.name]) for t in spec.facts()}}


def compare(spec_a: WorldSpec, conn_a: sqlite3.Connection, spec_b: WorldSpec, conn_b: sqlite3.Connection) -> dict:
    """CompareResult sítě prodejen: ukazatele A vs B + týdenní hlavní metrika obou běhů."""
    def read(spec, conn):
        return {t.name: pd.read_sql_query(f'SELECT * FROM "{t.name}"', conn) for t in spec.facts()}
    ta, tb = _totals(spec_a, read(spec_a, conn_a)), _totals(spec_b, read(spec_b, conn_b))
    m = main_metric(spec_a)
    rows = [(f"{m.label} celkem", ta["metric"], tb["metric"])]
    rows += [(f"Počet: {(t.label or t.name).lower()}", ta["facts"][t.name], tb["facts"].get(t.name, 0)) for t in spec_a.facts()
             if m.column or t.name != m.table]          # počet hlavní tabulky = metrika, nezdvojovat
    if m.column:
        rows.append(("Průměr na záznam", ta["metric"] / max(1, ta["rows"]), tb["metric"] / max(1, tb["rows"])))
    metrics = [{"name": n, "a": round(a, 2), "b": round(b, 2), "diff": round(b - a, 2),
                "diff_pct": round((b - a) / a * 100, 2) if a else 0.0} for n, a, b in rows]
    revenue = [{"period": p, "a": round(float(ta["weekly"].get(p, 0)), 2), "b": round(float(tb["weekly"].get(p, 0)), 2)}
               for p in _weeks(spec_a)]
    return {"metrics": metrics, "revenue": revenue}


def _with(spec: WorldSpec, effect_id: str, field: str, value: float) -> WorldSpec:
    s = spec.model_copy(deep=True)
    e = next(x for x in s.effects if x.id == effect_id)
    if field == "start_day":
        e.start = spec.start + pd.Timedelta(days=int(value)).to_pytimedelta()
    elif e.kind == "share":
        e.share = max(0.0, min(1.0, value / 100))
    else:
        e.factor = max(0.0, value / 100)
    return s


def sweep(spec: WorldSpec, effect_id: str, field: str, values: list[float], seeds: int = 1) -> dict:
    """SweepResult sítě prodejen: jedna páka jednoho efektu (síla v % nebo začátek ve dnech), dopad na hlavní
    metriku proti stejnému světu bez tohoto efektu. Stejná náhoda: všechny varianty mají společnou horní mez."""
    from story2data.world.generate import generate
    e = next((x for x in spec.effects if x.id == effect_id), None)
    if e is None:
        raise ValueError(f"Neznámý efekt: {effect_id}")
    if field not in ("strength", "start_day"):
        raise ValueError(f"Neznámá páka: {field}")
    original = (((e.start or spec.start) - spec.start).days if field == "start_day"
                else (e.share * 100 if e.kind == "share" else (e.factor if e.factor is not None else 1) * 100))
    bound = spec if field == "start_day" or e.kind != "rate" else _with(spec, effect_id, "strength", max([original, 100.0, *values]))
    points = []
    impacts: dict[float, list[float]] = {v: [] for v in values}
    last: dict[float, dict] = {}
    for k in range(seeds):
        seeded = lambda s: s.model_copy(update={"seed": spec.seed + k})      # noqa: E731
        without = spec.model_copy(deep=True)
        without.effects = [x for x in without.effects if x.id != effect_id]
        base = _totals(spec, generate(seeded(without), bound_spec=seeded(bound)).tables)["metric"]
        for v in values:
            t = _totals(spec, generate(seeded(_with(spec, effect_id, field, v)), bound_spec=seeded(bound)).tables)
            impacts[v].append((t["metric"] - base) / base * 100 if base else 0.0)
            last[v] = t
    for v in values:
        arr = sorted(impacts[v])
        q = lambda p: float(arr[min(len(arr) - 1, int(round(p * (len(arr) - 1))))])     # noqa: E731
        t = last[v]
        points.append({"value": v, "impact_pct": {"p10": round(q(0.1), 2), "p50": round(q(0.5), 2), "p90": round(q(0.9), 2)},
                       "metrics": {"revenue": round(t["metric"], 2), "visitors": t["rows"], "conversion": 0.0,
                                   "avg_basket": round(t["metric"] / max(1, t["rows"]), 2), "stockout_days": 0, "complaints": 0}})
    return {"event_id": effect_id, "field": field, "original": round(original, 2), "seeds": seeds, "points": points}
