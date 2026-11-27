"""Streamlit vstup.  Vlastník: David.  Spuštění: streamlit run app/Home.py

Stránky v app/pages/ (Streamlit multipage). Sdílený stav: st.session_state["run_id"], ["scenario"].
Do napojení na pipeline používej app/mock.py (stejné tvary dat jako kontrakt).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # kořen repa na sys.path

import streamlit as st

st.set_page_config(page_title="Story2Data", layout="wide")
st.title("Story2Data")
st.caption("Generujeme firemní světy, ve kterých jde dokázat, co způsobilo co.")
st.info("Kostra – implementuje David podle docs/tasks/03_david_ui.md")
