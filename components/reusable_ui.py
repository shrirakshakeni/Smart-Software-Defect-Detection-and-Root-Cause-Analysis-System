# components/reusable_ui.py - Shared UI rendering helpers

import html
import os
import sys

import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from utils.helpers import language_icon


def esc(value) -> str:
    """Escape text for use inside HTML (user code and file names included)."""
    return html.escape(str(value if value is not None else "")).replace("$", "&#36;")


def code_html(text: str) -> str:
    """Escaped source text that keeps its line breaks and indentation in HTML."""
    out = []
    for line in str(text or "").split("\n"):
        body = line.lstrip(" ")
        out.append("&nbsp;" * (len(line) - len(body)) + esc(body))
    return "<br>".join(out)


def card(key: str, title: str = ""):
    """
    Bordered card that really contains Streamlit widgets. (A <div> opened in one
    st.markdown call is closed by the browser at once and cannot wrap widgets.)
    """
    box = st.container(border=True, key=f"card_{key}")
    if title:
        box.markdown(f'<div style="font-weight:700;color:#F5F7FF;">{title}</div>',
                     unsafe_allow_html=True)
    return box


_SPOTLIGHT_JS = """
<script>
(function() {
  if (window.__bdSpotlight) return;          // one listener for the whole session
  window.__bdSpotlight = true;
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  var last = null;
  document.addEventListener('mousemove', function(e) {
    var card = e.target.closest ? e.target.closest('.bd-spotlight-card') : null;
    if (last && last !== card) last.style.setProperty('--spotlight-opacity', '0');
    last = card;
    if (card) {
      var r = card.getBoundingClientRect();
      card.style.setProperty('--spotlight-x', (e.clientX - r.left) + 'px');
      card.style.setProperty('--spotlight-y', (e.clientY - r.top) + 'px');
      card.style.setProperty('--spotlight-opacity', '1');
    }
    var nav = e.target.closest ? e.target.closest('[data-testid="stSidebar"] button') : null;
    document.querySelectorAll('[data-testid="stSidebar"] button').forEach(function(b) {
      if (b !== nav) b.style.setProperty('--nav-spotlight-opacity', '0');
    });
    if (nav) {
      var n = nav.getBoundingClientRect();
      nav.style.setProperty('--nav-spotlight-x', (e.clientX - n.left) + 'px');
      nav.style.setProperty('--nav-spotlight-y', (e.clientY - n.top) + 'px');
      nav.style.setProperty('--nav-spotlight-opacity', '1');
    }
  }, { passive: true });
})();
</script>
"""


def inject_spotlight():
    """st.markdown never runs <script>, so use st.html, which can."""
    st.html(_SPOTLIGHT_JS, unsafe_allow_javascript=True)


