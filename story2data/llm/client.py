"""Tenká vrstva nad LLM API.  Vlastník: Michal.  MUST.

Poskytovatel z env LLM_PROVIDER (anthropic | openai | none), model z LLM_MODEL, klíč z
ANTHROPIC_API_KEY / OPENAI_API_KEY. Při "none" nebo chybě -> výjimka LLMUnavailable,
interpreter pak spadne na cache vzorových scénářů (demo nesmí na LLM záviset).

Env se čte při každém volání (ne při importu), takže jde přepnout v testech i za běhu API.
"""
from __future__ import annotations

import json
import os

from story2data.config import ROOT

DEFAULT_ANTHROPIC_MODEL = "claude-opus-5-5"
_dotenv_loaded = False


class LLMUnavailable(RuntimeError):
    """LLM nejde použít (vypnuté, chybí klíč, síť, timeout, odmítnutí). Volající má fallback."""


def _env() -> tuple[str, str]:
    global _dotenv_loaded
    if not _dotenv_loaded:
        try:
            from dotenv import load_dotenv
            load_dotenv(ROOT / ".env", override=False)    # proměnné z prostředí mají přednost
        except ImportError:
            pass
        _dotenv_loaded = True
    return os.getenv("LLM_PROVIDER", "anthropic").strip().lower(), os.getenv("LLM_MODEL", "").strip()


def provider() -> str:
    return _env()[0]


def complete_json(system: str, user: str, json_schema: dict, timeout_s: float = 30.0, max_tokens: int = 8000) -> dict:
    """Vrátí JSON odpovídající json_schema (structured output / tool use)."""
    prov, model = _env()
    if prov == "anthropic":
        return _anthropic(system, user, json_schema, model or DEFAULT_ANTHROPIC_MODEL, timeout_s, max_tokens)
    if prov == "openai":
        if not model:
            raise LLMUnavailable("LLM_PROVIDER=openai vyžaduje LLM_MODEL")
        return _openai(system, user, json_schema, model, timeout_s)
    raise LLMUnavailable(f"LLM vypnuté (LLM_PROVIDER={prov or 'none'})")


def _anthropic(system: str, user: str, schema: dict, model: str, timeout_s: float, max_tokens: int = 8000) -> dict:
    try:
        import anthropic
    except ImportError as e:
        raise LLMUnavailable("chybí balíček anthropic") from e
    try:
        client = anthropic.Anthropic(timeout=timeout_s, max_retries=1)
        # structured output: první textový blok je zaručeně validní JSON podle schématu;
        # fallbacks="default": při odmítnutí bezpečnostním klasifikátorem zkusí API jiný model
        resp = client.beta.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"format": {"type": "json_schema", "schema": schema}},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.APIConnectionError as e:          # síť i timeout (APITimeoutError je podtřída)
        raise LLMUnavailable(f"LLM nedostupné: {e}") from e
    except anthropic.AuthenticationError as e:
        raise LLMUnavailable("neplatný nebo chybějící ANTHROPIC_API_KEY") from e
    except anthropic.RateLimitError as e:
        raise LLMUnavailable("LLM přetížené (rate limit)") from e
    except anthropic.APIStatusError as e:
        raise LLMUnavailable(f"LLM chyba {e.status_code}: {e.message}") from e
    except TypeError as e:                             # SDK bez přihlašovacích údajů
        raise LLMUnavailable("chybí ANTHROPIC_API_KEY") from e

    if resp.stop_reason == "refusal":
        raise LLMUnavailable("LLM požadavek odmítlo")
    if resp.stop_reason == "max_tokens":
        raise LLMUnavailable("odpověď LLM je useknutá (max_tokens)")
    text = next((b.text for b in resp.content if b.type == "text"), None)
    if text is None:
        raise LLMUnavailable("LLM nevrátilo text")
    return _parse(text)


def _parse(text: str) -> dict:
    """Neplatný JSON = LLM nepoužitelné (→ fallback), ne pád celého požadavku."""
    try:
        out = json.loads(text)
    except json.JSONDecodeError as e:
        raise LLMUnavailable("LLM vrátilo neplatný JSON") from e
    if not isinstance(out, dict):
        raise LLMUnavailable("LLM nevrátilo JSON objekt")
    return out


def _openai(system: str, user: str, schema: dict, model: str, timeout_s: float) -> dict:
    try:
        import openai
    except ImportError as e:
        raise LLMUnavailable("chybí balíček openai") from e
    try:
        client = openai.OpenAI(timeout=timeout_s, max_retries=1)
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format={"type": "json_schema",
                             "json_schema": {"name": "scenario", "schema": schema, "strict": True}},
        )
        text = resp.choices[0].message.content
    except openai.OpenAIError as e:
        raise LLMUnavailable(f"OpenAI nedostupné: {e}") from e
    return _parse(text or "")
