"""Common random numbers (CRN).  KONTRAKT – hotové, neměnit bez dohody.

Proč: porovnávané běhy (scénář vs. kontrafaktuál, run A vs. run B) musí sdílet VŠECHNU náhodu,
která nesouvisí se změněným parametrem. Jinak diff smíchá efekt změny s náhodou.

Pravidla pro engine i data vrstvu:
1. Nikdy nepoužívej np.random.* globálně ani jeden sdílený Generator přes celý běh.
2. Každá náhodná veličina má svůj "stream" (string) a klíče (typicky den).
3. Tvar losovaného pole NESMÍ záviset na scénáři. Losuj vždy celé pole [S, P] a použij jen
   prvky, které potřebuješ (např. šum lead time losuj pro všechny store×product každý den,
   i když se objednává jen pár položek).
"""
from __future__ import annotations

import hashlib

import numpy as np


def _stable_hash(text: str) -> int:
    # Python hash() je náhodný mezi procesy -> nepoužitelný. sha256 je stabilní.
    return int.from_bytes(hashlib.sha256(text.encode()).digest()[:8], "little")


def gen(seed: int, stream: str, *keys: int) -> np.random.Generator:
    """Generator jednoznačně určený (seed, stream, keys).

    >>> a = gen(42, "demand", 10).normal(size=3)
    >>> b = gen(42, "demand", 10).normal(size=3)
    >>> bool((a == b).all())
    True
    """
    return np.random.default_rng([int(seed) & 0xFFFFFFFF, _stable_hash(stream) & 0xFFFFFFFF,
                                  *[int(k) & 0xFFFFFFFF for k in keys]])


# Doporučené názvy streamů (ať se nepletou). Přidávat nové je OK, přejmenovávat ne.
STREAMS = (
    "baseline",        # kmenová data (Michal)
    "traffic",         # návštěvnost [S] per den
    "demand",          # poptávka [S,P] per den
    "leadtime",        # šum dodací lhůty [S,P] per den
    "substitution",    # podíl substituce [S,P] per den
    "complaints",      # stížnosti [S] per den
    "churn",           # odchod věrných zákazníků [S] per den
    "competitor",      # šum cen konkurence [R,C] per den
    "receipts",        # rozpad na účtenky (Michal)
    "customers",       # přiřazení zákazníků k účtenkám (Michal)
    "texts",           # výběr šablon textů stížností (Michal)
)
