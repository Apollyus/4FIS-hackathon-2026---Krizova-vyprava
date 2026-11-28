"""AI agent naslepo: Claude dostane jen nástroje nad jedním datasetem a hledá, co se ve firmě stalo.

Nástroje, log (`agent_log.jsonl`) a odpověď (`agent_answer.json`) jsou tytéž jako u MCP serveru
(`mcp_server.AgentSession`), takže skórování i UI fungují stejně. Agent nedostane cestu k běhu, scénář ani
`_truth/` – vidí jen výsledky nástrojů nad `dataset.sqlite`.

Spuštění z příkazové řádky:  python -m story2data.agent --run runs/blind/<id>
Volá Claude API (klíč z .env) a stojí peníze.

Během práce se píše do `agent_log.running.jsonl` / `agent_answer.running.json`; teprve úspěšný běh
přepíše hotovou nahrávku. Stav pro UI je v `agent_status.json`.
"""
from __future__ import annotations

import argparse
import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from story2data.llm import client as llm
from story2data.mcp_server import AgentSession

MAX_TURNS = 40                  # volání modelu na jeden běh
WRAP_UP_TURNS = 4               # kolik kroků před limitem agenta vyzveme, ať odevzdá
MAX_SECONDS = 600
MAX_COST_USD = 3.0              # pojistka proti drahému zacyklení (odhad podle ceníku níže)
MAX_RESULT_CHARS = 12_000       # delší výsledek nástroje se zkrátí
MAX_SQL_ROWS = 200
REQUEST_TIMEOUT_S = 180.0
STALE_AFTER_S = 300             # "běží" bez známky života = spadlý proces

# USD za milion tokenů pro výchozí model (claude-opus-5-5); u jiného modelu se cena neodhaduje
PRICES = {"claude-opus-5-5": {"input": 4.0, "output": 20.0, "cache_write": 5.0, "cache_read": 0.20}}

STATUS_FILE = "agent_status.json"
RUNNING_LOG = "agent_log.running.jsonl"
RUNNING_ANSWER = "agent_answer.running.json"

SYSTEM_PROMPT = """Jsi datový analytik. Dostal jsi dataset maloobchodní firmy s prodejnami. Nevíš, jestli se v něm
něco stalo. Zjisti, zda se výsledky firmy v průběhu období změnily, a pokud ano, proč, od kdy a koho nebo co to
zasáhlo.

Pracuješ jen s daty přes nástroje (read-only SQLite). Nejdřív se zorientuj (dataset_info, list_tables), pak
postupuj od celku k detailu. Některé tabulky mají miliony řádků a jeden dotaz smí běžet nejvýš 5 sekund, proto
agreguj; tržby rychle spočítáš z inventory_daily (sold) a products (unit_price) – pozor, naše slevy a zdražení
z tabulky price_changes mění skutečnou cenu na účtenkách. Dotaz vrací nejvýš 200 řádků.

Časová shoda sama nic nedokazuje: u každé hypotézy ověř mechanismus v datech a zvaž jiná vysvětlení. Příčina může
být jedna, může jich být víc, nebo se nic mimořádného nestalo – i to je správná odpověď a je lepší ji říct, než
si příčinu vymyslet. Běžné kolísání mezi týdny není událost.

Až budeš mít závěr, zavolej submit_answer právě jednou. Pravidla odpovědi:
- primary_cause.type: supplier_delay (dodavatel dodává pozdě), competitor_price_war (konkurence zlevnila),
  demand_shift (poptávka se sama posunula – sezóna, svátek, počasí, módní vlna), price_change (změnili jsme
  vlastní ceny), none (nic mimořádného) nebo other.
- primary_cause.entity: u supplier_delay ID dodavatele (SUPxx), u competitor_price_war ID regionu (REGx),
  u demand_shift a price_change ID kategorie (CATxx), jinak ID regionu, při celé síti null.
- start_date: den (RRRR-MM-DD), od kdy je příčina v datech vidět.
- affected: ID zasažených kategorií, regionů a prodejen.
- impact_estimate_pct: o kolik procent jsou kvůli příčině nižší CELKOVÉ tržby celé firmy za celé období datasetu
  (ne jen zasažené části a ne jen od začátku příčiny); kladné číslo znamená pokles. Když to odhadnout nejde, null.
- U type=none je entity i start_date null a všechny seznamy v affected prázdné.
- evidence: nejvýš 3 tvrzení, každé s dotazem SELECT, který opravdu vrátí řádky a doběhne do 5 sekund.
- alternatives_rejected: co jsi prověřil a vyloučil a proč.
- Texty piš česky."""

