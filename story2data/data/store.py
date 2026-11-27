"""Zápis a čtení runu na disk.  Vlastník: Michal.  MUST.  Struktura: docs/CONTRACT.md §5.

dataset.sqlite je JEDINÉ, co vidí analytika, UI i MCP agent:
  - vytvoří se VŠECHNY tabulky ze schema.TABLES (chybějící SHOULD tabulky zůstanou prázdné,
    takže SQL dotazy nad nimi nepadají),
  - sloupce musí přesně sedět se schématem (jinak ValueError – chyba v build_dataset),
  - DATE sloupce se ukládají jako ISO text 'YYYY-MM-DD' (v SQLite se tak dají řadit i porovnávat),
  - zápis jde do dočasného souboru a teprve hotový se přejmenuje → nikdo nikdy neotevře
    rozepsanou databázi.
"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

from story2data import schema
from story2data.types import Dataset

DATASET_FILE = "dataset.sqlite"
CSV_DIR = "dataset_csv"
_INDEX_COLUMNS = ("date", "store_id", "product_id")   # zadání: indexy na date, store_id, product_id
# index navíc pokryje i cenu: kontrola 9 (cena = ceník) pak čte jen index, ne 3 mil. řádků účtenek
_INDEX_OVERRIDE = {("transaction_items", "product_id"): "product_id, unit_price"}


def _rows(table: str, df: pd.DataFrame) -> list[tuple]:
    """DataFrame -> řádky pro executemany: Python typy, ISO data, NaN/NaT -> NULL."""
    cols = schema.TABLES[table]["columns"]
    if list(df.columns) != list(cols):
        raise ValueError(f"{table}: sloupce {list(df.columns)} != schéma {list(cols)}")
    out = {}
    for col, typ in cols.items():
        s = df[col]
        if typ == "DATE":
            # jen ~180 různých dnů: převést unikátní hodnoty a rozkopírovat (místo strftime na milion řádků)
            codes, uniq = pd.factorize(pd.to_datetime(s))
            iso = np.append(pd.DatetimeIndex(uniq).strftime("%Y-%m-%d").to_numpy(dtype=object), None)
            out[col] = iso[codes]                                     # kód -1 (NaT) -> None
            continue
        # tolist() převede numpy skaláry na int/float/str, které sqlite3 umí uložit;
        # NaN -> None jen ve sloupcích, kde nějaké chybějící hodnoty opravdu jsou
        vals = s.to_numpy()
        if s.isna().any():
            vals = s.astype(object).where(s.notna(), None).to_numpy()
        out[col] = vals
    return list(zip(*(out[c].tolist() for c in cols))) if len(df) else []


def write_dataset(run_dir: Path, dataset: Dataset) -> Path:
    """Vytvoří run_dir/dataset.sqlite (DDL z schema.ddl, indexy na date/store_id/product_id). Vrátí cestu."""
    unknown = set(dataset.tables) - set(schema.TABLES)
    if unknown:
        raise ValueError(f"tabulky mimo schéma: {sorted(unknown)}")

    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    path = run_dir / DATASET_FILE
    tmp = run_dir / (DATASET_FILE + ".tmp")
    tmp.unlink(missing_ok=True)

    conn = sqlite3.connect(tmp)
    try:
        # rychlý hromadný zápis: soubor je dočasný, při pádu ho prostě zahodíme
        conn.execute("PRAGMA page_size = 16384")    # méně stránek u velkých tabulek (~6 % rychlejší zápis i dotazy)
        conn.execute("PRAGMA journal_mode = OFF")
        conn.execute("PRAGMA synchronous = OFF")
        with conn:
            for name, t in schema.TABLES.items():
                ddl = schema.ddl(name)
                if len(t["pk"]) > 1:
                    # složený PK (transaction_items, inventory_daily…): tabulka uložená přímo v PK
                    # stromu, bez duplicitní kopie klíče → menší soubor a rychlejší zápis
                    ddl = ddl.rstrip(";") + " WITHOUT ROWID;"
                conn.execute(ddl)
                df = dataset.tables.get(name)
                if df is not None and len(df):
                    cols = list(t["columns"])
                    conn.executemany(
                        f"INSERT INTO {name} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                        _rows(name, df),
                    )
                for col in _INDEX_COLUMNS:
                    # PK index už SQLite má; samostatný index jen tam, kde sloupec není prvním sloupcem PK
                    if col in t["columns"] and t["pk"][0] != col:
                        conn.execute(f"CREATE INDEX idx_{name}_{col} ON {name} "
                                     f"({_INDEX_OVERRIDE.get((name, col), col)})")
        # statistiky pro plánovač dotazů (analytika, MCP agent); vzorkování = desetiny sekundy
        conn.execute("PRAGMA analysis_limit = 1000")
        conn.execute("ANALYZE")
    except BaseException:
        conn.close()
        tmp.unlink(missing_ok=True)
        raise
    conn.close()
    os.replace(tmp, path)         # atomické přejmenování
    return path


def open_dataset(run_dir: Path, read_only: bool = True) -> sqlite3.Connection:
    """Read-only připojení: sqlite3.connect(f"file:{path}?mode=ro", uri=True).

    Read-only je pojistka pro analytiku, UI a MCP agenta: žádný SQL dotaz nemůže dataset změnit.
    check_same_thread=False, protože FastAPI obsluhuje požadavky ve více vláknech.
    """
    path = Path(run_dir) / DATASET_FILE
    if not path.exists():
        raise FileNotFoundError(f"dataset neexistuje: {path}")
    if not read_only:
        return sqlite3.connect(path)
    # as_uri() správně zakóduje mezery a diakritiku v cestě
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, check_same_thread=False)
    conn.execute("PRAGMA query_only = ON")
    return conn


def export_csv(run_dir: Path) -> Path:
    """run_dir/dataset_csv/<table>.csv (SHOULD, pro export/výukový balíček)."""
    out = Path(run_dir) / CSV_DIR
    out.mkdir(parents=True, exist_ok=True)
    conn = open_dataset(run_dir)
    try:
        for name in schema.TABLES:
            pd.read_sql_query(f"SELECT * FROM {name}", conn).to_csv(out / f"{name}.csv", index=False)
    finally:
        conn.close()
    return out


# numpy skaláry, které by se mohly dostat do řádků mimo DataFrame cestu
sqlite3.register_adapter(np.int64, int)
sqlite3.register_adapter(np.int32, int)
sqlite3.register_adapter(np.float64, float)
sqlite3.register_adapter(np.bool_, bool)
