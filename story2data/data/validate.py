"""Nezávislé kontroly konzistence.  Vlastník: Michal (review: Vojta).  MUST.

Kontroly běží JEN nad exportovanými tabulkami (SQL nad dataset.sqlite), ne nad interními daty enginu.
Tím jsou nezávislé na implementaci simulace. Seznam kontrol: docs/CONTRACT.md §6.
"""
from __future__ import annotations

import sqlite3

from story2data.types import CheckResult


def run_checks(conn: sqlite3.Connection) -> list[CheckResult]:
    raise NotImplementedError
