"""Baseline firmy (kmenová data + skryté parametry).  Vlastník: Michal.  MUST.

Deterministické jen z (scenario.seed, scenario.company) přes rng.gen(seed, "baseline", ...).
NEZÁVISÍ na eventech -> ID existují dřív, než LLM napíše scénář.

ID formát (KONTRAKT, LLM a příklady na něj spoléhají):
  REG1..REGn, ST01..STnn, SUP01..SUPnn, CAT01..CATnn, P0001.., C00001..
Každý dodavatel zásobuje 1–2 kategorie; každá kategorie má ≥2 dodavatele (kvůli substituci).
SUP03 i SUP05 musí existovat při defaultní company (příklady je používají).

Každá část baseline má vlastní klíč streamu (_K_*), takže např. změna n_customers
nezmění produkty ani dodavatele.
"""
from __future__ import annotations

import unicodedata
from datetime import timedelta

import numpy as np
import pandas as pd

from story2data import schema
from story2data.rng import gen
from story2data.scenario import Scenario
from story2data.types import Baseline

# klíče pro rng.gen(seed, "baseline", klíč) – NEPŘEČÍSLOVÁVAT (změnilo by to data všech runů)
_K_STORES, _K_SUPPLIERS, _K_ASSIGN, _K_PRODUCTS, _K_CUSTOMERS, _K_HIDDEN = 1, 2, 3, 4, 5, 6
_K_STORE_CHARACTER = 7   # lokalita a kupní síla prodejny (vlastní stream, ať nemění ostatní skryté parametry)
_LOCATION_SIGMA = 0.25   # rozptyl návštěvnosti nezávislý na velikosti (lokalita, konkurence v okolí)
_CONVERSION_RANGE = (0.80, 1.20)   # násobek konverze/košíku prodejny (kupní síla, typ zákazníků)

# ---------------------------------------------------------------- statické číselníky
# (název regionu, města v regionu)
_REGIONS = [
    ("Praha", ["Praha"]),
    ("Jižní Morava", ["Brno", "Znojmo", "Břeclav", "Hodonín"]),
    ("Severní Morava", ["Ostrava", "Opava", "Frýdek-Místek", "Havířov"]),
    ("Západní Čechy", ["Plzeň", "Karlovy Vary", "Cheb", "Klatovy"]),
    ("Severní Čechy", ["Liberec", "Ústí nad Labem", "Teplice", "Děčín"]),
    ("Východní Čechy", ["Hradec Králové", "Pardubice", "Trutnov", "Náchod"]),
    ("Jižní Čechy", ["České Budějovice", "Tábor", "Písek", "Strakonice"]),
    ("Vysočina", ["Jihlava", "Třebíč", "Havlíčkův Brod", "Žďár nad Sázavou"]),
]
_PRAHA_PARTS = ["Smíchov", "Žižkov", "Chodov", "Letňany", "Dejvice", "Vršovice", "Stodůlky", "Holešovice"]

