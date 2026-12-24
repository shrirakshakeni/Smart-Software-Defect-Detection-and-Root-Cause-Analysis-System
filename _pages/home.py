# _pages/home.py - Landing page

import streamlit as st
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from components.reusable_ui import load_css
from database.analysis_repository import get_dashboard_stats


def render():
    load_css()

    # ── Hero ──────────────────────────────────────────────────────────────────
    st.markdown("""
    <div style="margin-top:0px;margin-bottom:14px;">
      <h1 style="font-size:2.4rem;font-weight:800;line-height:1.25;
                 margin-bottom:10px;word-break:break-word;
                 overflow-wrap:break-word;white-space:normal;max-width:100%;">
        Smart Software
        <span style="background:linear-gradient(135deg,#8B2CFF,#C13BFF);
                     -webkit-background-clip:text;-webkit-text-fill-color:transparent;">
          Defect Detection</span>
        and
        <span style="background:linear-gradient(135deg,#00D9FF,#00E5A0);
                     -webkit-background-clip:text;-webkit-text-fill-color:transparent;">
          Root Cause Analysis</span>
        System
      </h1>
      <p style="color:#AAB4D0;font-size:1rem;max-width:680px;line-height:1.6;
                margin:0;word-break:break-word;">
        Analyze Python, Java, JavaScript and C programs, detect software defects,
        identify their probable root causes, and receive intelligent debugging
        recommendations.
      </p>
    </div>
    """, unsafe_allow_html=True)

    # ── CTA buttons ───────────────────────────────────────────────────────────
    btn_col1, btn_col2, btn_spacer = st.columns([1.4, 1.4, 4])
    with btn_col1:
        if st.button("▶  Analyze Code Now", key="hero_analyze",
                     use_container_width=True):
            st.session_state.active_page = "Analyze Code"
            st.rerun()
    with btn_col2:
        if st.button("📖  How It Works", key="hero_how",
                     use_container_width=True):
            st.session_state.active_page = "About Project"
            st.rerun()

    st.markdown("<div style='margin-bottom:14px;'></div>", unsafe_allow_html=True)

    # ── Feature cards ─────────────────────────────────────────────────────────
    features = [
        ("&lt;/&gt;", "#00D9FF", "Multi-Language Support",
         "Python · Java · JavaScript · C",
         ["Python", "Java", "JavaScript", "C"]),
        ("🐛", "#FF4444", "Bug Detection",
         "Syntax · Type · Runtime · Logical",
         ["Syntax errors", "Type errors", "Runtime errors", "Logical defects"]),
        ("🎯", "#00E5A0", "Root Cause Analysis",
         "Log classification · Diagnostic evidence",
         ["Null Reference", "Resource Exhaustion", "Concurrency", "Config errors"]),
        ("💡", "#FFB000", "Fix Suggestions",
         "Recommendations · Code corrections",
         ["Pattern-based fixes", "Review before applying", "Compare changes"]),
    ]

    fc1, fc2, fc3, fc4 = st.columns(4, gap="small")
    for col, (icon, color, title, subtitle, items) in zip(
            [fc1, fc2, fc3, fc4], features):
        items_html = "".join(
            f'<div style="font-size:0.78rem;color:#AAB4D0;padding:1px 0;">'
            f'• {it}</div>'
            for it in items
        )
        with col:
            st.markdown(f"""
            <div class="bd-spotlight-card"
                 style="background:#111A39;border:1px solid rgba(139,92,246,0.4);
                        border-top:3px solid {color};border-radius:12px;
                        padding:16px 14px;height:100%;
                        min-width:0;overflow:hidden;box-sizing:border-box;">
              <div style="font-size:1.5rem;margin-bottom:6px;">{icon}</div>
              <div style="font-weight:700;color:#F5F7FF;font-size:0.95rem;
                          margin-bottom:3px;word-break:break-word;">{title}</div>
              <div style="color:#AAB4D0;font-size:0.78rem;
                          margin-bottom:6px;word-break:break-word;">{subtitle}</div>
              {items_html}
            </div>
            """, unsafe_allow_html=True)

    st.markdown("<div style='margin-bottom:14px;'></div>", unsafe_allow_html=True)

    # ── Live statistics + Supported languages ─────────────────────────────────
    stat_col, lang_col = st.columns([3, 2], gap="medium")

    with stat_col:
        try:
            stats = get_dashboard_stats()
        except Exception:
            stats = {"total_analyses": 0, "bugs_detected": 0,
                     "clean_programs": 0, "fixes_suggested": 0}

        kpi_data = [
            ("📊", stats.get("total_analyses", 0), "Total Analyses",  "#8B2CFF"),
            ("🐛", stats.get("bugs_detected",  0), "Bugs Detected",   "#FF4444"),
            ("✅", stats.get("clean_programs", 0), "Clean Programs",  "#00E5A0"),
            ("💡", stats.get("fixes_suggested",0), "Fixes Suggested", "#FFB000"),
        ]

        cells_html = "".join(
            f"""<div style="text-align:center;padding:14px 6px;flex:1;">
                  <div style="font-size:1.5rem;">{icon}</div>
                  <div style="font-size:2rem;font-weight:800;color:#F5F7FF;
                               line-height:1.1;">{val}</div>
                  <div style="font-size:0.72rem;color:#AAB4D0;
                               text-transform:uppercase;letter-spacing:0.06em;
                               margin-top:3px;">{label}</div>
                </div>"""
            for icon, val, label, color in kpi_data
        )
        st.markdown(f"""
        <div class="bd-spotlight-card"
             style="background:#111A39;border:1px solid rgba(139,92,246,0.4);
                    border-radius:12px;padding:20px 24px;
                    min-width:0;overflow:hidden;box-sizing:border-box;">
          <div style="font-weight:700;color:#F5F7FF;font-size:0.95rem;
                      margin-bottom:14px;">📈 Live Statistics</div>
          <div style="display:flex;gap:0;flex-wrap:wrap;
                      border-top:1px solid rgba(255,255,255,0.05);
                      border-radius:8px;overflow:hidden;">
            {cells_html}
          </div>
        </div>
        """, unsafe_allow_html=True)

    with lang_col:
        lang_items = [
            ("🐍", "Python",     "#00D9FF"),
            ("☕", "Java",       "#FF8C00"),
            ("🟨", "JavaScript", "#FFB000"),
            ("🔵", "C",          "#8B2CFF"),
        ]
        grid_cells = "".join(
            f"""<div style="background:#0A1028;
                            border:1px solid rgba(139,92,246,0.3);
                            border-radius:10px;padding:14px;text-align:center;">
                  <div style="font-size:1.8rem;">{icon}</div>
                  <div style="color:{color};font-weight:600;font-size:0.88rem;
                               margin-top:6px;">{lang}</div>
                </div>"""
            for icon, lang, color in lang_items
        )
        st.markdown(f"""
        <div class="bd-spotlight-card"
             style="background:#111A39;border:1px solid rgba(139,92,246,0.4);
                    border-radius:12px;padding:20px 24px;
                    min-width:0;overflow:hidden;box-sizing:border-box;">
          <div style="font-weight:700;color:#F5F7FF;font-size:0.95rem;
                      margin-bottom:14px;">🗂️ Supported Languages</div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
            {grid_cells}
          </div>
        </div>
        """, unsafe_allow_html=True)
