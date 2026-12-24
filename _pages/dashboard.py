# pages/dashboard.py - Live analytics dashboard

import streamlit as st
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from components.reusable_ui import load_css, page_header, empty_state, esc, card
from components.charts import donut_chart, bar_chart, line_chart
from database.analysis_repository import get_dashboard_stats, get_all_analyses
from evaluation.model_comparison import (
    get_defect_prediction_comparison, get_log_classification_comparison,
)
from utils.helpers import format_datetime, language_icon


TIME_FILTERS = {
    "Today":        1,
    "Last 7 Days":  7,
    "Last 30 Days": 30,
    "Last 90 Days": 90,
    "All Time":     None,
}

BUG_TYPE_ORDER = [
    "Syntax Error", "Runtime Error", "Logical Error", "Type Error",
    "Null Reference", "Index / Boundary Error", "Security Risk",
    "Code Quality", "Warning", "Compile Error", "Other",
]


def render():
    load_css()


    page_header("📊", "Project Dashboard",
                "Overall analysis, bug statistics and system performance at a glance.")

    # ── Time filter ────────────────────────────────────────────────────────────
    hdr_col, filt_col = st.columns([3, 1])
    with filt_col:
        time_label = st.selectbox("Time Range", list(TIME_FILTERS.keys()),
                                  index=2, key="dash_time", label_visibility="collapsed")
    days = TIME_FILTERS[time_label]

    # ── Load stats ─────────────────────────────────────────────────────────────
    try:
        stats = get_dashboard_stats(days=days)
    except Exception as e:
        st.error(f"Database error: {e}")
        return

    total     = stats.get("total_analyses", 0)
    n_bugs    = stats.get("bugs_detected", 0)
    clean     = stats.get("clean_programs", 0)
    fixes     = stats.get("fixes_suggested", 0)
    lang_dist = stats.get("lang_distribution", {})
    bug_types = stats.get("bug_type_distribution", {})
    trend     = stats.get("trend", [])

    # ── KPI row ────────────────────────────────────────────────────────────────
    k1, k2, k3, k4 = st.columns(4)
    kpi_specs = [
        (k1, total,  "Total Analyses", "📊", "#8B2CFF"),
        (k2, n_bugs, "Bugs Detected",  "🐛", "#FF4444"),
        (k3, clean,  "Programs Clean", "✅", "#00E5A0"),
        (k4, fixes,  "Fixes Suggested","💡", "#FFB000"),
    ]
    for col, val, label, icon, color in kpi_specs:
        with col:
            st.markdown(f"""
            <div class="bd-spotlight-card bd-spotlight-card--water"
                 style="background:#111A39;border:1px solid rgba(139,92,246,0.4);
                        border-top:3px solid {color};border-radius:12px;
                        padding:16px 18px;text-align:center;">
              <div style="font-size:1.5rem;">{icon}</div>
              <div style="font-size:2.2rem;font-weight:800;color:#F5F7FF;">{val}</div>
              <div style="font-size:0.78rem;color:#AAB4D0;text-transform:uppercase;
                           letter-spacing:0.06em;">{label}</div>
            </div>
            """, unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    # ── Charts row 1: donut + bar ──────────────────────────────────────────────
    chart1, chart2 = st.columns(2)

    with chart1, card("lang", "🗂️ Bug Distribution by Language"):
        st.plotly_chart(donut_chart(lang_dist), width="stretch", key="dash_donut")

    with chart2, card("types", "🐛 Findings by Type"):
        ordered_types = {k: bug_types[k] for k in BUG_TYPE_ORDER if k in bug_types}
        ordered_types.update({k: v for k, v in bug_types.items() if k not in ordered_types})
        st.plotly_chart(bar_chart(ordered_types), width="stretch", key="dash_bar")

    # ── Charts row 2: trend + recent ───────────────────────────────────────────
    trend_col, recent_col = st.columns(2)

    with trend_col, card("trend", "📈 Analysis Trend"):
        st.plotly_chart(line_chart(trend), width="stretch", key="dash_trend")

    with recent_col, card("recent", "📋 Recent Analyses"):
        recent = get_all_analyses({"limit": 6})
        if not recent:
            st.caption("No analyses yet.")
        else:
            rows = "".join(
                f'<tr><td>{esc((r.get("filename") or "")[:24])}</td>'
                f'<td>{language_icon(r.get("language", ""))} {esc(r.get("language", ""))}</td>'
                f'<td style="color:{"#FF4444" if "Bug F" in r.get("status", "") else "#00E5A0"};">'
                f'{esc(r.get("status", ""))}</td>'
                f'<td style="color:#AAB4D0;font-size:0.78rem;">'
                f'{format_datetime(r.get("analysis_date", ""))}</td></tr>'
                for r in recent)
            # One call: a table split over several st.markdown calls falls apart.
            st.markdown('<div style="overflow-x:auto;"><table class="bd-table"><thead><tr><th>File</th>'
                        '<th>Language</th><th>Result</th><th>Date</th></tr></thead>'
                        f'<tbody>{rows}</tbody></table></div>', unsafe_allow_html=True)
        if st.button("View All →", key="dash_view_all", help="Go to History"):
            st.session_state.active_page = "History"
            st.rerun()

    # ── Model comparison ───────────────────────────────────────────────────────
    with card("models", "🤖 Model Performance"):
        st.caption("Measured on a held-out 20% of synthetic data. The log messages are generated from "
                   "shared templates, so near-perfect log scores do not predict real-world accuracy.")
        left, right = st.columns(2)
        for col, title, data in (
                (left, "Defect prediction", get_defect_prediction_comparison()),
                (right, "Log classification", get_log_classification_comparison())):
            with col:
                st.markdown(f"**{title}**")
                st.dataframe(
                    [{"Model": r["model"], **{
                        k.capitalize() if k != "f1" else "F1":
                        f"{r[k] * 100:.1f}%" if isinstance(r[k], float) else str(r[k])
                        for k in ("accuracy", "precision", "recall", "f1")}} for r in data],
                    hide_index=True, width="stretch")

    # Empty state
    if total == 0:
        st.markdown("<br>", unsafe_allow_html=True)
        empty_state("📊", "No analyses yet",
                    "Run your first code analysis to populate the dashboard with real data.")