# (název, price_sensitivity, medián ceny v Kč, varianty produktů)
# Pořadí je záměrné: už mezi prvními 4 jsou 2× high a 2× low (zadání: aspoň 2 high, 2 low).
_CATEGORIES = [
    ("Pečivo", "low", 18, ["rohlík", "chléb kmínový", "kaiserka", "bageta", "koláč tvarohový", "houska sezamová"]),
    ("Mléčné", "high", 32, ["mléko polotučné", "jogurt bílý", "máslo", "eidam 30 %", "tvaroh měkký", "smetana ke šlehání"]),
    ("Nápoje", "high", 29, ["minerálka perlivá", "pomerančový džus", "cola", "ledový čaj", "pivo světlé", "limonáda"]),
    ("Ovoce a zelenina", "low", 39, ["banány", "jablka", "rajčata", "okurka salátová", "brambory", "mrkev"]),
    ("Maso", "medium", 129, ["kuřecí prsa", "vepřová krkovice", "mleté maso", "šunka nářezová", "párky", "slanina"]),
    ("Drogerie", "high", 79, ["prací gel", "toaletní papír", "šampon", "zubní pasta", "mýdlo tekuté", "jar"]),
    ("Trvanlivé", "medium", 35, ["těstoviny", "rýže", "mouka hladká", "cukr krupice", "olej slunečnicový", "káva mletá"]),
    ("Mražené", "medium", 69, ["pizza mražená", "zmrzlina", "hranolky", "zelenina mražená", "rybí prsty", "knedlíky"]),
    ("Sladkosti", "high", 35, ["čokoláda mléčná", "sušenky", "bonbony", "oplatky", "tyčinka müsli", "gumové bonbony"]),
    ("Slané snacky", "medium", 39, ["chipsy", "tyčinky slané", "arašídy", "krekry", "popcorn", "kešu"]),
    ("Lahůdky", "low", 49, ["bramborový salát", "pomazánka", "obložená bageta", "chlebíček", "hummus", "tvarohový dezert"]),
    ("Káva a čaj", "medium", 119, ["káva zrnková", "čaj černý", "čaj zelený", "kapsle kávové", "instantní káva", "čaj ovocný"]),
    ("Dětské zboží", "low", 89, ["přesnídávka", "plenky", "dětská kaše", "vlhčené ubrousky", "sušenky dětské", "dětský čaj"]),
    ("Zvířata", "medium", 59, ["granule pro psy", "kapsička pro kočky", "stelivo", "pamlsky", "konzerva pro psy", "granule pro kočky"]),
    ("Alkohol", "high", 189, ["víno bílé", "víno červené", "rum", "vodka", "slivovice", "prosecco"]),
    ("Pekařské suroviny", "low", 25, ["droždí", "prášek do pečiva", "vanilkový cukr", "kakao", "strouhanka", "škrob"]),
    ("Konzervy", "medium", 45, ["tuňák", "fazole", "kukuřice", "rajčatový protlak", "paštika", "sardinky"]),
    ("Zdravá výživa", "low", 69, ["ovesné vločky", "chia semínka", "rýžové chlebíčky", "tofu", "datle", "müsli"]),
    ("Domácnost", "high", 99, ["sáčky na odpad", "alobal", "houbičky", "svíčky", "baterie", "žárovka LED"]),
    ("Kosmetika", "medium", 149, ["krém na ruce", "deodorant", "sprchový gel", "balzám na rty", "odličovač", "pleťová maska"]),
]
_BRANDS = ["Kvalita", "Domácí", "Selský", "Bio", "Classic", "Premium", "Rodinný", "Tradiční"]

# Název dodavatele = co dodává (podle přiřazených kategorií) + místo + právní forma,
# aby „dodavatel nápojů“ v příběhu odpovídal dodavateli, který se tak i jmenuje.
_TRADE = {   # kategorie -> jak se jmenuje firma, která ji dodává
    "Pečivo": "Pekárna", "Mléčné": "Mlékárna", "Nápoje": "Nápoje", "Ovoce a zelenina": "Zelinářství",
    "Maso": "Masna", "Drogerie": "Drogerie", "Trvanlivé": "Potraviny", "Mražené": "Mrazírny",
    "Sladkosti": "Cukrovinky", "Slané snacky": "Snacky", "Lahůdky": "Lahůdky", "Káva a čaj": "Pražírna",
    "Dětské zboží": "Dětské zboží", "Zvířata": "Krmiva", "Alkohol": "Vinařství", "Pekařské suroviny": "Mlýny",
    "Konzervy": "Konzervárna", "Zdravá výživa": "Zdravá výživa", "Domácnost": "Domácí potřeby", "Kosmetika": "Kosmetika",
}
_PLACES = ["Morava", "Vltava", "Bohemia", "Šumava", "Haná", "Labe", "Krkonoše", "Vysočina", "Polabí", "Slezsko",
           "Brdy", "Jizera", "Beskydy", "Ohře", "Sázava", "Otava", "Dyje", "Svratka", "Berounka", "Podyjí",
           "Pálava", "Kokořín", "Orlice", "Lužnice", "Jeseníky", "Chodsko", "Podřipsko", "Valašsko", "Slovácko", "Blaník"]