def load_css():
    css_path = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                            "assets", "css", "style.css")
    if os.path.exists(css_path):
        with open(css_path, encoding="utf-8") as f:
            st.markdown(f"<style>{f.read()}</style>", unsafe_allow_html=True)

    # ── Apply saved theme and font-size from settings DB ──────────────────
    # Imported here (not at module top) to avoid circular imports and to
    # ensure tables exist before reading — settings_repository is lazy-init.
    try:
        from database.settings_repository import get_setting as _gs
        _theme     = _gs("theme",     "Dark")
        _font_size = _gs("font_size", "Medium")
    except Exception:
        _theme     = "Dark"
        _font_size = "Medium"

    # Font-size scale: Small = 13px base, Medium = 15px (default), Large = 17px
    _font_map = {"Small": "13px", "Medium": "15px", "Large": "17px"}
    _fsize = _font_map.get(_font_size, "15px")

    if _theme == "Light":
        st.markdown(f"""
        <style>
        /* ══════════════════════════════════════════════════════════════════════
           LIGHT THEME — comprehensive override layer
           • Every selector is scoped so it CANNOT match dark-theme renders.
           • The dark theme: none of this CSS is ever injected (see else branch).
           • Purple gradient accents are preserved throughout.
           ══════════════════════════════════════════════════════════════════════ */

        /* ── 1. Root page & main containers ── */
        html, body,
        [data-testid="stAppViewContainer"],
        [data-testid="stMain"],
        [data-testid="stMainBlockContainer"] {{
          background-color: #F5F7FC !important;
          color: #172033 !important;
          font-size: {_fsize} !important;
        }}

        /* ── 2. Sidebar shell ── */
        [data-testid="stSidebar"],
        [data-testid="stSidebar"] > div:first-child {{
          background-color: #FFFFFF !important;
          border-right: 1px solid #D9E0EF !important;
        }}

        /* ── 3. Sidebar INACTIVE nav buttons
                sidebar.py sets background:#111831 !important — we must
                use equally specific selectors to win. ── */
        [data-testid="stSidebar"] [data-testid="stBaseButton-secondary"] {{
          background: #F0F2FA !important;
          color: #172033 !important;
          border: 1px solid #D9E0EF !important;
          box-shadow: none !important;
        }}
        [data-testid="stSidebar"] [data-testid="stBaseButton-secondary"]:hover {{
          background: #E4E8F5 !important;
          color: #172033 !important;
          border-color: rgba(139,92,246,0.5) !important;
          box-shadow: 0 0 6px rgba(139,44,255,0.12) !important;
        }}

        /* ── 4. Sidebar ACTIVE nav button — keep purple gradient ── */
        [data-testid="stSidebar"] [data-testid="stBaseButton-primary"] {{
          background: linear-gradient(135deg,#8B2CFF,#C13BFF) !important;
          color: #FFFFFF !important;
          border: 1px solid rgba(193,59,255,0.6) !important;
          box-shadow: 0 0 10px rgba(139,44,255,0.4) !important;
        }}

        /* ── 5. Main-area buttons (all types) ── */
        [data-testid="stMain"] [data-testid="stButton"] > button,
        [data-testid="stMain"] [data-testid="stBaseButton-secondary"],
        [data-testid="stMain"] [data-testid="stBaseButton-primary"],
        [data-testid="stMain"] [data-testid="stDownloadButton"] > button {{
          background: #FFFFFF !important;
          color: #172033 !important;
          border: 1px solid #C8D0E8 !important;
          box-shadow: none !important;
        }}
        [data-testid="stMain"] [data-testid="stButton"] > button:hover,
        [data-testid="stMain"] [data-testid="stBaseButton-secondary"]:hover,
        [data-testid="stMain"] [data-testid="stDownloadButton"] > button:hover {{
          background: linear-gradient(135deg,#9229F5,#C13BFF) !important;
          color: #FFFFFF !important;
          border-color: #8B2CFF !important;
          box-shadow: 0 4px 14px rgba(139,44,255,0.28) !important;
        }}
        [data-testid="stMain"] [data-testid="stBaseButton-primary"]:hover {{
          background: linear-gradient(135deg,#9229F5,#C13BFF) !important;
          color: #FFFFFF !important;
          border-color: #C13BFF !important;
          box-shadow: 0 6px 20px rgba(139,44,255,0.35) !important;
        }}

        /* ── 6. Streamlit widget labels (selectbox, toggle, number_input…) ── */
        [data-testid="stWidgetLabel"] p,
        [data-testid="stWidgetLabel"] span,
        [data-testid="stWidgetLabel"] label,
        label, legend {{
          color: #172033 !important;
        }}

        /* ── 7. Text inputs, text areas, number inputs ── */
        [data-testid="stTextArea"] textarea,
        [data-testid="stTextInput"] input,
        [data-testid="stNumberInput"] input,
        [data-baseweb="textarea"],
        [data-baseweb="input"] > input {{
          background: #FFFFFF !important;
          color: #172033 !important;
          border: 1px solid #D9E0EF !important;
        }}

        /* ── 8. Selectbox ── */
        [data-testid="stSelectbox"] [data-baseweb="select"] > div:first-child,
        [data-testid="stSelectbox"] [data-baseweb="select"] {{
          background: #FFFFFF !important;
          color: #172033 !important;
          border-color: #D9E0EF !important;
        }}
        [data-testid="stSelectbox"] [data-baseweb="select"] span {{
          color: #172033 !important;
        }}
        /* Selectbox dropdown list */
        [data-baseweb="popover"] ul,
        [data-baseweb="menu"] {{
          background: #FFFFFF !important;
        }}
        [data-baseweb="popover"] li,
        [data-baseweb="option"] {{
          background: #FFFFFF !important;
          color: #172033 !important;
        }}
        [data-baseweb="option"]:hover,
        [data-baseweb="option"][aria-selected="true"] {{
          background: #EEF0FB !important;
          color: #172033 !important;
        }}

        /* ── 9. Toggle switches ── */
        [data-testid="stToggle"] span,
        [data-testid="stCheckbox"] span {{
          color: #172033 !important;
        }}

        /* ── 10. Tabs ── */
        [data-testid="stTabs"] [role="tab"] {{
          color: #526078 !important;
        }}
        [data-testid="stTabs"] [role="tab"][aria-selected="true"] {{
          color: #8B2CFF !important;
          border-bottom-color: #8B2CFF !important;
        }}
        [data-testid="stTabContent"] {{
          background: transparent !important;
        }}

        /* ── 11. Generic markdown text in main area ── */
        [data-testid="stMain"] [data-testid="stMarkdownContainer"] p,
        [data-testid="stMain"] [data-testid="stMarkdownContainer"] li,
        [data-testid="stMain"] [data-testid="stMarkdownContainer"] span,
        [data-testid="stMain"] [data-testid="stMarkdownContainer"] div {{
          color: #172033 !important;
        }}

        /* ── 12. Hardcoded #F5F7FF (white text) → dark text in main area ── */
        [data-testid="stMain"] [style*="color:#F5F7FF"],
        [data-testid="stMain"] [style*="color: #F5F7FF"] {{
          color: #172033 !important;
        }}
        /* Hardcoded #AAB4D0 (muted grey) → secondary text ── */
        [data-testid="stMain"] [style*="color:#AAB4D0"],
        [data-testid="stMain"] [style*="color: #AAB4D0"] {{
          color: #526078 !important;
        }}
        /* Hardcoded #C9D1E8 → readable dark ── */
        [data-testid="stMain"] [style*="color:#C9D1E8"],
        [data-testid="stMain"] [style*="color: #C9D1E8"] {{
          color: #344060 !important;
        }}
        /* Sidebar text nodes with hardcoded colours ── */
        [data-testid="stSidebar"] [style*="color:#F5F7FF"],
        [data-testid="stSidebar"] [style*="color: #F5F7FF"] {{
          color: #172033 !important;
        }}
        [data-testid="stSidebar"] [style*="color:#AAB4D0"],
        [data-testid="stSidebar"] [style*="color: #AAB4D0"] {{
          color: #526078 !important;
        }}

        /* ── 13. Inline-styled dark card backgrounds (#111A39, #0A1028, #0D1330) ──
                 These are written directly in home.py / account.py HTML strings.
                 Attribute-value substring selectors target them without touching
                 any dark-theme-only context. ── */
        [data-testid="stMain"] div[style*="background:#111A39"],
        [data-testid="stMain"] div[style*="background: #111A39"] {{
          background: #FFFFFF !important;
          border-color: #D9E0EF !important;
        }}
        [data-testid="stMain"] div[style*="background:#0A1028"],
        [data-testid="stMain"] div[style*="background: #0A1028"] {{
          background: #EEF0FB !important;
          border-color: #D9E0EF !important;
        }}
        [data-testid="stMain"] div[style*="background:#0D1330"],
        [data-testid="stMain"] div[style*="background: #0D1330"] {{
          background: #F0F2FA !important;
        }}

        /* ── 14. CSS class-based cards ── */
        .bd-spotlight-card,
        .bd-card,
        .kpi-card,
        [class*="st-key-card_"] {{
          background: #FFFFFF !important;
          border-color: #D9E0EF !important;
          color: #172033 !important;
        }}
        .kpi-value {{ color: #172033 !important; }}
        .kpi-label {{ color: #526078 !important; }}
        .metric-label {{ color: #526078 !important; }}
        .metric-value {{ color: #172033 !important; }}

        /* ── 15. Containers with Streamlit border ── */
        [data-testid="stVerticalBlockBorderWrapper"] > div {{
          background: #FFFFFF !important;
          border-color: #D9E0EF !important;
        }}

        /* ── 16. hr dividers ── */
        hr {{ border-color: #E3E8F2 !important; }}

        /* ── 17. Status / info banners ── */
        .banner-info    {{ background: rgba(139,92,246,0.07) !important; color: #172033 !important; }}
        .banner-warning {{ background: rgba(255,176,0,0.10) !important;  color: #172033 !important; }}
        .banner-success {{ background: rgba(0,229,160,0.10) !important;  color: #172033 !important; }}
        .banner-error   {{ background: rgba(255,68,68,0.08) !important;  color: #172033 !important; }}

        /* ── 18. Streamlit alert boxes (st.success, st.info, etc.) ── */
        [data-testid="stNotification"],
        [data-testid="stAlertContainer"],
        [data-testid="stAlert"] {{
          background: #FFFFFF !important;
          color: #172033 !important;
          border-color: #D9E0EF !important;
        }}
        [data-testid="stAlertContainer"] p,
        [data-testid="stNotification"] p {{
          color: #172033 !important;
        }}

        /* ── 19. Tables ── */
        .bd-table th {{
          background: rgba(139,92,246,0.10) !important;
          color: #526078 !important;
          border-bottom-color: #D9E0EF !important;
        }}
        .bd-table td {{
          color: #172033 !important;
          border-bottom-color: #E3E8F2 !important;
        }}
        .bd-table tr:hover td {{ background: rgba(139,92,246,0.05) !important; }}

        /* ── 20. Code blocks ── */
        .bd-code {{
          background: #EEF0FB !important;
          color: #172033 !important;
          border-color: #D9E0EF !important;
        }}
        .fix-code {{ background: #EEF0FB !important; color: #172033 !important; }}

        /* ── 21. Scrollbar ── */
        ::-webkit-scrollbar-track {{ background: #F5F7FC !important; }}
        ::-webkit-scrollbar-thumb {{ background: #C0C8E0 !important; }}

        /* ── 22. Caption / helper text ── */
        [data-testid="stCaptionContainer"] p {{ color: #526078 !important; }}

        /* ── 23. Spinner ── */
        [data-testid="stSpinner"] p {{ color: #172033 !important; }}
        </style>
        """, unsafe_allow_html=True)
    else:
        # Dark theme — just apply the font size override; existing style.css
        # already provides all dark-theme colours.
        st.markdown(f"""
        <style>
        html, body, [data-testid="stAppViewContainer"] {{
          font-size: {_fsize} !important;
        }}
        </style>
        """, unsafe_allow_html=True)

    # Hide Streamlit's auto-generated multi-page navigation.
    # This targets every known selector across Streamlit 1.28–1.40+.
    st.markdown("""
    <style>
    /* Streamlit auto-nav sidebar block (MPA nav container) */
    [data-testid="stSidebarNav"],
    [data-testid="stSidebarNavItems"],
    [data-testid="stSidebarNavSeparator"],
    section[data-testid="stSidebar"] nav,
    section[data-testid="stSidebar"] ul[data-testid="stSidebarNavItems"] { display: none !important; }
    </style>
    """, unsafe_allow_html=True)
    inject_spotlight()


