# pages/history.py - Analysis history with search, filter, pagination

import streamlit as st
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from components.reusable_ui import load_css, page_header, empty_state, esc, finding_card, code_html
from database.analysis_repository import (
    get_all_analyses, delete_analysis, get_analysis_by_id, rename_analysis, get_statuses
)
from utils.helpers import format_datetime, language_icon

PAGE_SIZE = 10


def _json_for(analysis_id: str) -> str:
    from reports.json_generator import generate_json
    return generate_json(get_analysis_by_id(analysis_id) or {})


def _show(analysis_id: str):
    st.session_state.view_analysis = get_analysis_by_id(analysis_id)
    st.session_state.show_detail   = True


def _render_detail():
    rec = st.session_state.get("view_analysis")
    if not (st.session_state.get("show_detail") and rec):
        return
    title, close = st.columns([5, 1])
    title.markdown(f"#### {esc(rec.get('filename', ''))}", unsafe_allow_html=True)
    if close.button("✕ Close", key="close_detail", width="stretch"):
        st.session_state.show_detail   = False
        st.session_state.view_analysis = None
        st.rerun()
    st.caption(f"{rec.get('language', '')} · {rec.get('status', '')} · "
               f"{rec.get('bugs_detected', 0)} bug(s) · "
               f"{format_datetime(rec.get('analysis_date', ''))}")
    rca = rec.get("root_cause") or {}
    if rca.get("available"):
        st.markdown(f'<div class="banner-success">🎯 Root cause: '
                    f'<strong>{esc(rca.get("top_category"))}</strong> — '
                    f'{code_html(rca.get("evidence") or rca.get("explanation") or "")}</div><br>',
                    unsafe_allow_html=True)
    findings = rec.get("findings") or []
    if not findings:
        st.success("No issues were found in this program.")
    for i, f in enumerate(findings, 1):
        finding_card(f, i)
    if st.button("📄 Open full report", key="detail_report"):
        st.session_state.view_report_id = rec["id"]
        st.session_state.active_page    = "Reports"
        st.rerun()
    st.markdown("---")


