"""Zápis a čtení runu na disk.  Vlastník: Michal.  MUST.  Struktura: docs/CONTRACT.md §5."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from story2data.types import Dataset


def write_dataset(run_dir: Path, dataset: Dataset) -> Path:
    """Vytvoří run_dir/dataset.sqlite (DDL z schema.ddl, indexy na date/store_id/product_id). Vrátí cestu."""
    raise NotImplementedError


def open_dataset(run_dir: Path, read_only: bool = True) -> sqlite3.Connection:
    """Read-only připojení: sqlite3.connect(f"file:{path}?mode=ro", uri=True)."""
    raise NotImplementedError


def export_csv(run_dir: Path) -> Path:
    """run_dir/dataset_csv/<table>.csv (SHOULD, pro export/výukový balíček)."""
    raise NotImplementedError
