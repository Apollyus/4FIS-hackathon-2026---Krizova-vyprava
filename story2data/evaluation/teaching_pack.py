"""Výukový balíček.  Vlastník: Vojta.  SHOULD.

runs/<id>/teaching_pack/:
  zadani_student.md   – jen symptom ("Tržby klesají, najděte proč"), popis tabulek, bez nápověd
  reseni_ucitel.md    – z ground truth: co, kdy, kde, kontrafaktuální dopad, 3–5 referenčních SQL dotazů,
                         typická chyba (naivní srovnání kategorií podhodnotí efekt kvůli substituci)
  dataset.sqlite + dataset_csv/

Zadání pro studenta se opírá jen o dataset (symptom najde stejná detekce zlomu jako analytika), nikdy o
ground truth; ten čte jen řešení pro učitele. Referenční SQL se skládá z entit ve ground truth a každý
dotaz musí nad datasetem vrátit řádky (hlídá test).
"""
from __future__ import annotations

import json
import re
import shutil
from contextlib import closing
from pathlib import Path

from story2data.analytics.changepoint import detect
from story2data.analytics.decomposition import decompose
from story2data.analytics.sqlguard import open_readonly
from story2data.config import TRUTH_SUBDIR
from story2data.schema import TABLES

_ID = re.compile(r"^[A-Za-z0-9_]+$")
_TYPE_CS = {"supplier_delay": "zpoždění dodavatele", "competitor_price_war": "cenová válka konkurenta",
            "marketing_campaign": "marketingová kampaň", "demand_shift": "posun poptávky",
            "price_change": "změna naší ceny"}
_LAYER_CS = {"dim": "číselníky", "master": "kmenová data", "event": "události", "derived": "odvozené"}

_WEEKLY = "strftime('%Y-%W', date)"


def _num(x: float) -> str:
    return f"{x:,.0f}".replace(",", " ")


def _safe(value) -> str:
    if not isinstance(value, str) or not _ID.match(value):
        raise ValueError(f"nebezpečné ID ve ground truth: {value!r}")
    return value


def _reference_queries(events: list[dict]) -> list[tuple[str, str]]:
    """[(popis, SQL)] – 2 obecné + 1–3 podle typu příčiny."""
    qs = [
        ("Týdenní tržby – kde se křivka láme?",
         f"SELECT {_WEEKLY} AS week, ROUND(SUM(total_amount)) AS revenue\nFROM transactions\nGROUP BY week ORDER BY week"),
        ("Rozklad tržeb: návštěvnost × konverze – co se pohnulo?",
         f"SELECT v.week, v.visitors, t.n_tx, ROUND(1.0 * t.n_tx / v.visitors, 4) AS conversion\n"
         f"FROM (SELECT {_WEEKLY} AS week, SUM(visitors) AS visitors FROM store_visits_daily GROUP BY week) v\n"
         f"JOIN (SELECT {_WEEKLY} AS week, COUNT(*) AS n_tx FROM transactions GROUP BY week) t USING (week)\n"
         "ORDER BY week"),
    ]
    for ev in (e for e in events if e.get("role") == "cause"):
        ent = _safe(ev["entity"])
        if ev["type"] == "supplier_delay":
            qs += [
                (f"Zpoždění dodávek po dodavatelích (hledáme {ent})",
                 f"SELECT strftime('%Y-%W', d.delivered_date) AS week, o.supplier_id,\n"
                 "       ROUND(AVG(julianday(d.delivered_date) - julianday(o.promised_date)), 2) AS avg_delay_days\n"
                 "FROM deliveries d JOIN purchase_orders o ON o.po_id = d.po_id\n"
                 "GROUP BY week, o.supplier_id ORDER BY week, o.supplier_id"),
                (f"Podíl nulových zásob u produktů dodavatele {ent}",
                 f"SELECT strftime('%Y-%W', i.date) AS week, ROUND(AVG(i.stock_close = 0), 3) AS stockout_share\n"
                 f"FROM inventory_daily i JOIN products p ON p.product_id = i.product_id\n"
                 f"WHERE p.supplier_id = '{ent}'\nGROUP BY week ORDER BY week"),
                ("Konverze po kategoriích: podíl účtenek s kategorií",
                 f"SELECT strftime('%Y-%W', t.date) AS week, p.category_id,\n"
                 "       COUNT(DISTINCT t.transaction_id) AS n_tx_with_category\n"
                 "FROM transaction_items i JOIN transactions t ON t.transaction_id = i.transaction_id\n"
                 "JOIN products p ON p.product_id = i.product_id\nGROUP BY week, p.category_id ORDER BY week, p.category_id"),
            ]
        elif ev["type"] == "competitor_price_war":
            qs += [
                (f"Návštěvnost po regionech (hledáme {ent})",
                 f"SELECT strftime('%Y-%W', v.date) AS week, s.region_id, SUM(v.visitors) AS visitors\n"
                 "FROM store_visits_daily v JOIN stores s ON s.store_id = v.store_id\nGROUP BY week, s.region_id ORDER BY week, s.region_id"),
                (f"Cenový index konkurence v regionu {ent}",
                 f"SELECT check_date, ROUND(AVG(competitor_price_index), 3) AS index_avg\nFROM competitor_price_checks\n"
                 f"WHERE region_id = '{ent}'\nGROUP BY check_date ORDER BY check_date"),
            ]
    return qs


