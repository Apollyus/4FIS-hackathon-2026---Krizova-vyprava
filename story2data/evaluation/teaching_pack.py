"""Výukový balíček.  Vlastník: Vojta.  SHOULD.

runs/<id>/teaching_pack/:
  zadani_student.md   – jen symptom ("Tržby klesají, najděte proč"), popis tabulek, bez nápověd
  reseni_ucitel.md    – z ground truth: co, kdy, kde, kontrafaktuální dopad, 3–5 referenčních SQL dotazů,
                         typická chyba (naivní srovnání kategorií podhodnotí efekt kvůli substituci)
  dataset.sqlite + dataset_csv/
"""
from __future__ import annotations

from pathlib import Path


def build_teaching_pack(run_dir: Path) -> Path:
    raise NotImplementedError
