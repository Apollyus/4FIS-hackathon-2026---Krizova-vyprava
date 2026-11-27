"""Tenká vrstva nad LLM API.  Vlastník: Michal.  MUST.

Poskytovatel z env LLM_PROVIDER (anthropic | openai | none), model z LLM_MODEL, klíč z
ANTHROPIC_API_KEY / OPENAI_API_KEY. Při "none" nebo chybě -> výjimka LLMUnavailable,
interpreter pak spadne na cache vzorových scénářů (demo nesmí na LLM záviset).
"""
from __future__ import annotations


class LLMUnavailable(RuntimeError):
    pass


def complete_json(system: str, user: str, json_schema: dict, timeout_s: float = 30.0) -> dict:
    """Vrátí JSON odpovídající json_schema (structured output / tool use)."""
    raise NotImplementedError
