"""Nezávislý audit realističnosti datasetu Story2Data.

Záměrně NEPOUŽÍVÁ nic z balíčku story2data (ani validate.py, ani checks.json, ani _truth/).
Čte jen runs/<id>/dataset.sqlite a scenario.json (scénář jen jako zadání: co má být v datech vidět).

Použití:  python3 scripts/audit_data.py runs/<id> [runs/<id2> ...] [--out audit_out]
Výstup:   <out>/<run_id>.json  +  souhrn na stdout.
Úrovně:   FAIL = chyba/nesmysl, WARN = podezřelé/nerealistické, INFO = jen popis.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

# Dny, kdy mají v ČR obchody nad 200 m² ze zákona zavřeno (zákon 223/2016 Sb.), pro roky 2025–2026.
CZ_CLOSED = {
    "2025-01-01", "2025-04-21", "2025-05-08", "2025-09-28", "2025-10-28", "2025-12-25", "2025-12-26",
    "2026-01-01", "2026-04-06", "2026-05-08", "2026-09-28", "2026-10-28", "2026-12-25", "2026-12-26",
}


class Audit:
    def __init__(self, run_dir: Path):
        self.run = run_dir
        self.con = sqlite3.connect(run_dir / "dataset.sqlite")
        self.sc = json.loads((run_dir / "scenario.json").read_text())
        self.findings: list[dict] = []
        self.tables = {r[0] for r in self.con.execute("select name from sqlite_master where type='table'")}

    # ---- helpers -------------------------------------------------------
    def q(self, sql: str) -> pd.DataFrame:
        return pd.read_sql_query(sql, self.con)

    def v(self, sql: str):
        return self.con.execute(sql).fetchone()[0]

    def add(self, area: str, level: str, name: str, detail: str, **data):
        self.findings.append({"area": area, "level": level, "check": name, "detail": detail, **data})

    # ---- 0. období -------------------------------------------------------
    def period(self):
        p = self.sc["period"]
        self.start = date.fromisoformat(p["start"])
        self.days = int(p["days"])
        self.dates = [(self.start + timedelta(d)).isoformat() for d in range(self.days)]
        self.end = self.dates[-1]

    # ---- A. MEZERY / ÚPLNOST --------------------------------------------
    def gaps(self):
        A = "A. mezery"
        n_st = self.v("select count(*) from stores")
        n_pr = self.v("select count(*) from products")
        # A1: každý obchod má návštěvnost na každý den
        got = self.v("select count(*) from store_visits_daily")
        exp = n_st * self.days
        miss = self.q(f"""select s.store_id, count(v.date) n from stores s left join store_visits_daily v
                          on v.store_id=s.store_id group by s.store_id having n<{self.days}""")
        self.add(A, "FAIL" if got < exp else "INFO", "Návštěvnost: kompletní mřížka obchod×den",
                 f"{got}/{exp} řádků; obchodů s chybějícími dny: {len(miss)}",
                 stores=miss.to_dict("records")[:10])
        # A2: inventář kompletní
        got = self.v("select count(*) from inventory_daily")
        exp = n_st * n_pr * self.days
        self.add(A, "FAIL" if got != exp else "INFO", "Sklad: kompletní mřížka obchod×produkt×den",
                 f"{got}/{exp} řádků")
        # A3: dny bez prodeje na obchodě
        d = self.q("select date, store_id, count(*) n, sum(total_amount) rev from transactions group by 1,2")
        grid = pd.MultiIndex.from_product([self.dates, self.q("select store_id from stores").store_id],
                                          names=["date", "store_id"])
        d = d.set_index(["date", "store_id"]).reindex(grid).reset_index()
        zero = d[d.n.isna()]
        zero_hol = zero[zero.date.isin(CZ_CLOSED)]
        zero_bad = zero[~zero.date.isin(CZ_CLOSED)]
        self.add(A, "WARN" if len(zero_bad) else "INFO", "Dny bez jediné účtenky (obchod×den) mimo zavírací svátky",
                 f"{len(zero_bad)} z {len(d)} (+ {len(zero_hol)} ve svátek = správně zavřeno); "
                 f"po obchodech: {zero_bad.groupby('store_id').size().to_dict()}",
                 sample=zero_bad[["date", "store_id"]].head(10).to_dict("records"))
        self.store_day = d.fillna({"n": 0, "rev": 0})
        # A4: propady obratu sítě (< 40 % mediánu) – mezery, které nejsou nulové
        net = self.store_day.groupby("date").rev.sum()
        med = net.rolling(28, center=True, min_periods=7).median()
        drops = net[(net < 0.4 * med) & ~net.index.isin(CZ_CLOSED)]
        self.add(A, "WARN" if len(drops) else "INFO", "Dny s obratem sítě < 40 % klouzavého mediánu (mimo svátky)",
                 f"{len(drops)} dní: {list(drops.index[:15])}")
        # A5: NULLy po sloupcích
        nulls = []
        for t in sorted(self.tables - {"sqlite_stat1", "sqlite_stat4"}):
            cols = [r[1] for r in self.con.execute(f"pragma table_info({t})")]
            n = self.v(f"select count(*) from {t}")
            if not n:
                continue
            expr = ",".join(f"sum({c} is null)" for c in cols)
            row = self.con.execute(f"select {expr} from {t}").fetchone()
            for c, k in zip(cols, row):
                if k:
                    nulls.append({"table": t, "col": c, "null_pct": round(100 * k / n, 2)})
        want = (self.sc.get("data_issues") or {}).get("missing_values_pct", 0)
        crit = [x for x in nulls if x["table"] != "complaints" and x["col"] in ("date", "store_id", "product_id", "transaction_id", "po_id",
                                                  "unit_price", "qty", "total_amount", "delivery_id")]
        self.add(A, "WARN" if crit else "INFO", "Chybějící hodnoty (NULL) po sloupcích",
                 f"scénář chce {want} % chyb; nalezeno ve {len(nulls)} sloupcích, z toho klíčových {len(crit)}: "
                 + ", ".join(f"{x['table']}.{x['col']} {x['null_pct']} %" for x in nulls),
                 nulls=nulls)
        # A6: nikdy neprodané produkty, neaktivní zákazníci, dodavatelé bez objednávek
        never = self.v("select count(*) from products where product_id not in (select distinct product_id from transaction_items)")
        inactive = self.v("select count(*) from customers where customer_id not in (select distinct customer_id from transactions where customer_id is not null)")
        sup0 = self.v("select count(*) from suppliers where supplier_id not in (select distinct supplier_id from products)")
        self.add(A, "WARN" if never or sup0 else "INFO", "Nevyužité kmenové záznamy",
                 f"produkty nikdy neprodané: {never}; zákazníci bez nákupu: {inactive}/{self.v('select count(*) from customers')}; dodavatelé bez produktů: {sup0}")
        # A7: kadence průzkumu cen konkurence
        cd = self.q("select distinct check_date from competitor_price_checks order by 1").check_date
        if len(cd) > 1:
            gaps = pd.to_datetime(cd).diff().dt.days.dropna().value_counts().to_dict()
            self.add(A, "INFO" if len(gaps) == 1 else "WARN", "Pravidelnost průzkumu cen konkurence",
                     f"rozestupy (dny: počet) {gaps}")

    # ---- B. ČASOVÁ A LOGICKÁ NÁVAZNOST ----------------------------------
    def logic(self):
        B = "B. logika"
        # B1: obchod otevřen až po prvním prodeji
        bad = self.q("""select s.store_id, s.opened_date, min(t.date) first_tx from stores s join transactions t
                        using(store_id) group by 1 having first_tx < s.opened_date""")
        self.add(B, "FAIL" if len(bad) else "INFO", "Obchod prodává před datem otevření", f"{len(bad)} obchodů",
                 rows=bad.to_dict("records"))
        # B2: zákazník nakupuje / hodnotí / stěžuje si před registrací
        for t, col in (("transactions", "date"), ("nps_surveys", "date"), ("complaints", "date")):
            n = self.v(f"""select count(*) from {t} x join customers c using(customer_id) where x.{col} < c.joined_date""")
            tot = self.v(f"select count(*) from {t} where customer_id is not null")
            self.add(B, "FAIL" if n else "INFO", f"{t}: zákazník před datem registrace",
                     f"{n}/{tot} ({100*n/max(tot,1):.2f} %)")
        # B3: registrace v budoucnosti
        n = self.v(f"select count(*) from customers where joined_date > '{self.end}'")
        self.add(B, "FAIL" if n else "INFO", "Zákazník registrovaný po konci období", f"{n}")
        # B4: dodávky – víc než objednáno, dodávka bez objednávky, víc dodávek na PO
        over = self.v("select count(*) from deliveries d join purchase_orders p using(po_id) where d.qty_delivered > p.qty_ordered")
        multi = self.v("select count(*) from (select po_id from deliveries group by 1 having count(*)>1)")
        nodel = self.v(f"""select count(*) from purchase_orders where po_id not in (select po_id from deliveries)
                          and promised_date < date('{self.end}','-14 day')""")
        zero = self.v("select count(*) from deliveries where qty_delivered<=0")
        self.add(B, "WARN" if over or nodel or zero else "INFO", "Objednávky a dodávky",
                 f"dodáno > objednáno: {over}; PO s více dodávkami: {multi}; PO nikdy nedodané (splatné >14 dní před koncem): {nodel}; nulové dodávky: {zero}")
        # B5: faktura před dodávkou, faktura od jiného dodavatele
        n1 = self.v("select count(*) from supplier_invoices i join deliveries d using(delivery_id) where i.invoice_date < d.delivered_date")
        n2 = self.v("""select count(*) from supplier_invoices i join deliveries d using(delivery_id) join purchase_orders p using(po_id)
                       where i.supplier_id <> p.supplier_id""")
        n3 = self.v("""select count(*) from purchase_orders p join products r using(product_id) where p.supplier_id <> r.supplier_id""")
        self.add(B, "FAIL" if n1 or n2 or n3 else "INFO", "Faktury a dodavatelé sedí",
                 f"faktura před dodáním: {n1}; faktura od jiného dodavatele než PO: {n2}; PO u jiného dodavatele než má produkt: {n3}")
        # B6: zákazník nakupuje mimo domovskou prodejnu
        r = self.q("""select avg(t.store_id = c.home_store_id) home, count(*) n from transactions t join customers c using(customer_id)""")
        share = float(r.home[0])
        self.add(B, "WARN" if share > 0.995 or share < 0.5 else "INFO", "Podíl nákupů v domovské prodejně",
                 f"{100*share:.1f} % (realisticky ~70–90 %, 100 % = nikdo necestuje)")
        # B7: NPS / stížnost od zákazníka, který na té prodejně nikdy nenakoupil
        for t in ("nps_surveys", "complaints"):
            n = self.v(f"""select count(*) from {t} x where customer_id is not null and not exists
                          (select 1 from transactions t where t.customer_id=x.customer_id and t.store_id=x.store_id and t.date<=x.date)""")
            tot = self.v(f"select count(*) from {t} where customer_id is not null")
            self.add(B, "WARN" if n / max(tot, 1) > 0.05 else "INFO", f"{t}: zákazník na prodejně (do té doby) nenakoupil",
                     f"{n}/{tot} ({100*n/max(tot,1):.1f} %)")
        # B8: stížnost na nedostupnost, když bylo zboží skladem
        reasons = self.q("select reason, count(*) n from complaints group by 1").set_index("reason").n.to_dict()
        self.complaint_reasons = reasons
        oos_key = next((k for k in reasons if k and ("stock" in k or "availab" in k or "out" in k)), None)
        if oos_key:
            # stížnost může přijít se zpožděním -> hledáme vyprodání v posledních 10 dnech
            r = self.q(f"""select count(*) n, sum(not exists (select 1 from inventory_daily i where i.store_id=c.store_id
                             and i.product_id=c.product_id and i.date between date(c.date,'-10 day') and c.date
                             and i.stock_close=0)) nostock
                           from complaints c where c.reason='{oos_key}' and c.product_id is not null""")
            tot = self.v(f"select count(*) from complaints where reason='{oos_key}'")
            withp = int(r.n[0])
            bad = int(r.nostock[0] or 0)
            self.add(B, "WARN" if withp and bad / withp > 0.05 else "INFO",
                     f"Stížnost '{oos_key}' bez vyprodání v posledních 10 dnech",
                     f"{bad}/{withp} s uvedeným produktem; bez produktu: {tot-withp}")

    # ---- C. REALISTICKÉ ROZDĚLENÍ ---------------------------------------
    def realism(self):
        C = "C. realismus"
        # C1: košík
        b = self.q("select n_items, total_amount from transactions")
        self.add(C, "INFO", "Účtenka: počet položek a útrata",
                 f"položek medián {b.n_items.median():.0f} (p95 {b.n_items.quantile(.95):.0f}, max {b.n_items.max()}), "
                 f"útrata medián {b.total_amount.median():.0f} Kč (p5 {b.total_amount.quantile(.05):.0f}, p95 {b.total_amount.quantile(.95):.0f}, max {b.total_amount.max():.0f})",
                 n_items_hist=b.n_items.value_counts().sort_index().head(15).to_dict())
        if b.n_items.nunique() <= 3:
            self.add(C, "WARN", "Účtenka: málo variability v počtu položek", f"jen {b.n_items.nunique()} různých hodnot")
        q = self.q("select qty, count(*) n from transaction_items group by 1 order by 1")
        share1 = q.n[q.qty == 1].sum() / q.n.sum()
        self.add(C, "WARN" if q.qty.max() > 50 or share1 > 0.9 else "INFO", f"Množství na řádku účtenky ({share1:.0%} řádků je 1 ks)",
                 f"rozložení {dict(zip(q.qty.head(10), q.n.head(10)))}; max {q.qty.max()}")
        # C2: marže
        m = self.q("select product_id, name, unit_price, unit_cost, 1-unit_cost/unit_price margin from products")
        bad = m[(m.unit_cost >= m.unit_price) | (m.unit_price <= 0)]
        self.add(C, "FAIL" if len(bad) else ("WARN" if m.margin.min() < .05 or m.margin.max() > .7 else "INFO"),
                 "Marže produktů (1 − nákup/prodej)",
                 f"min {m.margin.min():.0%}, medián {m.margin.median():.0%}, max {m.margin.max():.0%}; prodej pod nákupem: {len(bad)}")
        dup = m.name.duplicated().sum()
        self.add(C, "WARN" if dup else "INFO", "Duplicitní názvy produktů", f"{dup}",
                 examples=m[m.name.duplicated(keep=False)].sort_values("name").head(8)[["product_id", "name"]].to_dict("records"))
        # C3: konverze návštěvníci → nákupy
        cv = self.q("""select v.store_id, v.date, v.visitors, coalesce(t.n,0) n from store_visits_daily v left join
                       (select store_id,date,count(*) n from transactions group by 1,2) t using(store_id,date)""")
        cv["conv"] = cv.n / cv.visitors.replace(0, np.nan)
        s = cv.groupby("store_id").conv.mean()
        self.add(C, "WARN" if s.max() > .97 or s.min() < .2 or cv.conv.std() < 0.01 or (len(s) > 2 and s.max() - s.min() < 0.03) else "INFO",
                 "Konverze návštěvník → účtenka",
                 f"průměr {cv.conv.mean():.0%}, po obchodech {s.min():.0%}–{s.max():.0%}, denní sm. odch. {cv.conv.std():.3f}")
        # C4: týdenní sezónnost
        sd = self.store_day.copy()
        sd["dow"] = pd.to_datetime(sd.date).dt.dayofweek
        dow = sd.groupby("dow").rev.mean()
        ratio = dow.max() / dow.min() if dow.min() > 0 else np.inf
        self.add(C, "WARN" if ratio < 1.05 else "INFO", "Týdenní rytmus obratu (max/min den v týdnu)",
                 f"{ratio:.2f}× ; po–ne index {(dow/dow.mean()).round(2).tolist()}")
        # C5: svátky – obchody > 200 m² mají ze zákona zavřeno
        hol = [d for d in self.dates if d in CZ_CLOSED]
        if hol:
            r = self.q(f"""select t.date, count(*) n from transactions t join stores s using(store_id)
                           where s.size_m2>200 and t.date in ({",".join(repr(h) for h in hol)}) group by 1""")
            self.add(C, "WARN" if len(r) else "INFO", "Prodej ve státní svátek, kdy mají velké obchody zavřeno",
                     f"svátků v období: {len(hol)}; dní s prodejem: {len(r)} ({dict(zip(r.date, r.n))})")
        # C6: obrat vs. velikost prodejny
        st = self.q("select store_id, size_m2 from stores").merge(
            self.store_day.groupby("store_id").rev.sum().rename("rev").reset_index())
        st["rev_m2_year"] = st.rev / st.size_m2 * 365 / self.days
        corr = st[["size_m2", "rev"]].corr().iloc[0, 1] if len(st) > 2 else np.nan
        self.add(C, "WARN" if (corr < 0.3 or corr > 0.97) else "INFO", "Obrat vs. velikost prodejny" + (" – až příliš dokonalá závislost" if corr > 0.97 else ""),
                 f"korelace {corr:.2f}; tržba/m²/rok {st.rev_m2_year.min():,.0f}–{st.rev_m2_year.max():,.0f} Kč "
                 f"(orientačně: kamenný potravinový retail spíš ~10^5 Kč/m²/rok, neověřený odhad)")
        # C7: vyprodáno / přezásobeno
        inv = self.q("""select avg(stock_close=0) oos, avg(stock_open) avg_stock, avg(sold) avg_sold from inventory_daily""")
        cover = inv.avg_stock[0] / max(inv.avg_sold[0], 1e-9)
        self.add(C, "WARN" if inv.oos[0] > .10 or inv.oos[0] == 0 or cover > 60 else "INFO", "Dostupnost zboží",
                 f"vyprodáno na konci dne {inv.oos[0]:.1%} (běžně 3–8 %); zásoba ≈ {cover:.1f} dne prodeje")
        # C7b: přizpůsobuje se zásoba poptávce? (dny krytí po obchodech a měsících)
        cov = self.q("""select store_id, substr(date,1,7) m, avg(stock_open) st, avg(sold) so from inventory_daily group by 1,2""")
        cov["days"] = cov.st / cov.so.replace(0, np.nan)
        worst = cov.sort_values("days", ascending=False).head(5)
        self.add(C, "WARN" if cov.days.max() > 30 else "INFO", "Přezásobení: dny krytí zásobou (obchod×měsíc)",
                 f"medián {cov.days.median():.1f} d, max {cov.days.max():.1f} d; nejhorší: "
                 + ", ".join(f"{r.store_id} {r.m}: {r.days:.0f} d" for r in worst.itertuples()))
        # C8: dodací lhůty vs. deklarovaná spolehlivost
        lt = self.q("""select p.supplier_id, s.base_lead_time_days base, s.reliability_rating rel,
                       julianday(d.delivered_date)-julianday(p.order_date) lt,
                       julianday(d.delivered_date)-julianday(p.promised_date) late
                       from deliveries d join purchase_orders p using(po_id) join suppliers s using(supplier_id)""")
        g = lt.groupby("supplier_id").agg(base=("base", "first"), rel=("rel", "first"), lt=("lt", "mean"),
                                          on_time=("late", lambda x: (x <= 0).mean()))
        g["gap"] = (g.on_time - g.rel).abs()
        delayed = {e["params"].get("supplier_id") for e in self.sc.get("events", []) if e["type"] == "supplier_delay"}
        diff = self.sc.get("difficulty", "medium")
        tol = {"easy": .10, "medium": .10, "hard": .20}.get(diff, .15)
        bad = g[(g.gap > tol) & ~g.index.isin(delayed)]
        self.add(C, "WARN" if len(bad) else "INFO",
                 f"Dodavatelé: deklarovaná spolehlivost vs. skutečná včasnost (obtížnost {diff}, "
                 f"bez dodavatelů se zpožděním ze scénáře {sorted(x for x in delayed if x)})",
                 "; ".join(f"{i}: rating {r['rel']:.2f} / včas {r['on_time']:.2f}, lhůta {r['lt']:.1f} d (základ {r['base']})" for i, r in g.iterrows()))
        # C9: frekvence nákupů na zákazníka
        f = self.q("select customer_id, count(*) n from transactions where customer_id is not null group by 1")
        anon = self.v("select avg(customer_id is null) from transactions")
        per_week = f.n.median() / (self.days / 7)
        self.add(C, "WARN" if per_week > 4 else "INFO", "Nákupní frekvence věrnostního zákazníka",
                 f"medián {per_week:.1f} nákupů/týden, max {f.n.max()/(self.days/7):.1f}/týden; anonymních účtenek {anon:.0%}")
        # C10: NPS
        n = self.q("select score from nps_surveys").score
        nps = 100 * ((n >= 9).mean() - (n <= 6).mean())
        h = n.value_counts()
        spike0 = h.get(0, 0) > 3 * max(h.get(1, 0), h.get(2, 0), 1)
        self.add(C, "WARN" if n.nunique() < 6 or spike0 else "INFO", "NPS rozložení" + (" – nepřirozená špička na 0" if spike0 else ""),
                 f"NPS {nps:.0f}, průměr {n.mean():.1f}, hodnot {n.nunique()} různých; histogram {n.value_counts().sort_index().to_dict()}")
        # C11: stížnosti – míra a pestrost textů
        tx = self.v("select count(*) from transactions")
        c = self.q("select text from complaints")
        uniq = c.text.nunique() / max(len(c), 1)
        self.add(C, "WARN" if uniq < 0.05 else "INFO", "Stížnosti: míra a pestrost textů",
                 f"{1000*len(c)/tx:.1f} na 1000 účtenek; unikátních textů {c.text.nunique()} z {len(c)} ({uniq:.1%}); důvody {self.complaint_reasons}",
                 top_texts=c.text.value_counts().head(5).to_dict())
        # C12: index cen konkurence
        ci = self.q("select competitor_price_index x from competitor_price_checks").x
        self.add(C, "WARN" if ci.min() < .6 or ci.max() > 1.4 else "INFO", "Index cen konkurence",
                 f"rozsah {ci.min():.3f}–{ci.max():.3f}, medián {ci.median():.3f}")
        # C13: sémantika – sedí obor firmy na sortiment?
        cats = self.q("select name from categories").name.tolist()
        prods = self.q("select name from products limit 8").name.tolist()
        sups = self.q("select name from suppliers limit 4").name.tolist()
        src = (self.sc.get("interpretation") or {}).get("source_text", "")[:200]
        self.add(C, "INFO", "Sémantika: firma vs. sortiment (zkontrolovat okem)",
                 f"firma '{self.sc['company'].get('name')}'; kategorie {cats}; produkty {prods}; dodavatelé {sups}; příběh: {src!r}")

    # ---- D. JSOU UDÁLOSTI ZE SCÉNÁŘE V DATECH VIDĚT? ---------------------
    def events(self):
        D = "D. události"
        st = self.q("select store_id, region_id from stores")
        sd = self.store_day.merge(st, on="store_id")
        for e in self.sc.get("events", []):
            s0 = e["start_day"]
            dur = e.get("duration_days") or (self.days - s0)
            s1 = min(self.days, s0 + dur)
            ramp = e.get("ramp_days") or 0
            win = self.dates[min(s0 + ramp, s1 - 1):s1]
            pre = self.dates[max(0, s0 - 28):s0]
            p = e.get("params", {})
            reg = p.get("region_id")
            label = f"{e['event_id']} {e['type']} ({e.get('role')}) {self.dates[s0]}→{self.dates[s1-1]} {p}"
            if not pre or not win:
                self.add(D, "INFO", label, "nelze porovnat (událost na samém začátku/konci období)")
                continue
            if e["type"] == "supplier_delay":
                lt = self.q(f"""select d.delivered_date dd, julianday(d.delivered_date)-julianday(p.promised_date) late
                                from deliveries d join purchase_orders p using(po_id) where p.supplier_id='{p['supplier_id']}'""")
                a = lt[lt.dd.isin(pre)].late.mean()
                b = lt[lt.dd.isin(win)].late.mean()
                self.add(D, "WARN" if not (b - a > 0.5 * p.get("max_delay_days", 1) * 0.5) else "INFO", label,
                         f"průměrné zpoždění dodávek {a:.2f} → {b:.2f} dne")
                continue
            mask = (sd.region_id == reg).to_numpy() if reg else np.ones(len(sd), bool)
            x = sd[mask]
            col = "rev"
            a = x[x.date.isin(pre)].groupby("date")[col].sum().mean()
            b = x[x.date.isin(win)].groupby("date")[col].sum().mean()
            # kontrola = regiony, kterých se v okně (ani těsně před ním) netýká žádná jiná událost
            touched = set()
            lo, hi = max(0, s0 - 28), s1
            for o in self.sc.get("events", []):
                if o is e or o["type"] == "supplier_delay":
                    continue
                o0 = o["start_day"]; o1 = o0 + (o.get("duration_days") or self.days)
                if o0 < hi and o1 > lo:
                    r_ = o.get("params", {}).get("region_id")
                    touched |= set(st.region_id) if r_ is None else {r_}
            cmask = (~mask) & ~sd.region_id.isin(touched).to_numpy()
            ctrl = sd[cmask] if reg else None
            rel_ctrl = None
            if ctrl is not None and len(ctrl):
                ca = ctrl[ctrl.date.isin(pre)].groupby("date")[col].sum().mean()
                cb = ctrl[ctrl.date.isin(win)].groupby("date")[col].sum().mean()
                rel_ctrl = cb / ca - 1
            chg = b / a - 1 if a else np.nan
            expected = {"competitor_price_war": -1, "marketing_campaign": +1}.get(e["type"])
            if e["type"] in ("demand_shift", "price_change"):
                expected = np.sign(p.get("change_pct", 0)) * (1 if e["type"] == "demand_shift" else 0)
            net = chg - (rel_ctrl or 0)
            ok = expected in (None, 0) or np.sign(net) == expected
            extra = f"; kontrolní regiony {rel_ctrl:+.1%}, čistý efekt {net:+.1%}" if rel_ctrl is not None else ""
            # extrémy: -90 % poptávky apod.
            lvl = "INFO" if ok else "WARN"
            if e["type"] == "demand_shift" and abs(p.get("change_pct", 0)) >= 80:
                lvl = "WARN"
                extra += " | extrémní změna poptávky – realistické jen při zavření/rekonstrukci"
            self.add(D, lvl, label, f"obrat/den v zasaženém segmentu {a:,.0f} → {b:,.0f} ({chg:+.1%}){extra}")

    def run_all(self) -> dict:
        self.period()
        for step in (self.gaps, self.logic, self.realism, self.events):
            try:
                step()
            except Exception as ex:  # audit nesmí spadnout celý kvůli jedné tabulce
                self.add(step.__name__, "FAIL", f"audit krok {step.__name__} spadl", repr(ex))
        return {"run": self.run.name, "company": self.sc["company"], "period": self.sc["period"],
                "events": [f"{e['event_id']}:{e['type']}/{e.get('role')}" for e in self.sc.get("events", [])],
                "findings": self.findings}


def main(argv: list[str]):
    out = Path("audit_out")
    runs = []
    it = iter(argv)
    for a in it:
        if a == "--out":
            out = Path(next(it))
        else:
            runs.append(Path(a))
    out.mkdir(parents=True, exist_ok=True)
    for r in runs:
        res = Audit(r).run_all()
        (out / f"{r.name}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str))
        print(f"\n######## {r.name}  ({res['company'].get('name')}, {res['period']}, {res['events']})")
        for f in res["findings"]:
            if f["level"] != "INFO" or "--all" in argv:
                print(f"[{f['level']}] {f['area']} | {f['check']}: {f['detail']}")


if __name__ == "__main__":
    main(sys.argv[1:])