TASK = "Zjisti, co se ve firmě stalo, a odevzdej odpověď."

_STRINGS = {"type": "array", "items": {"type": "string"}}


def _nullable(kind: str) -> dict:
    return {"anyOf": [{"type": kind}, {"type": "null"}]}


def _object(properties: dict) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


ANSWER_SCHEMA = _object({
    "primary_cause": _object({"type": {"type": "string", "enum": ["supplier_delay", "competitor_price_war", "demand_shift", "price_change", "none", "other"]},
                              "entity": _nullable("string")}),
    "start_date": _nullable("string"),
    "affected": _object({"categories": _STRINGS, "regions": _STRINGS, "stores": _STRINGS}),
    "impact_estimate_pct": _nullable("number"),
    "evidence": {"type": "array", "items": _object({"claim": {"type": "string"}, "sql": {"type": "string"}})},
    "alternatives_rejected": {"type": "array", "items": _object({"hypothesis": {"type": "string"}, "reason": {"type": "string"}})},
    "confidence": {"type": "number"},
})

TOOLS = [
    {"name": "dataset_info", "description": "Období datasetu a počty řádků v tabulkách.", "input_schema": _object({})},
    {"name": "list_tables", "description": "Seznam tabulek a jejich sloupců.", "input_schema": _object({})},
    {"name": "describe_table", "description": "Sloupce, typy, primární a cizí klíče jedné tabulky.",
     "input_schema": _object({"name": {"type": "string"}})},
    {"name": "run_sql", "description": "Jeden dotaz SELECT nebo WITH nad datasetem. Vrací columns, rows a truncated.",
     "input_schema": _object({"query": {"type": "string"}})},
    {"name": "submit_answer", "description": "Odevzdá finální odpověď. Volej právě jednou, na konci.",
     "strict": True, "input_schema": _object({"answer": ANSWER_SCHEMA})},
]


class AgentError(RuntimeError):
    """Agent nedoběhl; zpráva je určená uživateli."""


class AgentBusy(RuntimeError):
    """Agent nad tímto (nebo jiným) datasetem už běží."""


# ---------- stav ----------
def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _write_status(run_dir: Path, status: dict) -> None:
    status["updated"] = _now()
    tmp = run_dir / f"{STATUS_FILE}.tmp"
    tmp.write_text(json.dumps(status, ensure_ascii=False), encoding="utf-8")
    for attempt in range(5):
        try:
            tmp.replace(run_dir / STATUS_FILE)
            return
        except PermissionError:           # Windows: soubor zrovna někdo čte
            time.sleep(0.05 * (attempt + 1))


def read_status(run_dir: Path) -> dict:
    try:
        status = json.loads((Path(run_dir) / STATUS_FILE).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"state": "idle"}
    if status.get("state") == "running":
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(status["updated"])).total_seconds()
        if age > STALE_AFTER_S:
            status.update(state="error", error="Běh agenta se přerušil (server se nejspíš restartoval). Spusťte ho znovu.")
    return status


def check_available() -> None:
    """Vyhodí AgentError, když agenta nejde spustit."""
    if llm.provider() != "anthropic":
        raise AgentError("Agent potřebuje Claude API: nastavte LLM_PROVIDER=anthropic.")
    if not os.getenv("ANTHROPIC_API_KEY"):
        raise AgentError("Chybí ANTHROPIC_API_KEY v souboru .env.")


# ---------- smyčka ----------
def _call_tool(session: AgentSession, name: str, args: dict) -> dict:
    if name == "dataset_info":
        return session.dataset_info()
    if name == "list_tables":
        return session.list_tables()
    if name == "describe_table":
        return session.describe_table(str(args.get("name", "")))
    if name == "run_sql":
        return session.run_sql(str(args.get("query", "")), MAX_SQL_ROWS)
    if name == "submit_answer":
        return session.submit_answer(args.get("answer"))
    return {"error": f"neznámý nástroj {name!r}"}