def _student_md(conn, events: list[dict]) -> str:
    total = decompose(conn, "total", "W")
    cp = detect(total.set_index("period")["revenue"], "revenue", "total") if not total.empty else None
    if cp:
        verb = "klesly" if cp.direction == "down" else "vzrostly"
        symptom = f"Od týdne začínajícího **{cp.date}** tržby {verb} zhruba o **{abs(cp.magnitude_pct):.0f} %**."
    else:
        symptom = "V celkových tržbách není na první pohled žádný zlom."
    rows = []
    for layer in ("dim", "master", "event", "derived"):
        for name, t in TABLES.items():
            if t["layer"] == layer:
                rows.append(f"| `{name}` | {_LAYER_CS[layer]} | {', '.join(t['columns'])} |")
    return "\n".join([
        "# Zadání: Co se stalo ve firmě?", "",
        "Máte dataset (`dataset.sqlite`) sítě prodejen. Je to simulovaný svět – příčinu v něm někdo záměrně nechal "
        "(nebo také ne).", "",
        f"**Symptom:** {symptom}", "",
        "## Úkol", "",
        "1. Zjistěte, **co** se stalo (a jestli vůbec něco), **kdy** to začalo a **kde** (které kategorie / regiony / prodejny).",
        "2. Vyloučte alternativní vysvětlení a každé tvrzení podložte SQL dotazem.",
        "3. Odhadněte dopad na tržby v procentech.", "",
        "Postup: rozložte tržby na návštěvnost × konverzi × průměrný košík, najděte, kde se změna projevila, a hledejte "
        "mechanismus v provozních datech.", "",
        "## Tabulky", "",
        "| Tabulka | Vrstva | Sloupce |", "|---|---|---|", *rows, "",
        "Konverze = počet účtenek / návštěvnost. Vzorový formát odpovědi: `primary_cause` (type, entity), `start_date`, "
        "`affected`, `impact_estimate_pct`, `evidence` (claim + sql), `alternatives_rejected`.", ""])


