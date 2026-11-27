"""Baseline firmy (kmenová data + skryté parametry).  Vlastník: Michal.  MUST.

Deterministické jen z (scenario.seed, scenario.company) přes rng.gen(seed, "baseline", ...).
NEZÁVISÍ na eventech -> ID existují dřív, než LLM napíše scénář.

ID formát (KONTRAKT, LLM a příklady na něj spoléhají):
  REG1..REGn, ST01..STnn, SUP01..SUPnn, CAT01..CATnn, P0001.., C00001..
Každý dodavatel zásobuje 1–2 kategorie; každá kategorie má ≥2 dodavatele (kvůli substituci).
SUP03 i SUP05 musí existovat při defaultní company (příklady je používají).
"""
from __future__ import annotations

from story2data.scenario import Scenario
from story2data.types import Baseline


def build_baseline(scenario: Scenario) -> Baseline:
    raise NotImplementedError
