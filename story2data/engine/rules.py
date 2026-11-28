"""Sdílená obchodní pravidla (následky driverů).  Vlastník: Michael.

Tady je veškerá kauzalita. Mechaniky jen mění drivery (engine/base.py).
Detailní specifikace pravidel: docs/tasks/01_michael_engine.md, sekce "Obchodní pravidla".

Všechno je vektorizované přes [S] / [S,P]. Náhoda se do funkcí předává jako už vylosovaná pole
s pevným tvarem nebo jako Generator, ze kterého se losuje vždy stejný tvar (CRN).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np

from story2data.engine.base import DayDrivers

# ---------- šum podle obtížnosti ----------
NOISE = {  # sigma lognormálních šumů; p_late1/2 = běžná šance, že dodávka přijde o 1/2 dny později
    "easy":   {"traffic": 0.03, "demand": 0.08, "competitor": 0.005, "p_late1": 0.03, "p_late2": 0.00},
    "medium": {"traffic": 0.06, "demand": 0.15, "competitor": 0.010, "p_late1": 0.08, "p_late2": 0.01},
    "hard":   {"traffic": 0.11, "demand": 0.28, "competitor": 0.020, "p_late1": 0.14, "p_late2": 0.04},
}

# ---------- chování zákazníků ----------
SUBSTITUTION_SHARE = (0.20, 0.40)   # jaká část neuspokojené poptávky zkusí náhradu
CHURN_MEMORY_DAYS = 14              # z jak dlouhé historie si zákazníci pamatují prázdné regály
CHURN_STRENGTH = 0.40               # úbytek návštěvnosti na jednotku podílu ztracené poptávky
CHURN_MAX = 0.10
CHURN_RECOVERY = 0.07               # jak rychle (za den) se návštěvnost vrací zpět

# ---------- stížnosti ----------
OOS_COMPLAINT_RATE = 0.03           # na 1 ztracený kus
OOS_COMPLAINT_LAG = (3, 10)         # dny od výpadku po stížnost (včetně)
PRICE_COMPLAINT_BASE = 0.0006       # na návštěvníka a den
PRICE_COMPLAINT_RATE = 0.020        # na návštěvníka při 100% rozdílu cen
QUALITY_COMPLAINT_BASE = 0.0008
SERVICE_COMPLAINT_BASE = 0.0012

# ---------- zásobování ----------
REORDER_MEMORY_DAYS = 14            # z kolika dní poptávky se odvozuje objednávací bod
REORDER_SCALE = (0.10, 3.0)         # meze násobku objednávacího bodu proti baseline

# ---------- svátky ----------
# Zákon 223/2016 Sb.: prodejny nad 200 m² mají v tyto dny zavřeno. Část nákupů se přesune na den předem.
# Když je svátek v pondělí (Velikonoce vždy), den předem je neděle minulého týdne – pak se nákupy dohánějí
# v úterý. Týden se svátkem tak vždy ztratí jen ~půl dne a sousední týden se nezmění; jinak by týdenní
# řady měly kolem Velikonoc umělý skok (−14 % / +7 %), který detekce zlomu bere jako začátek změny.
CLOSED_MIN_M2 = 200
PRE_HOLIDAY_UPLIFT = 0.5            # kolik z „ztraceného“ svátečního dne se nakoupí den předem (resp. po něm)


def _easter_sunday(year: int) -> date:
    """Velikonoční neděle (anonymní gregoriánský algoritmus)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month = (h + l_ - 7 * m + 114) // 31
    day = ((h + l_ - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def cz_closed_days(year: int) -> set[date]:
    """Dny, kdy mají velké prodejny v ČR zavřeno: 1. 1., Velikonoční pondělí, 8. 5., 28. 9., 28. 10., 25. a 26. 12."""
    return {date(year, 1, 1), _easter_sunday(year) + timedelta(days=1), date(year, 5, 8), date(year, 9, 28),
            date(year, 10, 28), date(year, 12, 25), date(year, 12, 26)}


def _is_closed(day: date) -> bool:
    return day in cz_closed_days(day.year)


def holiday_traffic(today: date, size_m2: np.ndarray) -> np.ndarray:
    """[S] násobič návštěvnosti kvůli svátkům (jen velké prodejny): 0 v zavíracím dni; víc den před ním,
    nebo den po něm, když je svátek v pondělí (dohnání nákupů zůstane ve stejném týdnu Po–Ne)."""
    mult = np.ones(len(size_m2))
    big = size_m2 > CLOSED_MIN_M2
    if _is_closed(today):
        mult[big] = 0.0
        return mult
    tomorrow, yesterday = today + timedelta(days=1), today - timedelta(days=1)
    before_holiday = _is_closed(tomorrow) and tomorrow.weekday() != 0
    after_monday_holiday = _is_closed(yesterday) and yesterday.weekday() == 0
    if before_holiday or after_monday_holiday:
        mult[big] = 1.0 + PRE_HOLIDAY_UPLIFT
    return mult


MAX_POISSON_STEPS = 10_000
POISSON_STEPS_PER_COMPACT = 8


def poisson_from_uniform(lam: np.ndarray, u: np.ndarray) -> np.ndarray:
    """Poissonovo rozdělení inverzní distribuční funkcí.

    Proč ne rng.poisson: to spotřebuje podle lambdy různý počet náhodných čísel, takže změna lambdy
    u jedné prodejny by posunula šum všem ostatním a kontrafaktuál by nebyl čistý. Tady každý prvek
    používá právě své `u` a výsledek roste monotónně s lambdou.
    """
    lam = np.asarray(lam, dtype=float)
    # pro velké lambdy exp(-lam) podteče -> normální aproximace
    large = lam > 500
    out = np.zeros(lam.shape, dtype=np.int64)
    if large.any():
        z = _normal_quantile(u[large])
        out[large] = np.maximum(np.round(lam[large] + np.sqrt(lam[large]) * z), 0)

    idx = np.nonzero(~large.ravel())[0]
    l, v = lam.ravel()[idx], np.asarray(u).ravel()[idx]
    term = np.exp(-l)
    cdf = term.copy()
    count = np.zeros(len(idx), dtype=np.int64)
    flat = out.ravel()
    k = 0
    while len(idx) and k < MAX_POISSON_STEPS:
        # hotové prvky se vyřazují jen jednou za pár kroků – kopírování polí je dražší než kroky navíc
        for _ in range(POISSON_STEPS_PER_COMPACT):
            above = v > cdf                 # jakmile cdf překročí u, prvek už se nezvýší
            count += above
            k += 1
            term *= l
            term /= k
            cdf += term
        flat[idx] = count
        active = (v > cdf) & ((term > 0) | (k < l))
        idx, l, v, term, cdf, count = (a[active] for a in (idx, l, v, term, cdf, count))
    return flat.reshape(lam.shape)


def _normal_quantile(u: np.ndarray) -> np.ndarray:
    """Přibližný kvantil N(0,1) (Tukey lambda) – stačí pro obří lambdy."""
    u = np.clip(u, 1e-12, 1 - 1e-12)
    return 4.91 * (u ** 0.14 - (1 - u) ** 0.14)


def lognormal(sigma: float, z: np.ndarray) -> np.ndarray:
    """Multiplikativní šum se střední hodnotou 1."""
    return np.exp(sigma * z - 0.5 * sigma ** 2)


def traffic(base_visitors: np.ndarray, dow: float, drivers: DayDrivers, churn: np.ndarray,
            sigma: float, g: np.random.Generator) -> np.ndarray:
    """Pravidlo 1: visitors[S]."""
    noise = lognormal(sigma, g.standard_normal(len(base_visitors)))
    return np.round(base_visitors * dow * drivers.traffic_mult * churn * noise).astype(np.int64)


def demand(visitors: np.ndarray, propensity: np.ndarray, drivers: DayDrivers,
           sigma: float, g: np.random.Generator) -> np.ndarray:
    """Pravidlo 2: demand[S,P]."""
    noise = lognormal(sigma, g.standard_normal(propensity.shape))
    u = g.random(propensity.shape)
    return poisson_from_uniform(visitors[:, None] * propensity * drivers.propensity_mult * noise, u)


@dataclass
class Substitution:
    """Přeskupení [S,P] polí tak, aby produkty se stejnou náhradou ležely vedle sebe."""
    order: np.ndarray       # permutace produktů, které mají náhradu (seřazené podle náhrady)
    target: np.ndarray      # náhrada pro každý z nich
    group_start: np.ndarray  # pro každý prvek index začátku jeho skupiny

    @classmethod
    def build(cls, substitute_of: np.ndarray) -> "Substitution":
        sources = np.nonzero(substitute_of >= 0)[0]
        order = sources[np.argsort(substitute_of[sources], kind="stable")]
        target = substitute_of[order].astype(np.int64)
        first = np.ones(len(order), dtype=bool)
        first[1:] = target[1:] != target[:-1]
        group_start = np.maximum.accumulate(np.where(first, np.arange(len(order)), 0)) if len(order) else order
        return cls(order, target, group_start)


def sell(wanted: np.ndarray, available: np.ndarray, subs: Substitution,
         g: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Pravidla 4 a 5: prodej a substituce. -> (sold, lost, substituted_in), vše [S,P].

    lost = poptávka po produktu, která se neuskutečnila ani náhradou. Platí:
    sold = (poptávka uspokojená přímo) + substituted_in  a  součet přes produkty: sold = demand - lost.
    """
    direct = np.minimum(wanted, available)
    unmet = wanted - direct
    share = g.uniform(*SUBSTITUTION_SHARE, wanted.shape)
    willing = np.floor(unmet * share + g.random(wanted.shape)).astype(np.int64)
    willing = np.minimum(willing, unmet)

    substituted_in = np.zeros_like(direct)
    lost = unmet.copy()
    if len(subs.order):
        w = willing[:, subs.order]
        before = np.cumsum(w, axis=1) - w                    # kolik chce náhradu přede mnou ...
        before -= before[:, subs.group_start]                # ... v rámci stejné náhrady
        spare = (available - direct)[:, subs.target]
        moved = np.clip(spare - before, 0, w)
        lost[:, subs.order] -= moved
        rows = np.arange(wanted.shape[0])[:, None]
        np.add.at(substituted_in, (rows, subs.target[None, :]), moved)
    return direct + substituted_in, lost, substituted_in


def replenish(position: np.ndarray, reorder_point: np.ndarray, order_up_to: np.ndarray,
              base_lead: np.ndarray, extra_lead: np.ndarray, noise: dict,
              g: np.random.Generator,
              reliability: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Pravidlo 7: periodická revize. `base_lead`, `extra_lead` a `reliability` jsou [P] (podle dodavatele produktu).
    Běžná šance na pozdní dodávku = 1 − reliability (pro medium; easy/hard úměrně méně/víc),
    takže deklarovaný rating dodavatele odpovídá jeho skutečné včasnosti.
    -> (store_idx, product_idx, qty, skutečná dodací lhůta ve dnech)."""
    u_late = g.random(position.shape)
    u_round = g.random(position.shape)
    s, p = np.nonzero(position < reorder_point)
    qty = order_up_to[s, p] - position[s, p]
    p_any = noise["p_late1"] + noise["p_late2"]
    p_two = noise["p_late2"]
    if reliability is not None:
        scale = p_any / (NOISE["medium"]["p_late1"] + NOISE["medium"]["p_late2"])
        share2 = p_two / p_any if p_any else 0.0
        p_any = np.clip((1.0 - reliability[p]) * scale, 0.0, 0.5)
        p_two = p_any * share2
    late = (u_late[s, p] < p_any).astype(np.int64) + (u_late[s, p] < p_two).astype(np.int64)
    extra = np.floor(extra_lead[p] + u_round[s, p]).astype(np.int64)     # náhodné zaokrouhlení dnů
    lead = np.maximum(base_lead[p] + extra + late, 1)
    keep = qty > 0
    return s[keep], p[keep], qty[keep], lead[keep]


def update_churn(memory: np.ndarray, churn: np.ndarray, lost: np.ndarray,
                 wanted: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Pravidlo 8: dlouhé výpadky pomalu ubírají návštěvnost, zotavení je pomalé."""
    share = lost.sum(axis=1) / np.maximum(wanted.sum(axis=1), 1)
    memory = memory + (share - memory) / CHURN_MEMORY_DAYS
    target = 1.0 - np.minimum(CHURN_STRENGTH * memory, CHURN_MAX)
    churn = np.where(target < churn, target, churn + CHURN_RECOVERY * (target - churn))
    return memory, churn


def stockout_complaints(lost: np.ndarray, g: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """Pravidlo 9a: počty stížností [S,P] a za kolik dní přijdou [S,P]."""
    lag = g.integers(OOS_COMPLAINT_LAG[0], OOS_COMPLAINT_LAG[1] + 1, lost.shape)
    counts = poisson_from_uniform(lost * OOS_COMPLAINT_RATE, g.random(lost.shape))
    return counts, lag


def store_complaints(visitors: np.ndarray, price_gap: np.ndarray,
                     g: np.random.Generator) -> dict[str, np.ndarray]:
    """Pravidlo 9b: stížnosti bez produktu [S]. price_gap[S] = o kolik je konkurence levnější."""
    lam = {
        "price": visitors * (PRICE_COMPLAINT_BASE + PRICE_COMPLAINT_RATE * price_gap),
        "quality": visitors * QUALITY_COMPLAINT_BASE,
        "service": visitors * SERVICE_COMPLAINT_BASE,
    }
    return {reason: poisson_from_uniform(l, g.random(len(visitors))) for reason, l in lam.items()}


def competitor_prices(drivers: DayDrivers, sigma: float, g: np.random.Generator) -> np.ndarray:
    """Pravidlo 10: pozorovaný cenový index [R,C]."""
    return drivers.competitor_index * lognormal(sigma, g.standard_normal(drivers.competitor_index.shape))
