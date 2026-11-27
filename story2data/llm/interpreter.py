"""Text příběhu -> Scenario.  Vlastník: Michal.  MUST.

Prompt dostane: katalog mechanik (scenario.EVENT_PARAMS + popisy), Baseline.summary_for_llm()
(jací dodavatelé/regiony existují a co dodávají), JSON schema Scenario.
Pravidla:
  - LLM smí použít jen typy z SUPPORTED_EVENT_TYPES a jen existující ID.
  - Co nejde namapovat -> interpretation.unsupported_parts, status "partial"/"unsupported". NIKDY netiše přeložit na něco jiného.
  - Data převést na start_day offsety. Zachovat source_text.
  - Výstup vždy validovat Scenario.model_validate; při chybě 1 retry s chybovou hláškou, pak výjimka.
Fallback: když LLM není k dispozici, nabídnout nejbližší vzorový scénář z contracts/examples.
"""
from __future__ import annotations

from story2data.scenario import Scenario
from story2data.types import Baseline


def interpret(text: str, baseline: Baseline, base: Scenario | None = None) -> Scenario:
    """`base` = výchozí nastavení firmy/období (z UI); LLM doplní hlavně events a případně company/period."""
    raise NotImplementedError