def render():
    load_css()


    page_header("🕐", "History", "Search and manage your previous code analyses.")

    _render_detail()

    # ── Filters ────────────────────────────────────────────────────────────────
    f1, f2, f3 = st.columns([3, 1.5, 1.5])
    with f1:
        search = st.text_input("Search by file name", placeholder="🔍  Search by file name...",
                               label_visibility="collapsed", key="hist_search")
    with f2:
        lang_filter = st.selectbox("Language", ["All Languages", "Python", "Java", "JavaScript", "C"],
                                   label_visibility="collapsed", key="hist_lang")
    with f3:
        status_filter = st.selectbox("Status", ["All Status"] + get_statuses(),
                                     label_visibility="collapsed", key="hist_status")

    filters = {
        "filename": search or None,
        "language": lang_filter,
        "status":   status_filter,
    }

    # ── Fetch ──────────────────────────────────────────────────────────────────
    all_records = get_all_analyses(filters)
    total       = len(all_records)

    if total == 0:
        empty_state("🕐", "No history found",
                    "Run an analysis to populate your history, or try different filter settings.")
        return

    # ── Pagination ─────────────────────────────────────────────────────────────
    if "hist_page" not in st.session_state:
        st.session_state.hist_page = 1
    total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page        = max(1, min(st.session_state.hist_page, total_pages))

    start   = (page - 1) * PAGE_SIZE
    records = all_records[start: start + PAGE_SIZE]

    # ── Table header (same column widths as the rows) ──────────────────────────
    widths = [0.4, 1.9, 1.2, 0.6, 1.9, 1.5, 2.5]
    for col, label in zip(st.columns(widths), ["#", "File Name", "Language", "Bugs",
                                               "Analysis Date", "Status", "Actions"]):
        col.markdown(
            f'<div style="color:#AAB4D0;font-size:0.78rem;text-transform:uppercase;'
            f'letter-spacing:0.05em;border-bottom:1px solid rgba(139,92,246,0.4);'
            f'padding-bottom:6px;">{label}</div>', unsafe_allow_html=True)

    # ── Rows ───────────────────────────────────────────────────────────────────
    for idx, rec in enumerate(records, start=start + 1):
        aid      = rec.get("id", "")
        fname    = rec.get("filename", "unknown")
        lang     = rec.get("language", "?")
        n_bugs   = rec.get("bugs_detected", 0)
        date_str = format_datetime(rec.get("analysis_date", ""))
        status   = rec.get("status", "")

        status_color = "#FF4444" if "Bug" in status else "#00E5A0" if status == "No Bugs" else "#FFB000"
        licon        = language_icon(lang)
        lang_color   = {"Python":"#00D9FF","Java":"#FF8C00","JavaScript":"#FFB000","C":"#8B2CFF"}.get(lang,"#AAB4D0")

        col_num, col_file, col_lang, col_bugs, col_date, col_status, col_act = st.columns(widths)
        with col_num:   st.markdown(f'<div style="color:#AAB4D0;padding:8px 0;">{idx}</div>',  unsafe_allow_html=True)
        with col_file:  st.markdown(f'<div style="color:#F5F7FF;padding:8px 0;font-weight:500;">{esc(fname[:30])}</div>', unsafe_allow_html=True)
        with col_lang:  st.markdown(f'<div style="color:{lang_color};padding:8px 0;">{licon} {lang}</div>', unsafe_allow_html=True)
        with col_bugs:  st.markdown(f'<div style="color:{"#FF4444" if n_bugs > 0 else "#00E5A0"};padding:8px 0;font-weight:700;">{n_bugs}</div>', unsafe_allow_html=True)
        with col_date:  st.markdown(f'<div style="color:#AAB4D0;font-size:0.82rem;padding:8px 0;">{date_str}</div>', unsafe_allow_html=True)
        with col_status:
            st.markdown(f'<div style="padding:8px 0;"><span style="background:rgba(255,255,255,0.05);color:{status_color};border:1px solid {status_color};border-radius:20px;padding:2px 10px;font-size:0.75rem;font-weight:600;">{esc(status)}</span></div>', unsafe_allow_html=True)
        with col_act:
            a1, a2, a3, a4 = st.columns(4)
            with a1:
                # on_click runs before the page is drawn, so the detail panel at
                # the top shows the record straight away.
                st.button("👁", key=f"view_{aid}", help="View analysis",
                          on_click=_show, args=(aid,))
            with a2:
                # Built only when clicked, so the page does not load every record.
                st.download_button("⬇", data=lambda rid=aid: _json_for(rid),
                                   file_name=f"report_{aid}.json",
                                   mime="application/json",
                                   key=f"dl_{aid}", help="Download JSON")
            with a3:
                if st.button("✏️", key=f"ren_{aid}", help="Rename"):
                    st.session_state[f"renaming_{aid}"] = True
            with a4:
                if st.button("🗑", key=f"del_{aid}", help="Delete"):
                    st.session_state[f"confirm_del_{aid}"] = True

            # ── Inline rename form ─────────────────────────────────────────
            if st.session_state.get(f"renaming_{aid}"):
                new_name = st.text_input(
                    "New filename",
                    value=fname,
                    key=f"new_name_{aid}",
                    label_visibility="collapsed",
                    placeholder="e.g. main.py",
                )
                rc1, rc2 = st.columns(2)
                with rc1:
                    if st.button("Save", key=f"save_ren_{aid}", type="primary"):
                        if new_name.strip():
                            if rename_analysis(aid, new_name.strip()):
                                st.success(f"Renamed to **{new_name.strip()}**")
                            else:
                                st.error("Rename failed.")
                        st.session_state.pop(f"renaming_{aid}", None)
                        st.rerun()
                with rc2:
                    if st.button("Cancel", key=f"can_ren_{aid}"):
                        st.session_state.pop(f"renaming_{aid}", None)
                        st.rerun()

            # ── Confirm delete ─────────────────────────────────────────────
            if st.session_state.get(f"confirm_del_{aid}"):
                st.warning(f"Delete **{fname}**?")
                y, n = st.columns(2)
                with y:
                    if st.button("Yes, delete", key=f"yes_{aid}"):
                        delete_analysis(aid)
                        if (st.session_state.get("view_analysis") or {}).get("id") == aid:
                            st.session_state.view_analysis = None
                        st.session_state.pop(f"confirm_del_{aid}", None)
                        st.session_state.hist_page = 1
                        st.rerun()
                with n:
                    if st.button("Cancel", key=f"no_{aid}"):
                        st.session_state.pop(f"confirm_del_{aid}", None)
                        st.rerun()

        st.markdown('<hr style="border-color:rgba(255,255,255,0.04);margin:0;">', unsafe_allow_html=True)

    # ── Pagination controls ────────────────────────────────────────────────────
    st.markdown("<br>", unsafe_allow_html=True)
    info_col, page_col = st.columns([2, 3])
    with info_col:
        st.markdown(f'<div style="color:#AAB4D0;font-size:0.85rem;padding-top:8px;">'
                    f'Showing {start+1}–{min(start+PAGE_SIZE, total)} of {total} analyses</div>',
                    unsafe_allow_html=True)
    with page_col:
        pc = st.columns(7)
        # Prev
        if pc[0].button("«", key="pg_prev", disabled=(page == 1)):
            st.session_state.hist_page = page - 1
            st.rerun()
        # Page numbers (show up to 5)
        first         = max(1, min(page - 2, total_pages - 4))
        pages_to_show = list(range(first, min(total_pages, first + 4) + 1))
        for i, p_num in enumerate(pages_to_show, 1):
            if i < len(pc) - 1:
                label = str(p_num)
                if pc[i].button(label, key=f"pg_{p_num}", type="primary" if p_num == page else "secondary"):
                    st.session_state.hist_page = p_num
                    st.rerun()
        # Next
        if pc[-1].button("»", key="pg_next", disabled=(page == total_pages)):
            st.session_state.hist_page = page + 1
            st.rerun()
