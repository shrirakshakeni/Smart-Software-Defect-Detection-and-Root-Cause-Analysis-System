# app.py - BugDetector AI - Main Streamlit entry point

import streamlit as st
import os
import sys

# Ensure root is on path so all imports work
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import APP_NAME

# ── Page config (must be first Streamlit call) ─────────────────────────────
st.set_page_config(
    page_title=f"{APP_NAME} · Detect Analyze Fix",
    page_icon="🐛",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Bootstrap on first run ─────────────────────────────────────────────────
@st.cache_resource(show_spinner=False)
def _bootstrap():
    """Run once per server process: init DB and train models if needed."""
    from database.db_connection import init_db
    from ml.model_training import train_all
    from ml.extended_training import train_all_extended
    init_db()
    train_all(force=False)
    train_all_extended(force=False)   # SVM, NB, XGBoost, embeddings
    return True

with st.spinner("Preparing models (first run only)…"):
    _bootstrap()

# ── Navigation ─────────────────────────────────────────────────────────────
from components.sidebar import render_sidebar

active_page = render_sidebar()

# ── Page routing (modules live in _pages/ so Streamlit's auto-nav ignores them) ──
if active_page == "Home":
    from _pages.home import render
    render()

elif active_page == "Analyze Code":
    from _pages.analyze_code import render
    render()

elif active_page == "Dashboard":
    from _pages.dashboard import render
    render()

elif active_page == "History":
    from _pages.history import render
    render()

elif active_page == "Reports":
    from _pages.reports import render
    render()

elif active_page == "About Project":
    from _pages.about_project import render
    render()

elif active_page == "Settings":
    from _pages.settings import render
    render()

elif active_page == "Account":
    from _pages.account import render
    render()

else:
    from _pages.home import render
    render()
