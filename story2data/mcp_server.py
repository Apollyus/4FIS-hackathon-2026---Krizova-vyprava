"""MCP server nad jedním datasetem.  Vlastník: Vojta.  SHOULD.

Spuštění:  python -m story2data.mcp_server --run runs/<run_id>
Tooly (FastMCP, `from mcp.server.fastmcp import FastMCP`):
  dataset_info()            – období, seznam tabulek, počty řádků (žádné nápovědy k příběhu)
  list_tables()
  describe_table(name)      – sloupce, typy, PK, FK (z schema.TABLES)
  run_sql(query, limit=200) – JEN read-only (open_dataset read_only=True), jen SELECT/WITH, timeout
  submit_answer(answer)     – uloží odpověď agenta do runs/<id>/agent_answer.json (formát v evaluation/scoring.py)
Server NESMÍ otevřít nic z _truth/ (kontrolovat cesty). Log všech volání do runs/<id>/agent_log.jsonl (pro UI).

Logika je ve třídě `AgentSession` (bez závislosti na `mcp`, jde testovat přímo); `build_server` ji jen
zaregistruje jako tooly.  Server otevře výhradně `<run>/dataset.sqlite`; ostatní soubory runu (scénář,
`_truth/`) nikdy nečte.  Odpověď agenta se neskóruje a skóre se agentovi nevrací.
"""
from __future__ import annotations

import argparse
import json
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from story2data.analytics.sqlguard import open_readonly, run_select
from story2data.schema import TABLES

PREVIEW_CHARS = 500
REQUIRED_ANSWER_KEYS = ("primary_cause", "start_date", "affected", "evidence")


class AgentSession:
    def __init__(self, run_dir: str | Path):
        self.run_dir = Path(run_dir).resolve()
        self.dataset_path = self.run_dir / "dataset.sqlite"
        open_readonly(self.dataset_path).close()   # fail-fast při špatné cestě
        self.log_path = self.run_dir / "agent_log.jsonl"
        self.answer_path = self.run_dir / "agent_answer.json"

    def _connect(self):
        """Spojení na jedno volání: tooly mohou běžet v jiném vlákně, než ve kterém vznikla session (sqlite to zakazuje)."""
        return open_readonly(self.dataset_path)

    # ---- log -------------------------------------------------------------------
    def _log(self, tool: str, args: dict, result) -> None:
        preview = json.dumps(result, ensure_ascii=False, default=str)[:PREVIEW_CHARS]
        entry = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "tool": tool,
                 "args": args, "result_preview": preview}
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def _logged(self, tool: str, args: dict, fn):
        try:
            result = fn()
        except Exception as e:  # chyba se zaloguje a vrátí agentovi jako výsledek, ať se může opravit
            result = {"error": str(e)}
        self._log(tool, args, result)
        return result

    # ---- tooly -----------------------------------------------------------------
    def _existing_tables(self) -> list[str]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
        return [r[0] for r in rows if r[0] in TABLES]

    def dataset_info(self) -> dict:
        def run():
            with closing(self._connect()) as conn:
                tables = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in self._existing_tables()}
                lo, hi = conn.execute("SELECT MIN(date), MAX(date) FROM store_visits_daily").fetchone() \
                    if "store_visits_daily" in tables else (None, None)
            return {"period": {"start": lo, "end": hi}, "tables": tables}
        return self._logged("dataset_info", {}, run)

    def list_tables(self) -> dict:
        return self._logged("list_tables", {}, lambda: {"tables": [
            {"name": t, "layer": TABLES[t]["layer"], "columns": list(TABLES[t]["columns"])}
            for t in self._existing_tables()]})

    def describe_table(self, name: str) -> dict:
        def run():
            if name not in self._existing_tables():
                raise ValueError(f"neznámá tabulka {name!r}; dostupné: {', '.join(self._existing_tables())}")
            t = TABLES[name]
            return {"name": name, "columns": t["columns"], "primary_key": t["pk"], "foreign_keys": t["fks"]}
        return self._logged("describe_table", {"name": name}, run)

    def run_sql(self, query: str, limit: int = 200) -> dict:
        return self._logged("run_sql", {"query": query, "limit": limit}, self._select(query, limit))

    def _select(self, query: str, limit: int):
        def run():
            with closing(self._connect()) as conn:
                return run_select(conn, query, limit)
        return run

    def submit_answer(self, answer: dict) -> dict:
        def run():
            if not isinstance(answer, dict):
                raise ValueError("odpověď musí být objekt (JSON)")
            missing = [k for k in REQUIRED_ANSWER_KEYS if k not in answer]
            if missing:
                raise ValueError(f"v odpovědi chybí: {', '.join(missing)} (formát viz zadání)")
            self.answer_path.write_text(json.dumps(answer, ensure_ascii=False, indent=2), encoding="utf-8")
            return {"status": "ok", "message": "Odpověď uložena."}
        return self._logged("submit_answer", {"answer": answer}, run)


def _server_class():
    """mcp 2.x přejmenoval FastMCP na MCPServer (stejné rozhraní .tool() / .run()); podporujeme obě verze."""
    try:
        from mcp.server.mcpserver import MCPServer
        return MCPServer
    except ImportError:
        from mcp.server.fastmcp import FastMCP
        return FastMCP


def build_server(run_dir: str | Path):
    session = AgentSession(run_dir)
    mcp = _server_class()("story2data")

    @mcp.tool()
    def dataset_info() -> dict:
        """Období a počty řádků v tabulkách datasetu."""
        return session.dataset_info()

    @mcp.tool()
    def list_tables() -> dict:
        """Seznam tabulek a jejich sloupců."""
        return session.list_tables()

    @mcp.tool()
    def describe_table(name: str) -> dict:
        """Sloupce, typy, primární a cizí klíče jedné tabulky."""
        return session.describe_table(name)

    @mcp.tool()
    def run_sql(query: str, limit: int = 200) -> dict:
        """Read-only SQL (jen SELECT/WITH, jeden příkaz) nad datasetem. Vrací columns, rows, truncated."""
        return session.run_sql(query, limit)

    @mcp.tool()
    def submit_answer(answer: dict) -> dict:
        """Odevzdá finální odpověď (primary_cause, start_date, affected, evidence, …)."""
        return session.submit_answer(answer)

    return mcp


def main() -> None:
    ap = argparse.ArgumentParser(description="MCP server nad jedním datasetem Story2Data")
    ap.add_argument("--run", required=True, help="adresář běhu, např. runs/<run_id>")
    args = ap.parse_args()
    build_server(args.run).run()


if __name__ == "__main__":
    main()