def supplier_name(k: int, category_names: list[str]) -> str:
    """„Pekárna a nápoje Vltava s.r.o.“ – deterministicky z indexu dodavatele a jeho kategorií."""
    trades = [_TRADE.get(c, c) for c in category_names] or ["Velkoobchod"]
    head = trades[0] + "".join(f" a {t[0].lower() + t[1:]}" for t in trades[1:3])
    return f"{head} {_PLACES[k % len(_PLACES)]} {'a.s.' if k % 3 == 2 else 's.r.o.'}"


_SEGMENTS = (["family", "single", "senior", "student"], [0.40, 0.25, 0.22, 0.13])

# skryté parametry
_MEAN_BASKET_UNITS = 3.0          # kusů na účtenku (expand.py používá stejnou konstantu)
_TARGET_CONVERSION = 0.65         # podíl návštěvníků, kteří nakoupí
_DOW_PROFILE = np.array([0.90, 0.88, 0.93, 0.98, 1.12, 1.25, 0.94])   # po..ne, víkend výš


def _df(table: str, rows: dict) -> pd.DataFrame:
    """DataFrame se sloupci přesně v pořadí ze schema.TABLES."""
    return pd.DataFrame(rows)[list(schema.TABLES[table]["columns"])]


def _price_90(x: np.ndarray) -> np.ndarray:
    """Ceny „s haléři“: 23.4 -> 22.90, 128 -> 127.90 (nejbližší x,90)."""
    return np.maximum(np.round(x) - 0.10, 4.90)