def page_header(icon: str, title: str, subtitle: str = ""):
    st.markdown(f"""
    <div style="display:flex;align-items:center;gap:14px;margin-bottom:6px;">
      <div style="background:linear-gradient(135deg,#8B2CFF,#C13BFF);
                  border-radius:10px;padding:10px 14px;font-size:1.5rem;">
        {icon}
      </div>
      <div>
        <h1 style="margin:0;font-size:1.9rem;font-weight:800;
                   background:linear-gradient(135deg,#F5F7FF,#C13BFF);
                   -webkit-background-clip:text;-webkit-text-fill-color:transparent;">
          {title}
        </h1>
        <p style="margin:2px 0 0 0;color:#AAB4D0;font-size:0.9rem;">{subtitle}</p>
      </div>
    </div>
    <hr style="border-color:rgba(139,92,246,0.3);margin:10px 0 20px 0;">
    """, unsafe_allow_html=True)


def kpi_card(value, label: str, icon: str, color: str = "#8B2CFF", delta: str = ""):
    delta_html = f'<div style="font-size:0.78rem;color:#00E5A0;margin-top:4px;">{delta}</div>' if delta else ""
    st.markdown(f"""
    <div class="kpi-card" style="border-top:3px solid {color};">
      <div style="font-size:1.6rem;margin-bottom:4px;">{icon}</div>
      <div class="kpi-value">{value}</div>
      <div class="kpi-label">{label}</div>
      {delta_html}
    </div>
    """, unsafe_allow_html=True)


