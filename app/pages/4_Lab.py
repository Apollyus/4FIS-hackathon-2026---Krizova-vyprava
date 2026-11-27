"""Scenario Lab – re-run se změnou, porovnání, kontrafaktuál.  Vlastník: David.  Viz docs/tasks/03_david_ui.md"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # kořen repa na sys.path

import streamlit as st

st.header("Scenario Lab")
st.info("TODO: Scenario Lab – re-run se změnou, porovnání, kontrafaktuál")