def _tool_result(block, result: dict) -> dict:
    text = json.dumps(result, ensure_ascii=False, default=str)
    if len(text) > MAX_RESULT_CHARS:
        text = text[:MAX_RESULT_CHARS] + " …[zkráceno: výsledek je moc dlouhý, agreguj nebo zúži dotaz]"
    return {"type": "tool_result", "tool_use_id": block.id, "content": text, "is_error": "error" in result}


def _add_usage(status: dict, usage) -> None:
    for key, attribute in (("input_tokens", "input_tokens"), ("output_tokens", "output_tokens"),
                           ("cache_write_tokens", "cache_creation_input_tokens"),
                           ("cache_read_tokens", "cache_read_input_tokens")):
        status[key] = status.get(key, 0) + (getattr(usage, attribute, 0) or 0)
    price = PRICES.get(status["model"])
    if price:
        status["cost_usd"] = round(sum(status[f"{key}_tokens"] * price[key] for key in price) / 1e6, 4)


def _ask(client, model: str, messages: list, system: str = SYSTEM_PROMPT, tools: list = TOOLS):
    import anthropic

    try:
        return client.beta.messages.create(
            model=model, max_tokens=16000, system=system, tools=tools, messages=messages,
            output_config={"effort": "high"},
            cache_control={"type": "ephemeral"},        # rostoucí historie se čte z cache = zlomek ceny
            betas=["server-side-fallback-2026-07-01"],  # odmítnutí klasifikátorem zkusí API na jiném modelu
            fallbacks="default",
        )
    except anthropic.AuthenticationError as exc:
        raise AgentError("Neplatný ANTHROPIC_API_KEY.") from exc
    except anthropic.RateLimitError as exc:
        raise AgentError("Claude API hlásí překročený limit požadavků. Zkuste to za chvíli.") from exc
    except anthropic.APIStatusError as exc:
        raise AgentError(f"Claude API vrátilo chybu {exc.status_code}: {exc.message}") from exc
    except anthropic.APIConnectionError as exc:
        raise AgentError(f"Claude API není dostupné: {exc}") from exc


def _loop(client, model: str, session: AgentSession, run_dir: Path, status: dict,
          system: str = SYSTEM_PROMPT, tools: list = TOOLS) -> None:
    messages: list = [{"role": "user", "content": TASK}]
    started, nudged = time.monotonic(), False
    for turn in range(1, MAX_TURNS + 1):
        if time.monotonic() - started > MAX_SECONDS:
            raise AgentError(f"Agent nestihl odpovědět do {MAX_SECONDS // 60} minut.")
        if status.get("cost_usd", 0) > MAX_COST_USD:
            raise AgentError(f"Agent překročil pojistku ceny {MAX_COST_USD} USD.")

        response = _ask(client, model, messages, system, tools)
        status["turns"] = turn
        _add_usage(status, response.usage)
        _write_status(run_dir, status)

        if response.stop_reason == "refusal":
            raise AgentError("Model odmítl požadavek zpracovat.")
        if response.stop_reason == "max_tokens":
            raise AgentError("Odpověď modelu se nevešla do limitu délky.")

        # celý obsah včetně bloků přemýšlení se vrací beze změny, jinak by ho API odmítlo
        messages.append({"role": "assistant", "content": response.content})
        calls = [block for block in response.content if block.type == "tool_use"]
        if not calls:
            if response.stop_reason == "pause_turn":
                continue
            if nudged:
                raise AgentError("Agent skončil, aniž by odevzdal odpověď.")
            nudged = True
            messages.append({"role": "user", "content": "Odpověď ještě není odevzdaná. Zavolej nástroj submit_answer."})
            continue

        content = []
        submitted = False
        for block in calls:
            result = _call_tool(session, block.name, block.input or {})
            content.append(_tool_result(block, result))
            submitted = submitted or (block.name == "submit_answer" and result.get("status") == "ok")
        _write_status(run_dir, status)
        if submitted:
            return
        if turn == MAX_TURNS - WRAP_UP_TURNS:
            content.append({"type": "text", "text": f"Zbývá už jen {WRAP_UP_TURNS} kroků. Uzavři analýzu a zavolej submit_answer."})
        messages.append({"role": "user", "content": content})
    raise AgentError(f"Agent neodevzdal odpověď ani po {MAX_TURNS} krocích.")


