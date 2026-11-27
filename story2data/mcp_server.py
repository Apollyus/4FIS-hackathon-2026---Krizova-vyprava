"""MCP server nad jedním datasetem.  Vlastník: Vojta.  SHOULD.

Spuštění:  python -m story2data.mcp_server --run runs/<run_id>
Tooly (FastMCP, `from mcp.server.fastmcp import FastMCP`):
  dataset_info()            – období, seznam tabulek, počty řádků (žádné nápovědy k příběhu)
  list_tables()
  describe_table(name)      – sloupce, typy, PK, FK (z schema.TABLES)
  run_sql(query, limit=200) – JEN read-only (open_dataset read_only=True), jen SELECT/WITH, timeout
  submit_answer(answer)     – uloží odpověď agenta do runs/<id>/agent_answer.json (formát v evaluation/scoring.py)
Server NESMÍ otevřít nic z _truth/ (kontrolovat cesty). Log všech volání do runs/<id>/agent_log.jsonl (pro UI).
"""
from __future__ import annotations


def main() -> None:
    raise NotImplementedError


if __name__ == "__main__":
    main()
