# _pages/settings.py - Application Settings page

import os
import sys

import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from components.reusable_ui import load_css, page_header
from database.settings_repository import get_setting, set_setting

# ── Default values ─────────────────────────────────────────────────────────────
DEFAULTS = {
    "theme":             "Dark",
    "font_size":         "Medium",
    "default_language":  "Python",
    "auto_run":          "False",
    "max_issues":        "20",
    "enable_fixes":      "True",
    "confirm_fixes":     "True",
    "show_diff":         "True",
}

SECTION_STYLE = (
    "background:#111A39;border:1px solid rgba(139,92,246,0.4);"
    "border-radius:12px;padding:20px 24px;margin-bottom:18px;"
)

LABEL_STYLE = (
    "font-weight:700;color:#F5F7FF;font-size:0.95rem;"
    "margin-bottom:12px;letter-spacing:0.02em;"
)

NOTE_STYLE = (
    "background:rgba(0,217,255,0.08);border-left:3px solid #00D9FF;"
    "padding:9px 14px;border-radius:6px;color:#AAB4D0;"
    "font-size:0.83rem;margin-top:8px;"
)


def _bool(val: str) -> bool:
    return str(val).lower() == "true"


def render():
    load_css()
    page_header("⚙️", "Settings", "Customise appearance, analysis defaults and fix suggestions")

    # ── Load current values from DB ────────────────────────────────────────────
    cur_theme            = get_setting("theme",            DEFAULTS["theme"])
    cur_font_size        = get_setting("font_size",        DEFAULTS["font_size"])
    cur_default_language = get_setting("default_language", DEFAULTS["default_language"])
    cur_auto_run         = _bool(get_setting("auto_run",   DEFAULTS["auto_run"]))
    cur_max_issues       = get_setting("max_issues",    DEFAULTS["max_issues"])
    cur_enable_fixes     = _bool(get_setting("enable_fixes",  DEFAULTS["enable_fixes"]))
    cur_confirm_fixes    = _bool(get_setting("confirm_fixes", DEFAULTS["confirm_fixes"]))
    cur_show_diff        = _bool(get_setting("show_diff",     DEFAULTS["show_diff"]))

    # ── SECTION 1 — Appearance ─────────────────────────────────────────────────
    st.markdown(f'<div style="{SECTION_STYLE}">', unsafe_allow_html=True)
    st.markdown(f'<div style="{LABEL_STYLE}">🎨 Appearance</div>', unsafe_allow_html=True)

    col1, col2 = st.columns(2)
    with col1:
        theme = st.selectbox(
            "Theme",
            options=["Dark", "Light"],
            index=["Dark", "Light"].index(cur_theme) if cur_theme in ["Dark", "Light"] else 0,
            key="setting_theme",
        )
    with col2:
        font_size = st.selectbox(
            "Font Size",
            options=["Small", "Medium", "Large"],
            index=["Small", "Medium", "Large"].index(cur_font_size)
                  if cur_font_size in ["Small", "Medium", "Large"] else 1,
            key="setting_font_size",
        )

    st.markdown(
        f'<div style="{NOTE_STYLE}">'
        "ℹ️ Theme and font-size changes are stored immediately. "
        "The full visual theme takes effect on the next page reload."
        "</div>",
        unsafe_allow_html=True,
    )
    st.markdown("</div>", unsafe_allow_html=True)

    # ── SECTION 2 — Analysis Defaults ─────────────────────────────────────────
    st.markdown(f'<div style="{SECTION_STYLE}">', unsafe_allow_html=True)
    st.markdown(f'<div style="{LABEL_STYLE}">🔍 Analysis Defaults</div>', unsafe_allow_html=True)

    lang_options = ["Python", "Java", "JavaScript", "C"]
    col3, col4 = st.columns(2)
    with col3:
        default_language = st.selectbox(
            "Default Language",
            options=lang_options,
            index=lang_options.index(cur_default_language)
                  if cur_default_language in lang_options else 0,
            key="setting_default_language",
        )
    with col4:
        # Options: numeric strings + "0" = Unlimited
        _issue_options  = ["10", "20", "30", "50", "0"]
        _issue_labels   = ["10", "20", "30", "50", "Unlimited (No Limit)"]
        # Resolve stored value → index (fall back to "20" = index 1)
        _stored = str(cur_max_issues) if str(cur_max_issues) in _issue_options else "20"
        _issue_idx = _issue_options.index(_stored)
        _selected_label = st.selectbox(
            "Max Issues to Display",
            options=_issue_labels,
            index=_issue_idx,
            key="setting_max_issues",
            help="Limits only the number of findings shown. "
                 "Bug detection always runs in full regardless of this setting.",
        )
        # Map label back to the stored value ("0" for Unlimited)
        max_issues = _issue_options[_issue_labels.index(_selected_label)]

    auto_run = st.toggle(
        "Auto-run analysis on file upload",
        value=cur_auto_run,
        key="setting_auto_run",
    )

    st.markdown("</div>", unsafe_allow_html=True)

    # ── SECTION 3 — Fix Suggestions ───────────────────────────────────────────
    st.markdown(f'<div style="{SECTION_STYLE}">', unsafe_allow_html=True)
    st.markdown(f'<div style="{LABEL_STYLE}">💡 Fix Suggestions</div>', unsafe_allow_html=True)

    fix_col1, fix_col2, fix_col3 = st.columns(3)
    with fix_col1:
        enable_fixes = st.toggle(
            "Enable fix suggestions",
            value=cur_enable_fixes,
            key="setting_enable_fixes",
        )
    with fix_col2:
        confirm_fixes = st.toggle(
            "Confirm before applying fixes",
            value=cur_confirm_fixes,
            key="setting_confirm_fixes",
        )
    with fix_col3:
        show_diff = st.toggle(
            "Show diff view",
            value=cur_show_diff,
            key="setting_show_diff",
        )

    st.markdown("</div>", unsafe_allow_html=True)

    # ── Action buttons ─────────────────────────────────────────────────────────
    btn_save, btn_reset, _ = st.columns([1, 1, 4])

    with btn_save:
        if st.button("💾  Save Settings", key="btn_save_settings", use_container_width=True):
            set_setting("theme",            theme)
            set_setting("font_size",        font_size)
            set_setting("default_language", default_language)
            set_setting("auto_run",         str(auto_run))
            set_setting("max_issues",       max_issues)
            set_setting("enable_fixes",     str(enable_fixes))
            set_setting("confirm_fixes",    str(confirm_fixes))
            set_setting("show_diff",        str(show_diff))
            st.success("✅ Settings saved successfully.")

    with btn_reset:
        if st.button("🔄  Reset to Defaults", key="btn_reset_settings", use_container_width=True):
            st.session_state["confirm_reset"] = True

    # ── Reset confirmation dialog ──────────────────────────────────────────────
    if st.session_state.get("confirm_reset"):
        st.warning(
            "⚠️ This will restore all settings to their original defaults. "
            "Your analysis history, database records and project files will NOT be affected."
        )
        yes_col, no_col, _ = st.columns([1, 1, 4])
        with yes_col:
            if st.button("✅ Yes, Reset", key="confirm_reset_yes"):
                for key, val in DEFAULTS.items():
                    set_setting(key, val)
                st.session_state["confirm_reset"] = False
                st.success("✅ All settings reset to defaults.")
                st.rerun()
        with no_col:
            if st.button("❌ Cancel", key="confirm_reset_no"):
                st.session_state["confirm_reset"] = False
                st.rerun()