def _prepare(run_dir: Path) -> tuple[str, dict]:
    """Zabere běh: zapíše stav 'running' a smaže rozpracované soubory z minula."""
    if read_status(run_dir).get("state") == "running":
        raise AgentBusy("Agent nad tímto datasetem už běží.")
    model = os.getenv("LLM_MODEL", "").split("#")[0].strip() or llm.DEFAULT_ANTHROPIC_MODEL
    for name in (RUNNING_LOG, RUNNING_ANSWER):
        (run_dir / name).unlink(missing_ok=True)
    status = {"state": "running", "model": model, "started": _now(), "turns": 0, "error": None}
    _write_status(run_dir, status)
    return model, status


def _execute(run_dir: Path, model: str, status: dict, client=None, mode: dict | None = None) -> dict:
    """mode = jiný druh datasetu (svět z jiného oboru, story2data/world/agent.py): {session, system, tools}."""
    mode = mode or {}
    began = time.monotonic()
    try:
        session = (mode.get("session") or AgentSession)(run_dir)
        session.log_path = session.run_dir / RUNNING_LOG
        session.answer_path = session.run_dir / RUNNING_ANSWER
        if client is None:
            import anthropic
            client = anthropic.Anthropic(timeout=REQUEST_TIMEOUT_S, max_retries=2)
        _loop(client, model, session, run_dir, status, mode.get("system", SYSTEM_PROMPT), mode.get("tools", TOOLS))
        # teprve teď přepíšeme předchozí nahrávku
        (run_dir / RUNNING_LOG).replace(run_dir / "agent_log.jsonl")
        (run_dir / RUNNING_ANSWER).replace(run_dir / "agent_answer.json")
        status["state"] = "done"
    except AgentError as exc:
        status.update(state="error", error=str(exc))
    except Exception as exc:                          # vlákno nesmí tiše spadnout a nechat stav "running"
        status.update(state="error", error=f"Neočekávaná chyba agenta: {type(exc).__name__}: {exc}")
    status["seconds"] = round(time.monotonic() - began, 1)
    _write_status(run_dir, status)
    return status


def run_agent(run_dir: str | Path, client=None) -> dict:
    """Spustí agenta a počká na výsledek. -> stav (state = done | error)."""
    run_dir = Path(run_dir).resolve()
    if client is None:
        check_available()
    model, status = _prepare(run_dir)
    return _execute(run_dir, model, status, client)


_busy = threading.Lock()


def start(run_dir: str | Path, client=None, mode: dict | None = None) -> dict:
    """Spustí agenta na pozadí a hned vrátí stav 'running'. Najednou běží jen jeden agent (hlídá útratu)."""
    run_dir = Path(run_dir).resolve()
    if client is None:
        check_available()
    if not _busy.acquire(blocking=False):
        raise AgentBusy("Právě běží jiný agent. Počkejte, až skončí.")
    try:
        model, status = _prepare(run_dir)
    except BaseException:
        _busy.release()
        raise

    def work():
        try:
            _execute(run_dir, model, status, client, mode)
        finally:
            _busy.release()

    snapshot = dict(status)
    threading.Thread(target=work, name="story2data-agent", daemon=True).start()
    return snapshot


def main() -> None:
    ap = argparse.ArgumentParser(description="Spustí AI agenta nad jedním datasetem (volá Claude API, stojí peníze).")
    ap.add_argument("--run", required=True, help="adresář běhu, např. runs/blind/<id>")
    args = ap.parse_args()
    try:
        status = run_agent(args.run)
    except (AgentError, AgentBusy) as exc:
        raise SystemExit(str(exc))
    print(json.dumps(status, ensure_ascii=False, indent=2))
    if status["state"] != "done":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
