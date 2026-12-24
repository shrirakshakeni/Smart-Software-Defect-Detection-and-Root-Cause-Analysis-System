# pages/reports.py - Analysis report viewer with PDF/JSON/CSV download

import streamlit as st
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from components.reusable_ui import (
    load_css, page_header, code_display, empty_state, esc, code_html, card
)
from database.analysis_repository import get_all_analyses, get_analysis_by_id
from reports.pdf_generator import generate_pdf
from reports.json_generator import generate_json
from reports.csv_generator import generate_csv
from utils.helpers import format_datetime, language_icon


def render():
    load_css()


    page_header("📄", "Analysis Report",
                "Detailed bug detection and root cause analysis report.")

    # ── Determine which record to show ────────────────────────────────────────
    pre_id        = st.session_state.get("view_report_id")
    latest_mem    = st.session_state.get("latest_analysis")
    all_recs      = get_all_analyses()

    if all_recs:
        # Options are record ids: two analyses may share name, minute and status.
        by_id = {r["id"]: r for r in all_recs}
        if pre_id in by_id:
            st.session_state["report_select"] = pre_id
        elif st.session_state.get("report_select") not in by_id:
            st.session_state.pop("report_select", None)

        def _label(rid):
            r = by_id[rid]
            return (f"{r['filename']}  ·  {r['language']}  ·  "
                    f"{format_datetime(r['analysis_date'])}  ·  {r['status']}")

        sel_col, _ = st.columns([4, 1])
        with sel_col:
            selected_id = st.selectbox(
                "Select analysis to view", list(by_id), format_func=_label,
                label_visibility="collapsed", key="report_select",
            )
        record = get_analysis_by_id(selected_id)

        if record is None and latest_mem and latest_mem.get("id") == selected_id:
            record = latest_mem

    elif latest_mem:
        record = latest_mem
        st.info(
            "ℹ️ This analysis has not been saved to History yet. "
            "The report shown is from the current session only.",
            icon=None,
        )
    else:
        empty_state("📄", "No reports available",
                    "Run a code analysis first to generate a report.")
        return

    if record is None:
        st.error("Could not load the selected analysis.")
        return

    st.session_state.pop("view_report_id", None)

    # ── Download buttons ───────────────────────────────────────────────────────
    d1, d2, d3 = st.columns(3)
    with d1:
        try:
            pdf_bytes = generate_pdf(record)
            st.download_button(
                "📥 Download PDF", data=pdf_bytes,
                file_name=f"BugDetector_{record['id']}.pdf",
                mime="application/pdf",
                width="stretch", key="rpt_pdf",
            )
        except Exception as e:
            from utils.logger import get_logger
            get_logger("reports.pdf").error(f"PDF generation failed: {e}")
            st.button("PDF unavailable", disabled=True, width="stretch", help=str(e))
    with d2:
        json_str = generate_json(record)
        st.download_button(
            "📋 Download JSON", data=json_str,
            file_name=f"BugDetector_{record['id']}.json",
            mime="application/json",
            width="stretch", key="rpt_json",
        )
    with d3:
        csv_str = generate_csv(record)
        st.download_button(
            "📊 Download CSV", data=csv_str,
            file_name=f"BugDetector_{record['id']}.csv",
            mime="text/csv",
            width="stretch", key="rpt_csv",
        )

    st.markdown("<br>", unsafe_allow_html=True)

    # ── Report header info card (spotlight) ───────────────────────────────────
    lang     = record.get("language", "")
    status   = esc(record.get("status", ""))
    fname    = esc(record.get("filename", ""))
    date_str = format_datetime(record.get("analysis_date", ""))
    n_bugs   = record.get("bugs_detected", 0)
    metrics  = record.get("metrics", {})
    loc      = metrics.get("loc", "N/A")

    status_color = "#FF4444" if "Bug" in status else "#00E5A0"
    lang_color   = {"Python":"#00D9FF","Java":"#FF8C00",
                    "JavaScript":"#FFB000","C":"#8B2CFF"}.get(lang,"#AAB4D0")
    licon        = language_icon(lang)

    st.markdown(f"""
    <div class="bd-spotlight-card bd-spotlight-card--water"
         style="background:#111A39;border:1px solid rgba(139,92,246,0.4);
                border-radius:12px;padding:16px 24px;margin-bottom:16px;">
      <div style="display:flex;flex-wrap:wrap;gap:24px;align-items:center;">
        <div>
          <span style="color:#AAB4D0;font-size:0.78rem;">File:</span>&nbsp;
          <span style="color:#8B2CFF;font-weight:700;">{fname}</span>
        </div>
        <div>
          <span style="color:#AAB4D0;font-size:0.78rem;">Language:</span>&nbsp;
          <span style="color:{lang_color};font-weight:600;">{licon} {lang}</span>
        </div>
        <div>
          <span style="color:#AAB4D0;font-size:0.78rem;">Analysed On:</span>&nbsp;
          <span style="color:#F5F7FF;">{date_str}</span>
        </div>
        <div>
          <span style="background:rgba(255,255,255,0.05);color:{status_color};
                       border:1px solid {status_color};border-radius:20px;
                       padding:3px 12px;font-size:0.82rem;font-weight:600;">
            {status}
          </span>
        </div>
      </div>
    </div>
    """, unsafe_allow_html=True)

    # ── Summary KPI cards (spotlight) ─────────────────────────────────────────
    sk1, sk2, sk3, sk4 = st.columns(4)
    rca      = record.get("root_cause") or {}
    top_rc   = rca.get("top_category", "N/A") if rca.get("available") else "N/A"
    findings = record.get("findings", [])
    top_type = findings[0].get("bug_type","N/A") if findings else "None"

    summary_items = [
        (sk1, "📏 Total Lines",    str(loc),     "#00D9FF"),
        (sk2, "🐛 Total Bugs",     str(n_bugs),  "#FF4444"),
        (sk3, "⚠️ Error Type",    top_type,     "#FFB000"),
        (sk4, "🎯 Root Cause",     top_rc,       "#00E5A0"),
    ]
    for col, label, value, color in summary_items:
        with col:
            st.markdown(f"""
            <div class="bd-spotlight-card bd-spotlight-card--water"
                 style="background:#111A39;border:1px solid rgba(139,92,246,0.4);
                        border-top:3px solid {color};border-radius:10px;
                        padding:14px;text-align:center;">
              <div style="color:#AAB4D0;font-size:0.75rem;">{label}</div>
              <div style="color:{color};font-size:1.1rem;font-weight:800;
                           margin-top:4px;">{value}</div>
            </div>
            """, unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    # ── Two-panel: source + details ────────────────────────────────────────────
    src_col, detail_col = st.columns([1, 1], gap="medium")

    with src_col, card("report_source", "&lt;/&gt; Source Code"):
        code_text = record.get("code_text", "")
        if code_text:
            # Highlight only lines with real bugs (severity >= Medium, not Code Quality).
            # Lint-only warnings such as "imported but unused" are excluded so that
            # valid import statements are never coloured red.
            from analyzers.common import is_bug
            highlight = [
                f.get("line_number")
                for f in findings
                if f.get("line_number") and is_bug(f)
            ]
            code_display(code_text, highlight_lines=highlight, max_lines=400)
        else:
            st.caption("Source code not stored.")

    with detail_col, card("report_detail"):
        tab_bug, tab_rca, tab_fix, tab_fl = st.tabs(
            ["ℹ️ Bug Details", "🎯 Root Cause", "🔧 Suggested Fix", "🧪 Fault Localisation"]
        )

        with tab_bug:
            if not findings:
                st.markdown('<div class="banner-success">✅ No bugs detected.</div>',
                            unsafe_allow_html=True)
            else:
                for i, f in enumerate(findings, 1):
                    btype = esc(f.get("bug_type","?"))
                    line  = f.get("line_number") or "?"
                    msg   = esc(f.get("message",""))
                    desc  = esc(f.get("description","")).replace("\n", "<br>")
                    sev   = f.get("severity","Info")
                    sev_colors = {"Critical":"#FF4444","High":"#FF8C00",
                                  "Medium":"#FFB000","Low":"#00E5A0","Info":"#00D9FF"}
                    sc = sev_colors.get(sev,"#AAB4D0")
                    st.markdown(f"""
                    <div style="margin-bottom:12px;padding:12px;background:#0D1330;
                                border-radius:8px;border-left:3px solid {sc};">
                      <div style="color:#F5F7FF;font-weight:700;">
                        {btype} &nbsp;
                        <span style="font-size:0.75rem;color:{sc};">[{sev}]</span>
                      </div>
                      <div style="color:#AAB4D0;font-size:0.82rem;margin:4px 0;">
                        Line {line} · {msg}
                      </div>
                      <div style="color:#AAB4D0;font-size:0.8rem;">{desc}</div>
                    </div>
                    """, unsafe_allow_html=True)

        with tab_rca:
            rca_data = record.get("root_cause") or {}
            if rca_data.get("available"):
                st.markdown(f"""
                <div style="background:rgba(0,229,160,0.06);border:1px solid rgba(0,229,160,0.3);
                            border-radius:10px;padding:14px 18px;margin-bottom:12px;">
                  <div style="font-weight:700;color:#00E5A0;margin-bottom:6px;">
                    🎯 Probable Root Cause
                  </div>
                  <div style="font-size:1.1rem;color:#F5F7FF;">{esc(rca_data.get("top_category", ""))}</div>
                  <div style="color:#AAB4D0;font-size:0.85rem;">{esc(rca_data.get("explanation", ""))}</div>
                  <div style="color:#AAB4D0;font-size:0.78rem;margin-top:4px;">
                    Based on {esc(rca_data.get("basis", "log classifier"))}
                  </div>
                </div>
                """, unsafe_allow_html=True)
                st.markdown("**All candidates:**")
                for t in rca_data.get("top3", []):
                    bar_width = int((t.get("probability") or 0) * 100)
                    st.markdown(f"""
                    <div style="margin-bottom:8px;">
                      <div style="display:flex;justify-content:space-between;
                                  color:#AAB4D0;font-size:0.82rem;margin-bottom:3px;">
                        <span>#{t['rank']} {esc(t['category'])}</span>
                        <span>{(t.get('probability') or 0)*100:.1f}%</span>
                      </div>
                      <div style="background:#0D1330;border-radius:4px;height:6px;">
                        <div style="background:linear-gradient(90deg,#8B2CFF,#00D9FF);
                                    width:{bar_width}%;height:6px;border-radius:4px;"></div>
                      </div>
                      <div style="color:#8590B0;font-size:0.78rem;margin-top:3px;">{code_html(t.get("evidence") or "")}</div>
                    </div>
                    """, unsafe_allow_html=True)
                st.markdown(f'<div style="color:#AAB4D0;font-size:0.75rem;margin-top:8px;">'
                            f'{esc(rca_data.get("note",""))}</div>', unsafe_allow_html=True)
            else:
                reason = rca_data.get("reason",
                                      "No log data provided for root-cause classification.")
                st.markdown(f'<div class="banner-info">ℹ️ {esc(reason)}</div>',
                            unsafe_allow_html=True)

        with tab_fix:
            fixes = record.get("fixes", [])
            if not fixes:
                st.markdown(
                    '<div class="banner-info">'
                    'ℹ️ No fix suggestions available for this analysis.'
                    '</div>',
                    unsafe_allow_html=True,
                )
            else:
                for i, fx in enumerate(fixes, 1):
                    fixed = (fx.get("fixed_code") or "").strip("\n")
                    code_block = (
                        f'<div style="color:#AAB4D0;font-size:0.76rem;margin:6px 0 3px;">Suggested correction:</div>'
                        f'<div class="fix-code" style="color:#00E5A0;">{code_html(fixed)}</div>'
                        if fixed else "")
                    st.markdown(
                        f'<div style="background:#0D1330;border:1px solid rgba(255,176,0,0.3);'
                        f'border-radius:10px;padding:14px;margin-bottom:12px;">'
                        f'<div style="color:#FFB000;font-weight:700;">Fix {i} · Line '
                        f'{fx.get("line_number") or "?"} · {esc(fx.get("fix_type", ""))}</div>'
                        f'{code_block}'
                        f'<div style="color:#AAB4D0;font-size:0.82rem;margin-top:8px;">'
                        f'{esc(fx.get("explanation", ""))}</div></div>',
                        unsafe_allow_html=True)
                st.caption(f"⚠️ {fixes[0].get('disclaimer', '')}")

        with tab_fl:
            ranked = (record.get("fault_localization") or {}).get("ranked_statements") or []
            if not ranked:
                st.info("No test-coverage data was supplied for this analysis.")
            else:
                st.dataframe(
                    [{"Rank": r.get("rank"), "Line": r.get("line_number"),
                      "Statement": r.get("statement"), "Failing": r.get("ef"),
                      "Passing": r.get("ep"), "Ochiai": r.get("ochiai_score")} for r in ranked],
                    hide_index=True, width="stretch")
