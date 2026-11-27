"""Hlavní smyčka simulace.  Vlastník: Michael.  Zadání: docs/tasks/01_michael_engine.md"""
from __future__ import annotations

from story2data.scenario import Scenario
from story2data.types import Baseline, SimResult


def simulate(scenario: Scenario, baseline: Baseline) -> SimResult:
    """Odsimuluje firmu den po dni (vektorizovaně přes store × product).

    Pro každý den d:
      1. drivers = DayDrivers.neutral(...)
      2. pro každý event s intensity(d) > 0: MECHANICS[event.type].apply(event, d, intensity, drivers, baseline)
      3. rules.step(...) spočítá návštěvnost, poptávku, prodej, ztráty, substituci, objednávky,
         příjmy dodávek, stížnosti, ceny konkurence.
    Náhoda VÝHRADNĚ přes story2data.rng.gen(seed, stream, day) s pevným tvarem polí.

    Musí platit: simulate(s, b) dvakrát za sebou dá identický výsledek;
    simulate(s.counterfactual(), b) se liší jen tam, kde působily kauzální eventy.
    """
    raise NotImplementedError