def severity_badge(severity: str) -> str:
    cls = {
        "Critical": "badge-critical",
        "High":     "badge-high",
        "Medium":   "badge-medium",
        "Low":      "badge-low",
        "Info":     "badge-info",
    }.get(severity, "badge-info")
    return f'<span class="badge {cls}">{severity}</span>'


def status_badge(status: str) -> str:
    colors = {
        "Completed": "#00E5A0",
        "Bug Found":  "#FF4444",
        "No Bugs":    "#00E5A0",
        "Failed":     "#FFB000",
    }
    color = colors.get(status, "#AAB4D0")
    return (f'<span style="background:rgba({_hex_to_rgb(color)},0.15);color:{color};'
            f'border:1px solid {color};border-radius:20px;padding:2px 10px;'
            f'font-size:0.75rem;font-weight:600;">{esc(status)}</span>')


def language_badge(lang: str) -> str:
    colors = {
        "Python":     "#00D9FF",
        "Java":       "#FF8C00",
        "JavaScript": "#FFB000",
        "C":          "#8B2CFF",
    }
    icon = language_icon(lang)
    color = colors.get(lang, "#AAB4D0")
    return (f'<span style="color:{color};font-weight:600;">'
            f'{icon} {lang}</span>')


def finding_card(finding: dict, idx: int):
    sev   = finding.get("severity", "Info")
    btype = esc(finding.get("bug_type", "Unknown"))
    line  = finding.get("line_number") or "?"
    msg   = esc(finding.get("message", ""))
    desc  = esc(finding.get("description", "")).replace("\n", "<br>")
    src   = esc(finding.get("source", "static"))

    colors = {
        "Critical": ("#FF4444", "rgba(255,68,68,0.08)"),
        "High":     ("#FF8C00", "rgba(255,140,0,0.08)"),
        "Medium":   ("#FFB000", "rgba(255,176,0,0.08)"),
        "Low":      ("#00E5A0", "rgba(0,229,160,0.06)"),
        "Info":     ("#00D9FF", "rgba(0,217,255,0.06)"),
    }
    border_col, bg_col = colors.get(sev, ("#AAB4D0", "rgba(255,255,255,0.03)"))

    src_badge = f'<span style="font-size:0.7rem;color:#AAB4D0;background:rgba(255,255,255,0.06);padding:1px 7px;border-radius:4px;">{src}</span>'

    st.markdown(f"""
    <div style="background:{bg_col};border:1px solid {border_col};
                border-radius:10px;padding:14px 18px;margin-bottom:10px;">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
        <div>
          <span style="font-weight:700;color:#F5F7FF;">[{idx}] {btype}</span>
          &nbsp;&nbsp;
          {severity_badge(sev)}
          &nbsp;
          {src_badge}
        </div>
        <div style="color:#AAB4D0;font-size:0.85rem;">Line {line}</div>
      </div>
      <div style="color:#F5F7FF;font-size:0.9rem;margin-bottom:4px;">
        <code style="background:rgba(255,255,255,0.06);padding:1px 6px;border-radius:4px;">{msg}</code>
      </div>
      <div style="color:#AAB4D0;font-size:0.85rem;">{desc}</div>
    </div>
    """, unsafe_allow_html=True)


