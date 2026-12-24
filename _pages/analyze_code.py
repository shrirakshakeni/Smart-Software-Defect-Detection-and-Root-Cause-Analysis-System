# _pages/analyze_code.py - Analyze Code page

import streamlit as st
import json, os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from components.reusable_ui import (
    load_css, page_header, finding_card, code_display, esc, code_html,
)
from components.charts import feature_importance_bar, rca_probability_bar
from backend.analysis_engine import run_analysis
from database.analysis_repository import insert_analysis
from utils.validators import validate_code_input, validate_file_upload, validate_coverage_input
from utils.security import prevent_path_traversal

# ── Constants ──────────────────────────────────────────────────────────────────

LANG_OPTIONS = ["Python", "Java", "JavaScript", "C"]

LANG_ICONS = {"Python": "🐍", "Java": "☕", "JavaScript": "🟨", "C": "🔵"}

LANG_DEFAULTS = {
    "Python":     "main.py",
    "Java":       "Main.java",
    "JavaScript": "main.js",
    "C":          "main.c",
}

LANG_EXTENSIONS = {
    "Python":     ".py",
    "Java":       ".java",
    "JavaScript": ".js",
    "C":          ".c",
}

COVERAGE_EXAMPLE = json.dumps({
    "total_failing": 3,
    "total_passing": 7,
    "statements": [
        {"line": 6, "statement": "result = divide(num1, num2)", "ef": 3, "ep": 1},
        {"line": 2, "statement": "return a / b",               "ef": 3, "ep": 2},
        {"line": 5, "statement": "num2 = 0",                   "ef": 0, "ep": 7},
    ]
}, indent=2)


# ── Session-state helpers ──────────────────────────────────────────────────────

