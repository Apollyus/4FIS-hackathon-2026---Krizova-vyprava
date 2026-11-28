"""Scénář = jediný vstup simulace.  KONTRAKT – měnit jen po dohodě celého týmu (viz AGENTS.md).

LLM interpreter vyrábí tento objekt z textu, UI ho umožňuje editovat, engine ho čte.
Dny událostí jsou offsety od `period.start` (den 0 = start), ne kalendářní data.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

# Katalog podporovaných mechanik. Co tu není, interpreter NESMÍ předstírat.
EventType = Literal["supplier_delay", "competitor_price_war", "marketing_campaign"]
SUPPORTED_EVENT_TYPES: tuple[str, ...] = ("supplier_delay", "competitor_price_war", "marketing_campaign")

# Povinné parametry každé mechaniky (validuje se níže).
EVENT_PARAMS: dict[str, dict[str, type]] = {
    # zpoždění dodávek jednoho dodavatele; náběh lineárně za ramp_days na max_delay_days
    "supplier_delay": {"supplier_id": str, "max_delay_days": (int, float)},
    # konkurence zlevní v jednom regionu; zasáhne hlavně cenově citlivé kategorie
    "competitor_price_war": {"region_id": str, "price_cut_pct": (int, float)},
    # marketingová kampaň (typicky falešná stopa): krátkodobě zvedne návštěvnost
    "marketing_campaign": {"traffic_uplift_pct": (int, float)},  # region_id volitelně (None = celá síť)
}

Scale = Literal["demo", "full"]
Difficulty = Literal["easy", "medium", "hard"]


class Period(BaseModel):
    start: date = date(2026, 1, 1)
    days: int = Field(180, ge=28, le=730)

    def day_to_date(self, day: int) -> date:
        return self.start + timedelta(days=day)


class RegionSpec(BaseModel):
    """Region podle příběhu. `store_cities` = město každé prodejny v regionu (délka = počet prodejen)."""
    name: str
    store_cities: list[str] = Field(default_factory=list)


class SupplierSpec(BaseModel):
    """Dodavatel podle příběhu. `categories` = názvy kategorií z katalogu baseline („Drogerie“, „Nápoje“)."""
    name: str
    categories: list[str] = Field(default_factory=list)


class Company(BaseModel):
    name: str = "Krámek s.r.o."
    n_regions: int = Field(4, ge=1, le=8)
    n_stores: int = Field(12, ge=2, le=60)
    n_suppliers: int = Field(8, ge=2, le=30)
    n_categories: int = Field(8, ge=3, le=20)
    n_products: int = Field(120, ge=20, le=1000)
    n_customers: int = Field(6000, ge=100, le=200000)
    # Volitelný kontext z příběhu. None = výchozí číselníky baseline (podle pořadí a seedu).
    # Uvedené položky obsadí první REG/CAT/SUP, zbytek doplní baseline jako dřív.
    regions: Optional[list[RegionSpec]] = None
    categories: Optional[list[str]] = None
    suppliers: Optional[list[SupplierSpec]] = None

    @model_validator(mode="after")
    def _check_specs(self) -> "Company":
        if self.regions is not None:
            if len(self.regions) > self.n_regions:
                raise ValueError(f"company.regions má {len(self.regions)} položek, ale n_regions je {self.n_regions}")
            n_explicit = sum(len(r.store_cities) for r in self.regions)
            if n_explicit > self.n_stores:
                raise ValueError(f"company.regions uvádí {n_explicit} prodejen, ale n_stores je {self.n_stores}")
        if self.categories is not None and len(self.categories) > self.n_categories:
            raise ValueError(f"company.categories má {len(self.categories)} položek, ale n_categories je {self.n_categories}")
        if self.suppliers is not None and len(self.suppliers) > self.n_suppliers:
            raise ValueError(f"company.suppliers má {len(self.suppliers)} položek, ale n_suppliers je {self.n_suppliers}")
        return self


class Event(BaseModel):
    event_id: str                                   # "E1", "E2", ...
    type: EventType
    role: Literal["cause", "decoy"] = "cause"       # decoy = falešná stopa; kontrafaktuál odstraňuje jen "cause"
    start_day: int = Field(ge=0)
    ramp_days: int = Field(0, ge=0)                 # lineární náběh intenzity 0 -> 1
    duration_days: Optional[int] = Field(None, ge=1)  # None = trvá do konce období
    params: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_params(self) -> "Event":
        for key, typ in EVENT_PARAMS[self.type].items():
            if key not in self.params:
                raise ValueError(f"event {self.event_id}: chybí parametr '{key}' pro typ {self.type}")
            if not isinstance(self.params[key], typ):
                raise ValueError(f"event {self.event_id}: parametr '{key}' má špatný typ")
        return self

    def intensity(self, day: int) -> float:
        """Intenzita 0..1 v daný den (náběh + konec). Engine ji násobí parametry mechaniky."""
        if day < self.start_day:
            return 0.0
        if self.duration_days is not None and day >= self.start_day + self.duration_days:
            return 0.0
        if self.ramp_days == 0:
            return 1.0
        return min(1.0, (day - self.start_day + 1) / self.ramp_days)


class Interpretation(BaseModel):
    """Vyplňuje LLM interpreter. UI musí status ukázat uživateli."""
    status: Literal["supported", "partial", "unsupported"] = "supported"
    source_text: str = ""
    notes: list[str] = Field(default_factory=list)
    unsupported_parts: list[str] = Field(default_factory=list)


class Scenario(BaseModel):
    scenario_id: str
    seed: int = 42
    period: Period = Field(default_factory=Period)
    scale: Scale = "demo"
    difficulty: Difficulty = "medium"
    company: Company = Field(default_factory=Company)
    events: list[Event] = Field(default_factory=list)
    interpretation: Interpretation = Field(default_factory=Interpretation)

    @model_validator(mode="after")
    def _check_events(self) -> "Scenario":
        ids = [e.event_id for e in self.events]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicitní event_id")
        for e in self.events:
            if e.start_day >= self.period.days:
                raise ValueError(f"event {e.event_id} začíná po konci období")
        return self

    # --- helpers -----------------------------------------------------------------
    def counterfactual(self) -> "Scenario":
        """Stejný svět bez kauzálních událostí (decoy zůstávají). Stejný seed => common random numbers."""
        cf = self.model_copy(deep=True)
        cf.scenario_id = f"{self.scenario_id}__cf"
        cf.events = [e for e in self.events if e.role != "cause"]
        return cf

    def content_hash(self) -> str:
        """Deterministický hash obsahu (bez interpretation) – používá se pro run_id a cache."""
        payload = self.model_dump(mode="json", exclude={"interpretation", "scenario_id"})
        # nevyplněný kontext firmy do hashe nepatří: run_id starších scénářů zůstane stejné
        for key in ("regions", "categories", "suppliers"):
            if payload["company"].get(key) is None:
                payload["company"].pop(key, None)
        # měřítko (demo/full) zatím data nemění (nic ho nečte), takže nesmí rozdělit jeden svět na dvě run_id.
        # Až začne data ovlivňovat, tenhle řádek pryč a zvýšit DATA_VERSION.
        payload["scale"] = "demo"
        # verze generátoru: jiná verze = jiná data = jiné run_id; starší běh se nepřepíše.
        # Verze 1 se nehashuje, aby běhy vzniklé před zavedením verze měly dál stejné ID.
        from story2data.config import DATA_VERSION
        if DATA_VERSION != 1:
            payload["data_version"] = DATA_VERSION
        raw = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
        return hashlib.sha256(raw).hexdigest()[:8]

    def run_id(self) -> str:
        return f"{self.scenario_id}-s{self.seed}-{self.content_hash()}"

    @classmethod
    def load(cls, path: str) -> "Scenario":
        with open(path, encoding="utf-8") as f:
            return cls.model_validate_json(f.read())