def code_display(code: str, highlight_lines: list[int] = None, max_lines: int = 100):
    """Render code with line numbers and optional line highlighting."""
    highlight_lines = set(highlight_lines or [])
    lines           = code.splitlines()[:max_lines]
    rows            = []
    for i, line in enumerate(lines, 1):
        escaped = code_html(line) or "&nbsp;"
        if i in highlight_lines:
            row = (f'<div style="background:rgba(255,68,68,0.15);'
                   f'border-left:3px solid #FF4444;padding:1px 8px;">'
                   f'<span style="color:#3A4060;user-select:none;'
                   f'margin-right:14px;font-size:0.8rem;">{i:3d}</span>'
                   f'<span style="color:#FF8080;">{escaped}</span></div>')
        else:
            row = (f'<div style="padding:1px 8px;">'
                   f'<span style="color:#3A4060;user-select:none;'
                   f'margin-right:14px;font-size:0.8rem;">{i:3d}</span>'
                   f'<span>{escaped}</span></div>')
        rows.append(row)

    if len(code.splitlines()) > max_lines:
        rows.append(f'<div style="color:#AAB4D0;padding:4px 8px;font-style:italic;">'
                    f'... ({len(code.splitlines()) - max_lines} more lines)</div>')

    inner = "".join(rows)
    st.markdown(f"""
    <div style="background:#0A0E24;border:1px solid rgba(139,92,246,0.4);
                border-radius:10px;padding:12px;overflow-x:auto;white-space:nowrap;
                font-family:'JetBrains Mono','Fira Code',monospace;
                font-size:0.84rem;color:#C9D1E8;line-height:1.6;">
      {inner}
    </div>
    """, unsafe_allow_html=True)


def empty_state(icon: str, title: str, description: str = ""):
    st.markdown(f"""
    <div style="text-align:center;padding:60px 20px;">
      <div style="font-size:3.5rem;margin-bottom:14px;">{icon}</div>
      <h3 style="color:#F5F7FF;margin-bottom:8px;">{title}</h3>
      <p style="color:#AAB4D0;font-size:0.9rem;max-width:400px;margin:0 auto;">{description}</p>
    </div>
    """, unsafe_allow_html=True)


def _hex_to_rgb(hex_color: str) -> str:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"{r},{g},{b}"
