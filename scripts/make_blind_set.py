"""Sada scénářů naslepo pro test agenta.  Vlastník: Vojta.  SHOULD.

Vygeneruje runs/blind/B1..B4 (jiné seedy, jiné entity a data než demo!):
  supplier_delay, competitor_price_war, no_event, combo – v náhodném pořadí.
Štítky jen do runs/blind/_labels.json. Agent dostane jen cestu k B?/dataset.sqlite přes MCP.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # kořen repa na sys.path

