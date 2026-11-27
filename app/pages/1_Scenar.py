"""Scénář – text → parametry → generovat.  Vlastník: David.  Viz docs/tasks/03_david_ui.md"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # kořen repa na sys.path

import streamlit as st

st.header("Scénář")
st.info("TODO: Scénář – text → parametry → generovat")