# ---------------------------------------------------------------- přiřazení dodavatelů
def assign_supplier_categories(n_suppliers: int, n_categories: int, rng: np.random.Generator) -> list[list[int]]:
    """Vrátí pro každého dodavatele seznam indexů kategorií, které zásobuje.

    Podmínky (KONTRAKT):
      - každý dodavatel zásobuje 1–2 kategorie,
      - každá kategorie má aspoň 2 dodavatele (jinak nemá substitut od jiného dodavatele).
    Výsledek musí být deterministický z `rng` (žádná jiná náhoda).
    """
    perm = rng.permutation(n_categories)
    if n_suppliers < n_categories:
        # málo dodavatelů: každou kategorii pokryje aspoň jeden (někdo musí mít víc než 2)
        return [[int(c) for c in chunk] for chunk in np.array_split(perm, n_suppliers)]

    # Permutace + tatáž permutace posunutá o 1: v prvních 2n slotech je každá kategorie právě 2×.
    # Dodavatelé si berou souvislé úseky délky 2 nebo 1; sousední prvky jsou různé,
    # takže dodavatel nikdy nedostane tutéž kategorii dvakrát. Posun zajistí, že druhé kolo
    # netvoří stejné páry jako první (jinak by vznikla „dvojčata“ dodavatelů).
    n_pairs = max(0, 2 * n_categories - n_suppliers) if n_categories > 1 else 0
    seq = np.concatenate([perm, np.roll(perm, -1), np.tile(perm, n_suppliers // n_categories)])
    out, pos = [], 0
    for k in range(n_suppliers):
        size = 2 if k < n_pairs else 1
        out.append([int(c) for c in seq[pos:pos + size]])
        pos += size
    return out


def complete_supplier_categories(fixed: list[list[int]], n_suppliers: int, n_categories: int,
                                 rng: np.random.Generator) -> list[list[int]]:
    """Doplní kategorie dodavatelům, které příběh neurčil.

    `fixed[k]` = kategorie, které dodavateli k určil příběh (prázdný seznam = neurčeno),
    len(fixed) <= n_suppliers. Dodavatelé za koncem `fixed` jsou neurčení celí.
    Určené kategorie se NEMĚNÍ. Cíl: každý dodavatel 1–2 kategorie, každá kategorie
    aspoň 2 dodavatele, pokud to počet volných dodavatelů dovolí.
    Náhoda jen z `rng` (deterministické).
    """
    out = [list(cs) for cs in fixed] + [[] for _ in range(n_suppliers - len(fixed))]
    count = np.zeros(n_categories, dtype=int)            # kolik dodavatelů má každá kategorie
    for cs in out:
        count[cs] += 1
    tie = rng.permutation(n_categories)                  # pořadí při shodě, ať to není vždy CAT01
    free = [k for k, cs in enumerate(out) if not cs]
    # hladově: volný dodavatel dostane kategorii s nejmenším pokrytím; druhou jen, když ještě nemá 2 dodavatele
    for k in free:
        order = sorted(range(n_categories), key=lambda c: (count[c], tie[c]))
        take = order[:1] + [c for c in order[1:2] if count[c] < 2]
        out[k] = [int(c) for c in take]
        count[take] += 1
    # pojistka: kategorie bez dodavatele (málo volných dodavatelů) přidat tomu, kdo má nejméně kategorií
    for c in np.flatnonzero(count == 0):
        k = min(range(n_suppliers), key=lambda s: (len(out[s]), s not in free, s))
        out[k].append(int(c))
        count[c] += 1
    return out


def _norm(s: str) -> str:
    """Malá písmena bez diakritiky, pro porovnání názvů z příběhu s číselníky."""
    return "".join(ch for ch in unicodedata.normalize("NFKD", s.lower().strip()) if not unicodedata.combining(ch))


_REGION_BY_CITY = {_norm(city): i for i, (_, cities) in enumerate(_REGIONS) for city in cities}
_CATEGORY_BY_NAME = {_norm(cat[0]): i for i, cat in enumerate(_CATEGORIES)}


def _region_table(company) -> list[tuple[str, list[str], list[str]]]:
    """Regiony firmy: (název, města prodejen z příběhu, města pro doplnění dalších prodejen).

    Regiony z příběhu jdou první; zbytek doplní výchozí číselník (bez těch, které už příběh použil)."""
    table, used = [], set()
    for spec in company.regions or []:
        known = next((i for i, (name, _) in enumerate(_REGIONS) if _norm(name) == _norm(spec.name)), None)
        if known is None:   # „Brno“ jako název regionu -> region, kam Brno patří
            known = next((_REGION_BY_CITY[_norm(c)] for c in [spec.name, *spec.store_cities] if _norm(c) in _REGION_BY_CITY), None)
        pool = list(_REGIONS[known][1]) if known is not None else []
        pool = list(dict.fromkeys([*spec.store_cities, *pool])) or [spec.name]
        if known is not None:
            used.add(known)
        table.append((spec.name, list(spec.store_cities), pool))
    for i, (name, cities) in enumerate(_REGIONS):
        if len(table) >= company.n_regions:
            break
        if i not in used:
            table.append((name, [], list(cities)))
    return table


def _brand(company_name: str) -> str:
    """„Dvě pobočky s.r.o.“ -> „Dvě pobočky“ (prefix názvu prodejny)."""
    words = company_name.split()
    while len(words) > 1 and _norm(words[-1]).rstrip(",") in ("s.r.o.", "a.s.", "spol.", "k.s.", "v.o.s.", "s", "r.", "o."):
        words.pop()
    return " ".join(words).rstrip(",") or company_name


def _store_label(city: str, k: int, n_same: int) -> str:
    """Popisek prodejny: Praha má čtvrti, jinde „Brno“, „Brno 2“…"""
    if _norm(city) == "praha":
        return f"Praha-{_PRAHA_PARTS[k % len(_PRAHA_PARTS)]}"
    return city if n_same == 0 else f"{city} {n_same + 1}"


def _stores_from_story(company) -> tuple[list[str], np.ndarray, list[str], list[str]]:
    """Regiony a prodejny, když příběh uvádí regiony (company.regions). Vrací
    (názvy regionů, region každé prodejny, město každé prodejny, popisek každé prodejny)."""
    table = _region_table(company)
    st_reg, cities = [], []
    for ri, (_, explicit, _) in enumerate(table):     # nejdřív prodejny přesně podle příběhu
        for city in explicit:
            st_reg.append(ri)
            cities.append(city)
    counts = np.bincount(np.array(st_reg, dtype=int), minlength=len(table))
    while len(st_reg) < company.n_stores:             # zbytek do regionů s nejméně prodejnami
        ri = int(np.argmin(counts))
        pool = table[ri][2]
        st_reg.append(ri)
        cities.append(pool[counts[ri] % len(pool)])
        counts[ri] += 1
    labels, seen, praha = [], {}, {}
    for ri, city in zip(st_reg, cities):
        key = _norm(city)
        labels.append(_store_label(city, praha.get(ri, 0), seen.get(key, 0)))
        seen[key] = seen.get(key, 0) + 1
        if key == "praha":
            praha[ri] = praha.get(ri, 0) + 1
    return [t[0] for t in table], np.array(st_reg, dtype=int), cities, labels


def _category_order(company) -> list[int]:
    """Indexy kategorií z katalogu: nejdřív ty z příběhu (neznámé názvy se přeskočí), pak katalog po pořadí."""
    chosen = [_CATEGORY_BY_NAME[_norm(n)] for n in company.categories or [] if _norm(n) in _CATEGORY_BY_NAME]
    chosen = list(dict.fromkeys(chosen))
    rest = [i for i in range(len(_CATEGORIES)) if i not in chosen]
    return (chosen + rest)[:company.n_categories]


# ---------------------------------------------------------------- hlavní funkce
def build_baseline(scenario: Scenario) -> Baseline:
    c, seed, start = scenario.company, scenario.seed, scenario.period.start
    n_reg, n_st, n_sup = c.n_regions, c.n_stores, c.n_suppliers
    n_cat, n_p, n_cus = c.n_categories, c.n_products, c.n_customers

    # --- regions + stores
    reg_ids = [f"REG{i + 1}" for i in range(n_reg)]
    r = gen(seed, "baseline", _K_STORES)
    if c.regions is not None:
        # podle příběhu: skutečná města, prodejny tam, kde je příběh uvádí
        reg_names, st_reg, cities, labels = _stores_from_story(c)
        names = [f"{_brand(c.name)} {label}" for label in labels]
    else:
        # výchozí: rovnoměrně po regionech (ST01 -> REG1, ST02 -> REG2, ...)
        reg_names = [_REGIONS[i][0] for i in range(n_reg)]
        st_reg = np.arange(n_st) % n_reg
        cities, names, used = [], [], {}
        for s, ri in enumerate(st_reg):
            k = used.get(ri, 0)
            used[ri] = k + 1
            region_cities = _REGIONS[ri][1]
            city = region_cities[k % len(region_cities)]
            if city == "Praha":
                label = f"Praha-{_PRAHA_PARTS[k % len(_PRAHA_PARTS)]}"
            else:
                label = city if k < len(region_cities) else f"{city} {k // len(region_cities) + 1}"
            cities.append(city)
            names.append(f"{c.name.split()[0]} {label}")
    regions = _df("regions", {"region_id": reg_ids, "name": reg_names})
    size_m2 = (np.round(r.choice([450, 800, 1400], size=n_st, p=[0.35, 0.40, 0.25])
                        * r.uniform(0.85, 1.15, size=n_st), -1)).astype(int)
    opened = [start - timedelta(days=int(d)) for d in r.integers(400, 15 * 365, size=n_st)]
    stores = _df("stores", {
        "store_id": [f"ST{i + 1:02d}" for i in range(n_st)], "name": names,
        "region_id": [reg_ids[i] for i in st_reg], "city": cities,
        "size_m2": size_m2, "opened_date": opened,
    })

    # --- categories
    cats = [_CATEGORIES[i] for i in _category_order(c)] if c.categories is not None else _CATEGORIES[:n_cat]
    categories = _df("categories", {
        "category_id": [f"CAT{i + 1:02d}" for i in range(n_cat)],
        "name": [x[0] for x in cats], "price_sensitivity": [x[1] for x in cats],
    })

    # --- suppliers
    r = gen(seed, "baseline", _K_SUPPLIERS)
    sup_ids = [f"SUP{i + 1:02d}" for i in range(n_sup)]
    lead = r.integers(2, 6, size=n_sup)                       # 2–5 dní
    reliability = np.round(r.uniform(0.86, 0.99, size=n_sup), 2)

    # --- přiřazení dodavatel -> kategorie (a obráceně)
    sup_names: list[str | None] = [None] * n_sup
    if c.suppliers is not None:
        # podle příběhu: jméno a kategorie, které dodavatel opravdu dodává; zbytek doplnit
        cat_index = {_norm(x[0]): i for i, x in enumerate(cats)}
        fixed = [list(dict.fromkeys(cat_index[_norm(n)] for n in spec.categories if _norm(n) in cat_index))[:2]
                 for spec in c.suppliers]
        sup_cats = complete_supplier_categories(fixed, n_sup, n_cat, gen(seed, "baseline", _K_ASSIGN))
        sup_names[:len(c.suppliers)] = [spec.name for spec in c.suppliers]
    else:
        sup_cats = assign_supplier_categories(n_sup, n_cat, gen(seed, "baseline", _K_ASSIGN))
    suppliers = _df("suppliers", {
        "supplier_id": sup_ids,
        "name": [sup_names[k] or supplier_name(k, [cats[ci][0] for ci in cs]) for k, cs in enumerate(sup_cats)],
        "base_lead_time_days": lead, "reliability_rating": reliability,
    })
    cat_sups: list[list[int]] = [[] for _ in range(n_cat)]
    for k, cs in enumerate(sup_cats):
        for ci in cs:
            cat_sups[ci].append(k)

    # --- products: kategorie rovnoměrně, dodavatelé v kategorii se střídají
    r = gen(seed, "baseline", _K_PRODUCTS)
    p_cat = np.arange(n_p) % n_cat
    p_sup = np.empty(n_p, dtype=int)
    p_names, seen = [], {}
    for p, ci in enumerate(p_cat):
        k = seen.get(ci, 0)
        seen[ci] = k + 1
        p_sup[p] = cat_sups[ci][k % len(cat_sups[ci])]
        variants = cats[ci][3]
        brand = _BRANDS[(k // len(variants)) % len(_BRANDS)]
        p_names.append(f"{variants[k % len(variants)].capitalize()} {brand}")
    median = np.array([cats[ci][2] for ci in p_cat], dtype=float)
    unit_price = _price_90(median * r.lognormal(0.0, 0.35, size=n_p))
    unit_cost = np.round(unit_price * r.uniform(0.60, 0.75, size=n_p), 2)
    prod_ids = [f"P{i + 1:04d}" for i in range(n_p)]
    products = _df("products", {
        "product_id": prod_ids, "name": p_names,
        "category_id": [f"CAT{ci + 1:02d}" for ci in p_cat], "supplier_id": [sup_ids[k] for k in p_sup],
        "unit_price": unit_price, "unit_cost": unit_cost,
    })

    # --- customers
    r = gen(seed, "baseline", _K_CUSTOMERS)
    customers = _df("customers", {
        "customer_id": [f"C{i + 1:05d}" for i in range(n_cus)],
        "home_store_id": stores["store_id"].to_numpy()[r.integers(0, n_st, size=n_cus)],
        "segment": r.choice(_SEGMENTS[0], size=n_cus, p=_SEGMENTS[1]),
        "joined_date": [start - timedelta(days=int(d)) for d in r.integers(1, 3 * 365, size=n_cus)],
    })

    # --- skryté parametry
    r = gen(seed, "baseline", _K_HIDDEN)
    size_rank = (size_m2 - size_m2.min()) / max(size_m2.max() - size_m2.min(), 1)
    store_base_visitors = np.round(300 + 1200 * size_rank * r.uniform(0.85, 1.0, size=n_st)).clip(300, 1500)
    # každá prodejna má vlastní lokalitu a klientelu -> obrat není čistě úměrný m², konverze se liší
    rc = gen(seed, "baseline", _K_STORE_CHARACTER)
    location = rc.lognormal(0.0, _LOCATION_SIGMA, size=n_st)
    conversion_tilt = rc.uniform(*_CONVERSION_RANGE, size=n_st)
    store_base_visitors = np.round(store_base_visitors * location).clip(300, 1500)

    # popularita produktu × drobná odchylka prodejny; normalizace na cílové kusy na návštěvníka
    popularity = r.lognormal(0.0, 0.6, size=n_p)
    store_tilt = r.lognormal(0.0, 0.15, size=(n_st, n_p))
    w = popularity[None, :] * store_tilt
    propensity = (w / w.sum(axis=1, keepdims=True) * (_TARGET_CONVERSION * _MEAN_BASKET_UNITS)
                  * conversion_tilt[:, None])

    # substitut: jiný produkt stejné kategorie od jiného dodavatele s nejbližší cenou
    substitute_of = np.full(n_p, -1, dtype=int)
    for p in range(n_p):
        cand = np.flatnonzero((p_cat == p_cat[p]) & (p_sup != p_sup[p]))
        if cand.size:
            substitute_of[p] = cand[np.argmin(np.abs(unit_price[cand] - unit_price[p]))]

    # zásoby: kusy podle průměrné denní poptávky, pokrytí dodací lhůty + rezerva
    daily = store_base_visitors[:, None] * propensity                       # [S,P] kusů/den
    lead_p = lead[p_sup][None, :]                                           # [1,P]
    reorder_point = np.ceil(daily * (lead_p + 2)).astype(int).clip(min=2)
    order_up_to = (reorder_point + np.ceil(daily * 7).astype(int)).clip(min=reorder_point + 2)
    initial_stock = np.ceil(daily * r.uniform(5, 8, size=(n_st, n_p))).astype(int).clip(min=reorder_point)

    return Baseline(
        regions=regions, categories=categories, stores=stores, suppliers=suppliers,
        products=products, customers=customers,
        store_base_visitors=store_base_visitors, propensity=propensity, substitute_of=substitute_of,
        reorder_point=reorder_point, order_up_to=order_up_to, initial_stock=initial_stock,
        dow_profile=_DOW_PROFILE / _DOW_PROFILE.mean(),
    )


def summary_for_llm(baseline: Baseline) -> str:
    """Text pro prompt interpreteru. Baseline.summary_for_llm() v types.py (KONTRAKT) by měl
    jen delegovat sem – navrhnout týmu jako změnu kontraktu."""
    b = baseline
    cat_name = dict(zip(b.categories["category_id"], b.categories["name"]))
    lines = ["Dodavatelé:"]
    for sid, name, grp in (
        (sid, name, b.products[b.products["supplier_id"] == sid])
        for sid, name in zip(b.suppliers["supplier_id"], b.suppliers["name"])
    ):
        cats = ", ".join(cat_name[c] for c in sorted(grp["category_id"].unique()))
        lines.append(f"- {sid} {name}: dodává {cats}")
    lines.append("Regiony:")
    for rid, rname in zip(b.regions["region_id"], b.regions["name"]):
        st = b.stores[b.stores["region_id"] == rid]
        lines.append(f"- {rid} {rname}: prodejny {', '.join(st['store_id'])} ({', '.join(st['city'].unique())})")
    lines.append("Kategorie: " + ", ".join(f"{k} {v}" for k, v in cat_name.items()))
    return "\n".join(lines)
