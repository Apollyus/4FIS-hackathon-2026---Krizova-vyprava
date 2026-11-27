"""Automatické vyšetřování: symptom -> lokalizace -> mechanismus.  Vlastník: Vojta.  MUST.

1. Symptom: zlom v total revenue.
2. Lokalizace: decompose po region / category / store, detect na každé složce, seřadit podle score.
3. Mechanismus: pro nejsilnější skupiny doplňkové řady – dostupnost zásob (inventory_daily stock_close==0),
   zpoždění dodávek (deliveries.delivered_date - purchase_orders.promised_date po dodavateli),
   index cen konkurence (competitor_price_checks), kampaně (marketing_campaigns), stížnosti po důvodech.
4. Alternativy: u každé kandidátní příčiny důkaz pro/proti (např. kampaň proběhla, ale nevysvětluje výpadky).
Výstup Findings se zobrazuje na obrazovce Vyšetřování a jde do výukového balíčku.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

from story2data.analytics.changepoint import Changepoint


@dataclass
class Findings:
    symptom: Changepoint | None
    localized: list[Changepoint] = field(default_factory=list)
    mechanisms: list[Changepoint] = field(default_factory=list)
    hypotheses: list[dict] = field(default_factory=list)   # {cause, entity, support: [...], against: [...], score}
    series: dict[str, list[dict]] = field(default_factory=dict)  # "metric|group" -> [{date, value}] pro grafy mechanismu


def investigate(conn: sqlite3.Connection) -> Findings:
    raise NotImplementedError