def _teacher_md(truth: dict) -> str:
    events = truth["events"]
    causes = [e for e in events if e.get("role") == "cause"]
    decoys = [e for e in events if e.get("role") == "decoy"]
    cf = truth.get("counterfactual", {})
    out = ["# Řešení pro učitele", ""]
    if not causes:
        out += ["**Ve světě se nic nestalo.** Správná odpověď je `primary_cause.type = \"none\"`.", ""]
    for e in causes:
        scope = (f"kategorie {', '.join(e['affected_categories'])}" if e.get("affected_categories") else "celá síť")
        out += [f"## Příčina {e['event_id']}: {_TYPE_CS.get(e['type'], e['type'])}", "",
                f"- **Entita:** {e.get('entity')}", f"- **Začátek:** {e['start_date']} (náběh do {e['ramp_end_date']})",
                f"- **Konec:** {e['end_date'] or 'do konce období'}", f"- **Dotčeno:** {scope}", ""]
    if decoys:
        out += ["## Falešné stopy", ""]
        out += [f"- {_TYPE_CS.get(e['type'], e['type'])} {e['start_date']} – {e['end_date'] or 'do konce'}: "
                "probíhá současně, pokles tržeb nevysvětluje." for e in decoys] + [""]
    background = [e for e in events if e.get("role") == "background"]
    if background:
        out += ["## Kulisa (běžné vzorce, ne příčina)", ""]
        out += [f"- {_TYPE_CS.get(e['type'], e['type'])} {e['start_date']} – {e['end_date'] or 'do konce'}, "
                f"{e['entity'] or 'celá síť'}: {e['params']}" for e in background] + [""]
    issues = truth.get("data_issues")
    if issues:
        out += ["## Záměrné chyby v datech", "",
                f"- duplicitní zákazníci (nová ID): {len(issues.get('duplicate_customer_ids', []))}",
                *(f"- prázdné hodnoty v {k}: {v}" for k, v in issues.get("missing_values", {}).items() if v),
                *(f"- překlepy v {k}: {v}" for k, v in issues.get("typos", {}).items() if v), ""]
    if causes and cf:
        out += ["## Kontrafaktuální dopad", "",
                f"Ve stejném světě bez příčiny by tržby byly o **{abs(cf.get('gap_pct', 0)):.1f} %** "
                f"{'vyšší' if cf.get('gap_abs', 0) < 0 else 'nižší'} "
                f"(skutečnost {_num(cf.get('revenue_actual', 0))}, bez příčiny {_num(cf.get('revenue_cf', 0))}).", ""]
        prop = [p for p in truth.get("propagation", []) if p.get("first_effect_date")]
        if prop:
            out += ["## Jak se příčina propsala", "", "| Metrika | První den efektu | Zpoždění (dny) |", "|---|---|---|"]
            out += [f"| {p['metric']} | {p['first_effect_date']} | {p['lag_days']} |" for p in prop] + [""]
    if any(e["type"] == "supplier_delay" for e in causes):
        out += ["## Typická chyba: naivní odhad podhodnotí efekt", "",
                "Část zákazníků při výpadku koupí náhradní produkt jiného dodavatele (substituce). Srovnání samotných "
                "dotčených kategorií před/po proto efekt **podhodnotí**; skutečný dopad ukáže až kontrafaktuál.", ""]
    out += ["## Referenční SQL", ""]
    for i, (title, sql) in enumerate(_reference_queries(events), 1):
        out += [f"### {i}. {title}", "", "```sql", sql, "```", ""]
    return "\n".join(out)


def build_teaching_pack(run_dir: Path) -> Path:
    run_dir = Path(run_dir)
    truth = json.loads((run_dir / TRUTH_SUBDIR / "ground_truth.json").read_text(encoding="utf-8"))
    pack = run_dir / "teaching_pack"
    shutil.rmtree(pack, ignore_errors=True)
    pack.mkdir()
    with closing(open_readonly(run_dir / "dataset.sqlite")) as conn:
        student = _student_md(conn, truth["events"])
    (pack / "zadani_student.md").write_text(student, encoding="utf-8")
    (pack / "reseni_ucitel.md").write_text(_teacher_md(truth), encoding="utf-8")
    shutil.copy2(run_dir / "dataset.sqlite", pack / "dataset.sqlite")
    if (run_dir / "dataset_csv").is_dir():
        shutil.copytree(run_dir / "dataset_csv", pack / "dataset_csv")
    return pack