def _init_state():
    """Initialise every session-state key this page uses, once per session."""
    # Read saved default language from settings (falls back to Python)
    try:
        from database.settings_repository import get_setting as _gs
        _saved_lang = _gs("default_language", "Python")
        if _saved_lang not in ("Python", "Java", "JavaScript", "C"):
            _saved_lang = "Python"
    except Exception:
        _saved_lang = "Python"

    defaults = {
        "ac_language":          _saved_lang, # uses saved default language
        "ac_filename":          LANG_DEFAULTS.get(_saved_lang, "main.py"),
        "ac_filename_key":      0,
        "ac_code":              "",
        "ac_code_key":          0,
        "ac_err_msg":           "",
        "ac_stack_tr":          "",
        "ac_app_logs":          "",
        "ac_coverage":          "",
        "ac_upload_key":        0,
        "ac_analysis_result":   None,
        "ac_last_saved_id":     None,
        "ac_using_upload":      False,
        "ac_upload_filename":   "",
        "ac_upload_code":       "",
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def _clear_state():
    """Reset all inputs and results. Does NOT delete saved History records."""
    lang = st.session_state.get("ac_language", "Python")
    st.session_state["ac_filename"]        = LANG_DEFAULTS.get(lang, "main.py")
    st.session_state["ac_filename_key"]    = st.session_state.get("ac_filename_key", 0) + 1
    st.session_state["ac_code"]            = ""
    # Cycle the code-editor widget key so Streamlit mounts a fresh text_area
    # that respects value="" — the static key would otherwise restore the old text.
    st.session_state["ac_code_key"]        = st.session_state.get("ac_code_key", 0) + 1
    st.session_state["ac_err_msg"]         = ""
    st.session_state["ac_stack_tr"]        = ""
    st.session_state["ac_app_logs"]        = ""
    st.session_state["ac_coverage"]        = ""
    st.session_state["ac_upload_key"]      = st.session_state.get("ac_upload_key", 0) + 1
    st.session_state["ac_analysis_result"] = None
    st.session_state["ac_last_saved_id"]   = None
    st.session_state["ac_using_upload"]    = False
    st.session_state["ac_upload_filename"] = ""
    st.session_state["ac_upload_code"]     = ""


def _auto_update_filename_for_language(new_lang: str):
    """
    When the user switches language, update the filename and cycle the
    filename widget key so Streamlit mounts a fresh widget showing the
    new default — bypassing the widget's cached internal value.
    """
    old_filename = st.session_state.get("ac_filename", "")
    old_lang     = st.session_state.get("ac_language", "Python")

    # If the filename still equals the old default, replace with the new default.
    if old_filename == LANG_DEFAULTS.get(old_lang, ""):
        st.session_state["ac_filename"] = LANG_DEFAULTS.get(new_lang, "main.py")
    else:
        # Preserve the user's custom base name, update only the extension.
        base    = os.path.splitext(old_filename)[0] or "program"
        new_ext = LANG_EXTENSIONS.get(new_lang, ".txt")
        st.session_state["ac_filename"] = base + new_ext

    # Cycle the widget key so the text_input renders with the new value.
    st.session_state["ac_filename_key"] = st.session_state.get("ac_filename_key", 0) + 1
    st.session_state["ac_language"]     = new_lang


# ── Main render ───────────────────────────────────────────────────────────────

def render():
    load_css()
    _init_state()

    page_header(
        "&lt;/&gt;",
        "Analyze Code",
        "Select a language, enter your program, and run AI/ML analysis to detect bugs, "
        "find root cause, and get fix suggestions.",
    )

    # ── 1. Programming Language Selection ─────────────────────────────────────
    st.markdown(
        '<div style="color:#AAB4D0;font-size:0.85rem;font-weight:600;'
        'margin-bottom:8px;">Programming Language:</div>',
        unsafe_allow_html=True,
    )

    lang_cols = st.columns(4)
    for col, lang in zip(lang_cols, LANG_OPTIONS):
        with col:
            is_active = st.session_state["ac_language"] == lang
            if st.button(
                f"{LANG_ICONS[lang]}  {lang}",
                key=f"lang_btn_{lang}",
                width="stretch",
                type="primary" if is_active else "secondary",
            ):
                if not is_active:
                    _auto_update_filename_for_language(lang)
                    st.rerun()

    st.markdown("<div style='margin-bottom:16px;'></div>", unsafe_allow_html=True)

    # ── 2. Two-panel layout ────────────────────────────────────────────────────
    left_col, right_col = st.columns([1, 1], gap="medium")

    with left_col:
        _render_input_panel()

    with right_col:
        _render_results_panel()


# ── Input panel ───────────────────────────────────────────────────────────────

def _render_input_panel():
    """Left panel: filename, code editor, optional extras, action buttons."""

    lang = st.session_state["ac_language"]

    # ── 2a. Program File Name ──────────────────────────────────────────────────
    # The widget key includes ac_filename_key, which is incremented whenever
    # the language changes.  This forces Streamlit to mount a brand-new widget
    # that respects the updated value= argument instead of returning the old
    # cached widget value — which was the root cause of the stale-filename bug.
    new_filename = st.text_input(
        "Program File Name",
        value=st.session_state["ac_filename"],
        placeholder=LANG_DEFAULTS.get(lang, "program.txt"),
        key=f"ac_filename_{st.session_state['ac_filename_key']}",
        help="Filename for this analysis. Extension updates automatically when you change language.",
    )
    # Safe: widget key ≠ backing state key, so this write never conflicts.
    st.session_state["ac_filename"] = new_filename

    # ── Tabs: Paste / Upload / Logs / Coverage ─────────────────────────────────
    input_tab, file_tab, log_tab, cov_tab = st.tabs([
        "</> Paste Code", "📁 Upload File", "⚠️ Error / Logs", "🧪 Test Coverage"
    ])

    # ── Paste Code tab ─────────────────────────────────────────────────────────
    with input_tab:
        new_code = st.text_area(
            "Paste your program here",
            value=st.session_state["ac_code"],
            height=320,
            placeholder=(
                "Paste or type your Python, Java, JavaScript or C program here...\n\n"
                "Example (Python):\n"
                "def divide(a, b):\n"
                "    return a / b\n\n"
                "result = divide(10, 0)\n"
                "print(result)"
            ),
            label_visibility="collapsed",
            # Key includes ac_code_key so cycling it forces Streamlit to mount
            # a brand-new widget with value="" after Clear Code is clicked.
            # A static key would cause Streamlit to ignore value= on reruns
            # and restore the previously-typed text from its internal cache.
            key=f"ac_code_widget_{st.session_state['ac_code_key']}",
        )
        # Persist editor content to state (key != backing state key — no conflict)
        st.session_state["ac_code"] = new_code

    # ── Upload File tab ────────────────────────────────────────────────────────
    with file_tab:
        uploaded = st.file_uploader(
            "Upload source file (.py, .java, .js, .c)",
            type=["py", "java", "js", "jsx", "mjs", "c", "h"],
            key=f"ac_uploader_{st.session_state['ac_upload_key']}",
        )
        if uploaded:
            ok, err, detected_lang = validate_file_upload(uploaded)
            if not ok:
                st.error(err)
                st.session_state["ac_using_upload"]    = False
                st.session_state["ac_upload_filename"] = ""
                st.session_state["ac_upload_code"]     = ""
            else:
                fname = prevent_path_traversal(uploaded.name)
                code  = uploaded.getvalue().decode("utf-8-sig", errors="replace")
                st.session_state["ac_upload_filename"] = fname
                st.session_state["ac_upload_code"]     = code
                st.session_state["ac_using_upload"]    = True
                # Only when a new file arrives: set the language and file name
                # once, so the user can still change them afterwards.
                if st.session_state.get("ac_upload_id") != uploaded.file_id:
                    st.session_state["ac_upload_id"] = uploaded.file_id
                    _auto_update_filename_for_language(detected_lang)
                    st.session_state["ac_filename"] = fname
                    # ── Auto-run: trigger analysis immediately if setting is ON ──
                    try:
                        from database.settings_repository import get_setting as _gs
                        _auto = _gs("auto_run", "False").lower() == "true"
                    except Exception:
                        _auto = False
                    if _auto:
                        st.session_state["ac_trigger_auto_run"] = True
                    st.rerun()
                st.success(f"✅ Loaded: **{fname}**  ·  Detected: **{detected_lang}**")
                code_display(code, max_lines=30)
        else:
            # Uploader cleared
            if st.session_state.get("ac_using_upload"):
                st.session_state["ac_using_upload"]    = False
                st.session_state["ac_upload_filename"] = ""
                st.session_state["ac_upload_code"]     = ""

    # ── Error / Logs tab ───────────────────────────────────────────────────────
    with log_tab:
        st.markdown(
            '<div style="color:#AAB4D0;font-size:0.82rem;margin-bottom:4px;">'
            'Enter compiler errors, runtime exceptions, or stack traces:</div>',
            unsafe_allow_html=True,
        )
        new_err = st.text_area(
            "Error Message",
            value=st.session_state["ac_err_msg"],
            height=80,
            placeholder="e.g. ZeroDivisionError, NullPointerException...",
            label_visibility="collapsed",
            key=f"ac_err_widget_{st.session_state['ac_code_key']}",
        )
        st.session_state["ac_err_msg"] = new_err

        new_st = st.text_area(
            "Stack Trace",
            value=st.session_state["ac_stack_tr"],
            height=80,
            placeholder="Paste stack trace here...",
            label_visibility="collapsed",
            key=f"ac_st_widget_{st.session_state['ac_code_key']}",
        )
        st.session_state["ac_stack_tr"] = new_st

        new_logs = st.text_area(
            "Application Logs",
            value=st.session_state["ac_app_logs"],
            height=80,
            placeholder="Paste application log output...",
            label_visibility="collapsed",
            key=f"ac_logs_widget_{st.session_state['ac_code_key']}",
        )
        st.session_state["ac_app_logs"] = new_logs

    # ── Test Coverage tab ──────────────────────────────────────────────────────
    with cov_tab:
        st.markdown("""
        <div style="background:rgba(0,217,255,0.06);border:1px solid rgba(0,217,255,0.2);
                    border-radius:8px;padding:12px;margin-bottom:10px;
                    font-size:0.82rem;color:#AAB4D0;">
          <strong style="color:#00D9FF;">Coverage JSON format:</strong>
          Provide <code>total_failing</code>, <code>total_passing</code>, and a
          <code>statements</code> array with each statement's <code>line</code>,
          <code>statement</code>, <code>ef</code> (failing tests executing it),
          and <code>ep</code> (passing tests executing it).
        </div>
        """, unsafe_allow_html=True)

        new_cov = st.text_area(
            "Coverage JSON",
            value=st.session_state["ac_coverage"],
            height=200,
            placeholder=COVERAGE_EXAMPLE,
            label_visibility="collapsed",
            key=f"ac_cov_widget_{st.session_state['ac_code_key']}",
        )
        st.session_state["ac_coverage"] = new_cov
        if new_cov.strip():
            cov_ok, cov_err = validate_coverage_input(new_cov)
            if not cov_ok:
                st.warning(f"Coverage data cannot be used: {cov_err}")

    # ── Action buttons: Run Analysis  |  Clear Code ────────────────────────────
    st.markdown("<div style='margin-top:16px;'></div>", unsafe_allow_html=True)
    btn_run, btn_clear = st.columns([2, 1])

    with btn_run:
        run_clicked = st.button(
            "▶  Run Analysis",
            key="ac_run",
            width="stretch",
            type="primary",
        )
    with btn_clear:
        if st.button("↺  Clear Code", key="ac_clear", width="stretch"):
            _clear_state()
            st.rerun()

    # ── Auto-run: consume the flag set by the upload block ─────────────────
    if st.session_state.pop("ac_trigger_auto_run", False):
        run_clicked = True

    # ── Run logic (must stay inside left_col so final_code is in scope) ────────
    if run_clicked:
        # Determine which code and filename to use
        if st.session_state["ac_using_upload"] and st.session_state["ac_upload_code"]:
            final_code = st.session_state["ac_upload_code"]
            final_name = st.session_state["ac_filename"] or st.session_state["ac_upload_filename"]
        else:
            final_code = st.session_state["ac_code"]
            final_name = st.session_state["ac_filename"] or LANG_DEFAULTS.get(
                st.session_state["ac_language"], "program.txt"
            )

        # ── Strip leading line-number prefixes (copy-paste artefacts) ─────────
        # Must happen before validation so the compiler receives clean code.
        from utils.validators import strip_line_number_prefix
        final_code, was_stripped = strip_line_number_prefix(final_code)
        if was_stripped:
            st.info(
                "ℹ️ **Line-number prefixes detected and removed** — "
                "the leading numbers (e.g. `1.`, `2.`) were stripped before analysis "
                "so the compiler receives clean source code. "
                "Line numbers in findings refer to the original code content.",
                icon=None,
            )

        ok, err = validate_code_input(final_code)
        if not ok:
            st.error(f"Input error: {err}")
        else:
            with st.spinner("Running analysis pipeline…"):
                payload = {
                    "code":          final_code,
                    "filename":      final_name,
                    "language":      st.session_state["ac_language"],
                    "error_logs":    st.session_state["ac_err_msg"],
                    "stack_trace":   st.session_state["ac_stack_tr"],
                    "app_logs":      st.session_state["ac_app_logs"],
                    "coverage_data": st.session_state["ac_coverage"],
                    "options": {
                        "detect_bugs":        True,
                        "root_cause":         True,
                        "fault_localization": bool(st.session_state["ac_coverage"].strip()),
                        "explainable_ai":     True,
                        "suggest_fixes":      True,
                    },
                }
                result = run_analysis(payload)
                st.session_state["ac_analysis_result"] = result

                # Write to cross-page session state so Reports can find this
                # result even before the DB commit completes.
                # Only overwrite when analysis actually produced output
                # (i.e. not blocked by validation).
                blocked = result.get("status") == "Validation Failed"
                if not blocked:
                    st.session_state["latest_analysis"] = result

                # A blocked run has no analysis to store.
                saved = False if blocked else insert_analysis(result)
                st.session_state["ac_last_saved_id"] = None
                if blocked:
                    st.error("Analysis could not run. See the details on the right.")
                elif saved:
                    st.session_state["ac_last_saved_id"] = result["id"]
                    # Pre-select this record on the Reports page
                    st.session_state["view_report_id"]  = result["id"]
                    st.success(
                        f"Analysis complete — saved to History as "
                        f"**{result.get('filename', final_name)}**"
                    )
                else:
                    # DB save failed but analysis completed — still expose
                    # the result to Reports via session state.
                    st.session_state["view_report_id"] = result.get("id", "")
                    st.warning(
                        "Analysis complete but could not be saved to History. "
                        "The report is available for this session only."
                    )


def _fix_card(fx: dict, confirm: bool = True, show_diff: bool = True):
    original = (fx.get("original_code") or "").strip("\n")
    fixed    = (fx.get("fixed_code") or "").strip("\n")

    # ── Diff / no-diff rendering ──────────────────────────────────────────
    if show_diff and fixed:
        blocks = (
            '<div class="fix-grid">'
            '<div><div style="color:#AAB4D0;font-size:0.78rem;margin-bottom:4px;">Original</div>'
            f'<div class="fix-code" style="color:#FF8080;">{code_html(original)}</div></div>'
            '<div><div style="color:#AAB4D0;font-size:0.78rem;margin-bottom:4px;">Suggested</div>'
            f'<div class="fix-code" style="color:#00E5A0;">{code_html(fixed)}</div></div></div>')
    elif show_diff and original:
        blocks = f'<div class="fix-code" style="color:#FF8080;">{code_html(original)}</div>'
    else:
        # show_diff is OFF: show only the suggested fix without the comparison
        blocks = ""
        if fixed:
            blocks = (
                '<div><div style="color:#AAB4D0;font-size:0.78rem;margin-bottom:4px;">'
                'Suggested Fix</div>'
                f'<div class="fix-code" style="color:#00E5A0;">{code_html(fixed)}</div></div>')

    card_key = f"fix_card_{fx.get('line_number','')}"
    st.markdown(
        '<div style="background:rgba(255,176,0,0.06);border:1px solid rgba(255,176,0,0.3);'
        'border-radius:10px;padding:14px 18px;margin-bottom:10px;">'
        f'<div style="color:#FFB000;font-weight:700;margin-bottom:8px;">💡 Line '
        f'{fx.get("line_number") or "?"} · {esc(fx.get("fix_type", ""))}</div>{blocks}'
        f'<div style="color:#AAB4D0;font-size:0.84rem;margin-top:8px;">'
        f'{esc(fx.get("explanation", ""))}</div>'
        '</div>', unsafe_allow_html=True)

    # ── Confirmation gate before applying ────────────────────────────────
    if fixed:
        apply_key = f"apply_fix_{fx.get('line_number','')}_{hash(fixed) & 0xFFFF}"
        confirm_key = f"confirm_fix_{apply_key}"
        if confirm:
            if st.button(f"Apply fix at line {fx.get('line_number','?')}",
                         key=apply_key):
                st.session_state[confirm_key] = True
            if st.session_state.get(confirm_key):
                st.warning(
                    "⚠️ This will update the code in the editor. "
                    "Review the change before confirming."
                )
                col_yes, col_no = st.columns([1, 1])
                with col_yes:
                    if st.button("✅ Confirm", key=f"yes_{apply_key}"):
                        # Apply: replace editor content with the suggested fix
                        cur = st.session_state.get("ac_code", "")
                        if original and original in cur:
                            st.session_state["ac_code"] = cur.replace(original, fixed, 1)
                        else:
                            st.session_state["ac_code"] = fixed
                        st.session_state[confirm_key] = False
                        st.session_state["ac_code_key"] = \
                            st.session_state.get("ac_code_key", 0) + 1
                        st.success("Fix applied. Click Run Analysis to re-analyse.")
                        st.rerun()
                with col_no:
                    if st.button("❌ Cancel", key=f"no_{apply_key}"):
                        st.session_state[confirm_key] = False
                        st.rerun()
        else:
            # No confirmation required — apply immediately on click
            if st.button(f"Apply fix at line {fx.get('line_number','?')} (no confirm)",
                         key=apply_key):
                cur = st.session_state.get("ac_code", "")
                if original and original in cur:
                    st.session_state["ac_code"] = cur.replace(original, fixed, 1)
                else:
                    st.session_state["ac_code"] = fixed
                st.session_state["ac_code_key"] = \
                    st.session_state.get("ac_code_key", 0) + 1
                st.success("Fix applied. Click Run Analysis to re-analyse.")
                st.rerun()


# ── Results panel ─────────────────────────────────────────────────────────────

def _render_results_panel():
    """Right panel: analysis results, tabs, action buttons."""
    result = st.session_state.get("ac_analysis_result")

    if not result:
        st.markdown("""
        <div style="background:#111A39;border:1px dashed rgba(139,92,246,0.4);
                    border-radius:12px;padding:50px 30px;text-align:center;margin-top:34px;">
          <div style="font-size:3rem;margin-bottom:12px;">🔍</div>
          <div style="color:#AAB4D0;font-size:0.95rem;">
            Enter your program and click
            <strong style="color:#8B2CFF;">Run Analysis</strong>
            to see results here.
          </div>
        </div>
        """, unsafe_allow_html=True)
        return

    status = result.get("status", "Unknown")

    # ── Validation errors — always shown first, before any analysis output ────
    val_errors   = result.get("validation_errors", [])
    val_warnings = result.get("validation_warnings", [])

    if val_errors:
        st.markdown("""
        <div style="background:rgba(255,68,68,0.08);border:1px solid rgba(255,68,68,0.4);
                    border-radius:10px;padding:14px 18px;margin-bottom:14px;">
          <div style="color:#FF4444;font-weight:700;margin-bottom:8px;">
            🚫 Validation Errors — Analysis Blocked
          </div>
          <div style="color:#AAB4D0;font-size:0.82rem;margin-bottom:6px;">
            The following problems prevented analysis. These are <em>not</em>
            defects in your program — they must be resolved before analysis can run.
          </div>
        """, unsafe_allow_html=True)
        for err in val_errors:
            st.markdown(
                f'<div style="margin-bottom:6px;padding:8px 12px;background:rgba(255,68,68,0.06);'
                f'border-left:3px solid #FF4444;border-radius:4px;">'
                f'<span style="color:#FF8080;font-weight:600;font-size:0.85rem;">'
                f'[{esc(err["code"])}]</span> '
                f'<span style="color:#F5F7FF;font-size:0.85rem;">{esc(err["message"])}</span>'
                f'{"<br><span style=\'color:#AAB4D0;font-size:0.78rem;\'>" + esc(err["detail"]) + "</span>" if err.get("detail") else ""}'
                f'</div>',
                unsafe_allow_html=True,
            )
        st.markdown("</div>", unsafe_allow_html=True)
        return   # Don't render analysis sections when validation blocked

    if val_warnings:
        # Separate the language/extension mismatch warning for prominent display
        mismatch_warns = [w for w in val_warnings if w["code"] in
                          ("LANGUAGE_EXT_MISMATCH", "EXPECTED_EXTENSION")]
        other_warns    = [w for w in val_warnings if w["code"] not in
                          ("LANGUAGE_EXT_MISMATCH", "EXPECTED_EXTENSION")]

        if mismatch_warns:
            st.markdown("""
            <div style="background:rgba(255,140,0,0.08);border:1px solid rgba(255,140,0,0.5);
                        border-radius:10px;padding:14px 18px;margin-bottom:10px;">
              <div style="color:#FF8C00;font-weight:700;margin-bottom:8px;font-size:0.95rem;">
                ⚠️ Language / File-Extension Mismatch
              </div>
              <div style="color:#AAB4D0;font-size:0.8rem;margin-bottom:8px;">
                These warnings are <strong>not defects in your source code</strong>.
                The correct analyzer has been selected automatically.
              </div>
            """, unsafe_allow_html=True)
            for w in mismatch_warns:
                st.markdown(
                    f'<div style="margin-bottom:6px;padding:8px 12px;'
                    f'background:rgba(255,140,0,0.06);border-left:3px solid #FF8C00;'
                    f'border-radius:4px;">'
                    f'<span style="color:#FFAA40;font-weight:600;font-size:0.82rem;">'
                    f'[{w["code"]}]</span> '
                    f'<span style="color:#F5F7FF;font-size:0.82rem;">{esc(w["message"])}</span>'
                    + (f'<br><span style="color:#AAB4D0;font-size:0.76rem;">{esc(w["detail"])}</span>'
                       if w.get("detail") else "")
                    + '</div>',
                    unsafe_allow_html=True,
                )
            st.markdown("</div>", unsafe_allow_html=True)

        if other_warns:
            st.markdown("""
            <div style="background:rgba(255,176,0,0.06);border:1px solid rgba(255,176,0,0.3);
                        border-radius:10px;padding:12px 16px;margin-bottom:14px;">
              <div style="color:#FFB000;font-weight:700;margin-bottom:6px;">
                ⚠️ Validation Warnings
              </div>
              <div style="color:#AAB4D0;font-size:0.8rem;margin-bottom:4px;">
                These do not block analysis and are not defects in your program.
              </div>
            """, unsafe_allow_html=True)
            for w in other_warns:
                st.markdown(
                    f'<div style="margin-bottom:4px;padding:6px 10px;'
                    f'border-left:2px solid #FFB000;border-radius:3px;">'
                    f'<span style="color:#FFD080;font-weight:600;font-size:0.82rem;">'
                    f'[{w["code"]}]</span> '
                    f'<span style="color:#E8EAF6;font-size:0.82rem;">{esc(w["message"])}</span>'
                    + (f'<br><span style="color:#AAB4D0;font-size:0.76rem;">{esc(w["detail"])}</span>'
                       if w.get("detail") else "")
                    + '</div>',
                    unsafe_allow_html=True,
                )
            st.markdown("</div>", unsafe_allow_html=True)
    n_bugs   = result.get("bugs_detected", 0)
    findings = result.get("findings", [])
    dp       = result.get("defect_prediction", {})
    rca      = result.get("root_cause", {})
    xai      = result.get("explainability", {})
    fixes    = result.get("fixes", [])
    metrics  = result.get("metrics", {})
    fl       = result.get("fault_localization", {})
    ef       = result.get("evidence_fusion", {})

    uncertain    = status not in ("Bug Found", "No Bugs")
    status_color = "#FF4444" if n_bugs > 0 else "#FFB000" if uncertain else "#00E5A0"
    status_icon  = "🔴" if n_bugs > 0 else "⚠️" if uncertain else "✅"
    risk_text    = f"{dp.get('defect_probability', 0)*100:.0f}%" if dp.get("available") else "N/A"
    severities   = [f.get("severity", "Info") for f in findings]
    sev_rank     = {"Critical": 5, "High": 4, "Medium": 3, "Low": 2, "Info": 1}
    top_sev      = max(severities, key=lambda s: sev_rank.get(s, 0)) if severities else "None"
    primary_type = esc(findings[0].get("bug_type", "N/A")) if findings else "None"

    # ── Status header ──────────────────────────────────────────────────────────
    st.markdown(f"""
    <div style="background:#111A39;border:1px solid rgba(139,92,246,0.4);
                border-radius:12px;padding:16px 20px;margin-bottom:12px;">
      <div style="display:flex;justify-content:space-between;align-items:center;
                  margin-bottom:14px;">
        <div style="font-weight:700;font-size:1rem;color:#F5F7FF;">📊 Analysis Result</div>
        <div style="background:rgba(255,255,255,0.05);
                    color:{status_color};border:1px solid {status_color};
                    border-radius:20px;padding:3px 12px;font-size:0.8rem;font-weight:600;">
          {status_icon} {status}
        </div>
      </div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(84px,1fr));gap:10px;">
        <div style="background:#0D1330;border-radius:10px;padding:12px;text-align:center;
                    border:1px solid rgba(255,68,68,0.3);">
          <div style="color:#FF4444;font-size:0.7rem;text-transform:uppercase;">Bugs</div>
          <div style="font-size:1.8rem;font-weight:800;color:#FF4444;">{n_bugs}</div>
        </div>
        <div style="background:#0D1330;border-radius:10px;padding:12px;text-align:center;
                    border:1px solid rgba(255,176,0,0.3);">
          <div style="color:#FFB000;font-size:0.7rem;text-transform:uppercase;">Severity</div>
          <div style="font-size:1rem;font-weight:700;color:#FFB000;">{top_sev}</div>
        </div>
        <div style="background:#0D1330;border-radius:10px;padding:12px;text-align:center;
                    border:1px solid rgba(139,92,246,0.3);">
          <div style="color:#8B2CFF;font-size:0.7rem;text-transform:uppercase;">Type</div>
          <div style="font-size:0.85rem;font-weight:700;color:#C13BFF;">{primary_type}</div>
        </div>
        <div style="background:#0D1330;border-radius:10px;padding:12px;text-align:center;
                    border:1px solid rgba(0,217,255,0.3);">
          <div style="color:#00D9FF;font-size:0.7rem;text-transform:uppercase;" title="Random Forest estimate from code metrics; independent of the findings">ML Risk</div>
          <div style="font-size:1rem;font-weight:700;color:#00D9FF;">{risk_text}</div>
        </div>
      </div>
    </div>
    """, unsafe_allow_html=True)

    # ── Result tabs ────────────────────────────────────────────────────────────
    tab_details, tab_fix, tab_xai, tab_metrics, tab_model = st.tabs([
        "📋 Details", f"💡 Fixes ({len(fixes)})", "🧠 Explanation", "📐 Metrics", "🤖 Model Output"
    ])

    with tab_details:
        if not findings:
            st.markdown(
                '<div class="banner-success">'
                '✅ No bugs detected. The code passed all configured checks.'
                '</div>', unsafe_allow_html=True,
            )
        else:
            # ── Apply max_issues setting ──────────────────────────────────
            try:
                from database.settings_repository import get_setting as _gs
                _raw = _gs("max_issues", "20")
                _max = int(_raw)          # 0 = Unlimited
            except Exception:
                _max = 20
            if _max == 0:
                # Unlimited — show all findings
                displayed    = findings
                hidden_count = 0
            else:
                _max         = max(1, min(1000, _max))
                displayed    = findings[:_max]
                hidden_count = len(findings) - len(displayed)
            for i, f in enumerate(displayed, 1):
                finding_card(f, i)
            if hidden_count > 0:
                st.markdown(
                    f'<div class="banner-info">'
                    f'ℹ️ {hidden_count} additional finding(s) not shown. '
                    f'Change <strong>Max Issues to Display</strong> in Settings to see them.'
                    f'</div>',
                    unsafe_allow_html=True,
                )

        if rca.get("available"):
            st.markdown(f"""
            <div style="background:rgba(0,229,160,0.06);border:1px solid rgba(0,229,160,0.3);
                        border-radius:10px;padding:14px 18px;margin-top:10px;">
              <div style="color:#00E5A0;font-weight:700;margin-bottom:6px;">🎯 Root Cause</div>
              <div style="color:#F5F7FF;font-size:0.95rem;">
                <strong>{esc(rca.get("top_category", ""))}</strong>
                — {esc(rca.get("explanation", ""))}
              </div>
              <div style="color:#C9D1E8;font-size:0.82rem;margin-top:6px;">{code_html(rca.get("evidence") or "")}</div>
              <div style="color:#AAB4D0;font-size:0.78rem;margin-top:6px;">
                Based on {esc(rca.get("basis", "log classifier"))}. {esc(rca.get("note", ""))}
              </div>
            </div>
            """, unsafe_allow_html=True)
        elif rca.get("reason"):
            st.markdown(
                f'<div class="banner-info" style="margin-top:10px;">ℹ️ {esc(rca["reason"])}</div>',
                unsafe_allow_html=True,
            )

    with tab_fix:
        # ── Read fix-related settings ─────────────────────────────────────
        try:
            from database.settings_repository import get_setting as _gs
            _enable_fixes  = _gs("enable_fixes",  "True").lower()  == "true"
            _confirm_fixes = _gs("confirm_fixes", "True").lower()  == "true"
            _show_diff     = _gs("show_diff",     "True").lower()  == "true"
        except Exception:
            _enable_fixes  = True
            _confirm_fixes = True
            _show_diff     = True

        if not _enable_fixes:
            st.markdown(
                '<div class="banner-info">'
                'ℹ️ Fix suggestions are currently disabled. '
                'Enable them in <strong>Settings → Fix Suggestions</strong>.'
                '</div>',
                unsafe_allow_html=True,
            )
        elif not fixes:
            st.info("No fixes are needed for this program." if not findings else
                    "No fix suggestion is available for these findings.")
        else:
            for fx in fixes:
                _fix_card(fx, confirm=_confirm_fixes, show_diff=_show_diff)
            st.caption(f"⚠️ {fixes[0].get('disclaimer', '')}")

    with tab_xai:
        if xai.get("available"):
            for ev in xai.get("evidence", []):
                st.markdown(
                    f'<div class="banner-warning">⚠️ {esc(ev)}</div>',
                    unsafe_allow_html=True,
                )
            for cv in xai.get("caveats", []):
                st.markdown(
                    f'<div class="banner-info">ℹ️ {cv}</div>',
                    unsafe_allow_html=True,
                )
            fi = xai.get("top_features", [])
            if fi:
                st.plotly_chart(
                    feature_importance_bar(fi),
                    width="stretch", key="fi_chart",
                )
            st.markdown(
                f'<div style="color:#AAB4D0;font-size:0.8rem;font-style:italic;'
                f'margin-top:8px;">{xai.get("disclaimer","")}</div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                f'<div class="banner-info">ℹ️ {xai.get("reason","XAI not available.")}</div>',
                unsafe_allow_html=True,
            )
        if rca.get("available") and rca.get("top3"):
            st.plotly_chart(
                rca_probability_bar(rca["top3"]),
                width="stretch", key="rca_chart",
            )

    with tab_metrics:
        if not metrics:
            st.info("No metrics extracted.")
        else:
            metric_labels = {
                "loc":             "📏 Lines of Code",
                "cyclomatic":      "🌀 Cyclomatic Complexity",
                "avg_cyclomatic":  "⌀ Avg Cyclomatic",
                "halstead_volume": "🔢 Halstead Volume",
                "nesting_depth":   "📐 Nesting Depth",
                "fan_out":         "🔗 Fan-Out",
                "code_churn":      "🔄 Code Churn",
                "num_authors":     "👥 Authors",
                "past_defects":    "🐞 Past Defects",
                "test_coverage":   "🧪 Test Coverage",
            }
            for key, label in metric_labels.items():
                val = metrics.get(key)
                if val is None:
                    continue
                disp = (
                    f"{val*100:.1f}%"
                    if key == "test_coverage" and isinstance(val, float)
                    else str(val)
                )
                color = "#AAB4D0" if str(val) in ("N/A", "") else "#F5F7FF"
                st.markdown(f"""
                <div class="metric-row">
                  <span class="metric-label">{label}</span>
                  <span style="color:{color};font-weight:600;">{disp}</span>
                </div>
                """, unsafe_allow_html=True)

    with tab_model:
        rows = []
        if dp.get("available"):
            rows += [
                ("Defect Probability (RF)", f"{dp['defect_probability']*100:.1f}%", "ml"),
                ("RF Prediction",            dp.get("label","N/A"), "ml"),
                ("Decision Threshold",        str(dp.get("threshold",0.5)), "ml"),
            ]
        else:
            rows.append(("Defect Model", dp.get("reason","Unavailable"), "unavailable"))

        if rca.get("available"):
            rows += [
                ("Root Cause Category",   rca.get("top_category",""), "ml"),
                ("Root Cause Basis",      rca.get("basis", "log classifier"), "ml"),
            ]
        else:
            rows.append(("Root Cause Model", rca.get("reason","Not run"), "unavailable"))

        if fl.get("available"):
            top_s = fl.get("top_suspicious", {})
            rows += [
                ("Top Ochiai Score",    str(top_s.get("ochiai_score","N/A")), "coverage"),
                ("Top Suspicious Line", str(top_s.get("line_number","N/A")), "coverage"),
            ]
        else:
            rows.append(("Fault Localisation", fl.get("reason","No coverage data"), "unavailable"))

        if ef.get("available"):
            top_p = ef.get("top_priority", {})
            rows += [
                ("Evidence Fusion Score", str(top_p.get("priority_score","N/A")), "fusion"),
                ("Top Priority Line",     str(top_p.get("line_number","N/A")), "fusion"),
            ]
        else:
            rows.append(("Evidence Fusion", ef.get("reason","Requires model + coverage"), "unavailable"))

        # Comparison models: shown beside the main result, never replacing it.
        for title, key in (("SVM", "svm_prediction"), ("Naive Bayes", "nb_prediction")):
            r = result.get(key) or {}
            if r.get("available"):
                rows.append((f"{title} (log category)", r.get("top_category", ""), "compare"))
        xgb = result.get("xgboost_prediction") or {}
        if xgb.get("available"):
            rows.append(("XGBoost Defect Probability",
                         f"{xgb['defect_probability'] * 100:.1f}% ({xgb['label']})", "compare"))
        km = result.get("kmeans_cluster") or {}
        if km.get("available") and km.get("current_cluster") is not None:
            rows.append(("K-Means Log Cluster",
                         f"#{km['current_cluster']} of {km['n_clusters']}", "compare"))

        src_colors = {
            "compare": "#FFB000", "ml": "#8B2CFF", "coverage": "#00D9FF",
            "fusion": "#00E5A0", "unavailable": "#AAB4D0",
        }
        for label, value, src in rows:
            color = src_colors.get(src, "#AAB4D0")
            st.markdown(f"""
            <div class="metric-row">
              <span class="metric-label">
                <span style="background:rgba(255,255,255,0.05);border-radius:4px;
                             padding:1px 6px;font-size:0.72rem;color:{color};
                             margin-right:6px;">{src}</span>
                {esc(label)}
              </span>
              <span style="color:#F5F7FF;font-weight:600;text-align:right;">{esc(value)}</span>
            </div>
            """, unsafe_allow_html=True)

        ranked = fl.get("ranked_statements") or []
        if ranked:
            st.markdown("**Suspicious statements (Ochiai)**")
            st.dataframe(
                [{"Rank": r["rank"], "Line": r["line_number"], "Statement": r["statement"],
                  "Score": r["ochiai_score"]} for r in ranked],
                hide_index=True, width="stretch")
        matches = (result.get("similarity_matches") or {}).get("matches") or []
        if matches:
            st.markdown("**Similar past errors**")
            st.dataframe(
                [{"File": m["filename"], "Similarity": m["similarity_pct"],
                  "Bug types": ", ".join(m["bug_categories"]), "Error": m["error_snippet"]}
                 for m in matches],
                hide_index=True, width="stretch")

        st.markdown(
            '<div style="color:#AAB4D0;font-size:0.78rem;font-style:italic;margin-top:12px;">'
            'Models trained on synthetic datasets. Outputs are decision-support only.'
            '</div>', unsafe_allow_html=True,
        )

    # ── Action buttons ─────────────────────────────────────────────────────────
    st.markdown("<div style='margin-top:16px;'></div>", unsafe_allow_html=True)
    a1, a2, a3 = st.columns(3)

    with a1:
        try:
            from reports.pdf_generator import generate_pdf
            pdf_bytes = generate_pdf(result)
            st.download_button(
                "📥 Download Report",
                data=pdf_bytes,
                file_name=f"BugDetector_Report_{result['id']}.pdf",
                mime="application/pdf",
                width="stretch",
                key="ac_dl_pdf",
            )
        except Exception as e:
            st.button(
                "📥 PDF unavailable", help=str(e),
                disabled=True,
                width="stretch",
                key="ac_dl_pdf_err",
            )

    with a2:
        if st.button("🕐 Save to History", width="stretch", key="ac_save_hist"):
            if st.session_state.get("ac_last_saved_id") == result["id"]:
                st.info("Already saved to History.")
            else:
                ok2 = insert_analysis(result)
                if ok2:
                    st.session_state["ac_last_saved_id"] = result["id"]
                st.success("Saved!" if ok2 else "Save failed.")

    with a3:
        if st.button("↗️ View Full Report", width="stretch", key="ac_view_full"):
            st.session_state["active_page"]    = "Reports"
            st.session_state["view_report_id"] = result["id"]
            st.rerun()
