# components/sidebar.py - Persistent sidebar navigation with single collapse toggle

import streamlit as st
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from config import APP_NAME, APP_TAGLINE


PAGES = [
    ("🏠",   "Home"),
    ("</> ", "Analyze Code"),
    ("📊",   "Dashboard"),
    ("🕐",   "History"),
    ("📄",   "Reports"),
    ("ℹ️",   "About Project"),
    ("⚙️",   "Settings"),
    ("👤",   "Account"),
]

# Sidebar widths — only the sidebar itself is sized here.
# Streamlit's layout engine adjusts the main content area automatically
# once it sees the sidebar width change; we must NOT also set margin-left
# or width on stMain or the two values stack and create a blank gap.
SIDEBAR_EXPANDED_W  = "244px"
SIDEBAR_COLLAPSED_W = "80px"


def render_sidebar() -> str:
    """Render the sidebar with a single << / >> toggle. Returns active page."""

    # ── Session state ──────────────────────────────────────────────────────
    if "active_page" not in st.session_state:
        st.session_state.active_page = "Home"
    if "sidebar_collapsed" not in st.session_state:
        st.session_state.sidebar_collapsed = False

    collapsed = st.session_state.sidebar_collapsed

    # ── Hide Streamlit's native collapse button and auto-nav ──────────────
    st.markdown("""
    <style>
    [data-testid="stSidebarNav"],
    [data-testid="stSidebarNavItems"],
    [data-testid="stSidebarNavSeparator"],
    section[data-testid="stSidebar"] > div:first-child > div > ul,
    section[data-testid="stSidebar"] nav,
    [data-testid="stSidebarCollapseButton"],
    [data-testid="collapsedControl"] { display: none !important; }
    </style>
    """, unsafe_allow_html=True)

    # ── Base sidebar CSS — always injected ────────────────────────────────
    st.markdown("""
    <style>
    /* Smooth sidebar resize */
    section[data-testid="stSidebar"],
    section[data-testid="stSidebar"] > div:first-child {
      transition: width 0.28s cubic-bezier(0.4,0,0.2,1),
                  min-width 0.28s cubic-bezier(0.4,0,0.2,1) !important;
      overflow: hidden !important;
    }

    /* ── Inactive nav buttons ── */
    [data-testid="stSidebar"] [data-testid="stBaseButton-secondary"] {
      position: relative !important;
      overflow: hidden !important;
      background: #111831 !important;
      color: #AAB4D0 !important;
      border: 1px solid #252D4B !important;
      border-radius: 8px !important;
      font-weight: 500 !important;
      font-size: 0.9rem !important;
      text-align: left !important;
      box-shadow: none !important;
      width: 100% !important;
      --nav-spotlight-x: -300px;
      --nav-spotlight-y: -300px;
      --nav-spotlight-opacity: 0;
      transition: border-color 0.18s, color 0.18s, box-shadow 0.18s !important;
    }
    [data-testid="stSidebar"] [data-testid="stBaseButton-secondary"]::before {
      content: "";
      position: absolute;
      inset: 0;
      border-radius: inherit;
      background: radial-gradient(
        160px circle at var(--nav-spotlight-x) var(--nav-spotlight-y),
        rgba(139,44,255,0.18) 0%,
        rgba(193,59,255,0.08) 40%,
        transparent 70%
      );
      opacity: var(--nav-spotlight-opacity);
      transition: opacity 0.3s ease;
      pointer-events: none;
      z-index: 0;
    }
    [data-testid="stSidebar"] [data-testid="stBaseButton-secondary"] > * {
      position: relative; z-index: 1;
    }
    [data-testid="stSidebar"] [data-testid="stBaseButton-secondary"]:hover {
      border-color: rgba(139,92,246,0.6) !important;
      color: #F5F7FF !important;
      box-shadow: 0 0 8px rgba(139,44,255,0.15) !important;
    }

    /* ── Active nav button ── */
    [data-testid="stSidebar"] [data-testid="stBaseButton-primary"] {
      position: relative !important;
      overflow: hidden !important;
      background: linear-gradient(135deg, #8B2CFF, #C13BFF) !important;
      color: #FFFFFF !important;
      border: 1px solid rgba(193,59,255,0.6) !important;
      border-radius: 8px !important;
      font-weight: 700 !important;
      font-size: 0.9rem !important;
      text-align: left !important;
      box-shadow: 0 0 10px rgba(139,44,255,0.5) !important;
      width: 100% !important;
      --nav-spotlight-x: -300px;
      --nav-spotlight-y: -300px;
      --nav-spotlight-opacity: 0;
    }
    [data-testid="stSidebar"] [data-testid="stBaseButton-primary"]::before {
      content: "";
      position: absolute;
      inset: 0;
      border-radius: inherit;
      background: radial-gradient(
        140px circle at var(--nav-spotlight-x) var(--nav-spotlight-y),
        rgba(255,255,255,0.12) 0%,
        rgba(0,217,255,0.06) 45%,
        transparent 70%
      );
      opacity: var(--nav-spotlight-opacity);
      transition: opacity 0.3s ease;
      pointer-events: none;
      z-index: 0;
    }
    [data-testid="stSidebar"] [data-testid="stBaseButton-primary"] > * {
      position: relative; z-index: 1;
    }
    [data-testid="stSidebar"] [data-testid="stBaseButton-primary"]:hover {
      opacity: 0.95 !important;
      box-shadow: 0 0 16px rgba(139,44,255,0.7) !important;
    }

    /* ── Header row: brand col + toggle col ── */
    [data-testid="stSidebar"] [data-testid="stHorizontalBlock"] {
      gap: 0 !important;
      align-items: center !important;
    }
    [data-testid="stSidebar"]
      [data-testid="stHorizontalBlock"]
      [data-testid="stBaseButton-secondary"] {
      background: rgba(139,44,255,0.15) !important;
      border: 1px solid rgba(139,92,246,0.45) !important;
      color: #AAB4D0 !important;
      border-radius: 6px !important;
      font-size: 0.78rem !important;
      font-weight: 700 !important;
      min-height: 28px !important;
    }
    [data-testid="stSidebar"]
      [data-testid="stHorizontalBlock"]
      [data-testid="stBaseButton-secondary"]:hover {
      background: rgba(139,44,255,0.30) !important;
      border-color: rgba(139,92,246,0.8) !important;
      color: #F5F7FF !important;
    }

    /* ── Suppress Streamlit's native tooltip bubbles on ALL sidebar buttons.
          Streamlit renders help= text as a <div data-testid="stTooltipHoverTarget">
          wrapper and shows a floating popover. We hide that popover entirely in
          the sidebar so our own CSS ::after tooltip (below) is the only one shown.
          The [data-testid="stTooltipContent"] selector targets the actual popover
          panel that appears in the DOM; visibility:hidden keeps it out of layout. */
    [data-testid="stSidebar"] [data-testid="stTooltipHoverTarget"] > div[role="tooltip"],
    [data-testid="stSidebar"] [data-testid="stTooltipContent"],
    [data-testid="stSidebar"] div[data-radix-popper-content-wrapper],
    [data-testid="stSidebar"] [data-testid="stTooltipHoverTarget"] ~ div {
      display: none !important;
      visibility: hidden !important;
      pointer-events: none !important;
    }

    /* ── CSS-only tooltip on the collapsed icon wrapper divs ──────────────
       Each icon button is wrapped in a div with data-bd-tip="<page name>".
       The ::after pseudo-element renders the label to the right of the icon.

       Delay-in  : transition-delay 350ms on opacity  → tooltip only appears
                   after the user has hovered for 350 ms.
       Instant-out: transition-delay 0ms on mouse-leave (default) → disappears
                   the moment the pointer moves away.                         */
    [data-bd-tip] {
      position: relative !important;
    }
    [data-bd-tip]::after {
      content: attr(data-bd-tip);
      position: absolute;
      left: calc(100% + 10px);
      top: 50%;
      transform: translateY(-50%);
      background: #1A2040;
      color: #F5F7FF;
      font-size: 0.78rem;
      font-weight: 500;
      white-space: nowrap;
      padding: 5px 10px;
      border-radius: 6px;
      border: 1px solid rgba(139,92,246,0.4);
      box-shadow: 0 4px 14px rgba(0,0,0,0.5);
      pointer-events: none;
      /* hidden by default */
      opacity: 0;
      /* delay appearing by 350 ms; disappear instantly */
      transition: opacity 0s ease 0s;
      z-index: 9999;
    }
    [data-bd-tip]:hover::after {
      opacity: 1;
      /* 350 ms delay before showing */
      transition: opacity 0.01s ease 0.35s;
    }
    </style>
    """, unsafe_allow_html=True)

    # ── Sidebar width — only the sidebar, never stMain ─────────────────────
    # Streamlit's flex layout makes stMain fill the remaining space by itself.
    # Setting margin-left / width on stMain in addition creates a double-offset
    # blank gap, which is exactly what causes the layout bug reported.
    if collapsed:
        st.markdown(f"""
        <style>
        /* ── Collapsed: narrow sidebar shell ── */
        section[data-testid="stSidebar"],
        section[data-testid="stSidebar"] > div:first-child {{
          width:     {SIDEBAR_COLLAPSED_W} !important;
          min-width: {SIDEBAR_COLLAPSED_W} !important;
          max-width: {SIDEBAR_COLLAPSED_W} !important;
        }}

        /* ── Match the expanded sidebar's vertical rhythm ─────────────────
           The expanded sidebar uses Streamlit's default vertical block gap
           (~8 px) between each button widget, and each button has a natural
           height of ~38 px — giving ~46 px per navigation slot.
           We replicate those same two values here so the icon spacing in
           the collapsed state is visually identical to the expanded state.  */
        section[data-testid="stSidebar"]
          [data-testid="stVerticalBlock"] {{
          gap: 8px !important;
        }}

        /* Zero out any extra margin/padding Streamlit puts on wrapper divs
           so the gap above is the only spacing between items.              */
        section[data-testid="stSidebar"]
          [data-testid="stVerticalBlock"]
          > div[data-testid="stVerticalBlockBorderWrapper"],
        section[data-testid="stSidebar"]
          [data-testid="stVerticalBlock"]
          > div {{
          margin-top:    0 !important;
          margin-bottom: 0 !important;
          padding-top:   0 !important;
          padding-bottom:0 !important;
        }}

        /* Icon buttons: same height as expanded-sidebar buttons, centered  */
        [data-testid="stSidebar"] [data-testid="stBaseButton-secondary"],
        [data-testid="stSidebar"] [data-testid="stBaseButton-primary"] {{
          text-align:      center !important;
          justify-content: center !important;
          padding-left:    0 !important;
          padding-right:   0 !important;
          padding-top:     8px !important;
          padding-bottom:  8px !important;
          font-size:       1.15rem !important;
          min-height:      38px !important;
          height:          38px !important;
          line-height:     1 !important;
        }}

        /* Tooltip wrapper must not add space of its own */
        [data-bd-tip] {{
          margin-top:    0 !important;
          margin-bottom: 0 !important;
          display:       block !important;
        }}
        </style>
        """, unsafe_allow_html=True)
    else:
        st.markdown(f"""
        <style>
        section[data-testid="stSidebar"],
        section[data-testid="stSidebar"] > div:first-child {{
          width:     {SIDEBAR_EXPANDED_W} !important;
          min-width: {SIDEBAR_EXPANDED_W} !important;
          max-width: {SIDEBAR_EXPANDED_W} !important;
        }}
        </style>
        """, unsafe_allow_html=True)

    # ══════════════════════════════════════════════════════════════════════
    with st.sidebar:

        if not collapsed:
            # ── EXPANDED STATE ────────────────────────────────────────────

            # Header: brand (wide col) + « toggle (narrow col)
            brand_col, toggle_col = st.columns([5, 1])

            with brand_col:
                # white-space:nowrap prevents the brand name wrapping
                st.markdown(f"""
                <div style="display:flex;align-items:center;gap:10px;
                            padding:10px 0 6px 0;min-width:0;">
                  <div style="background:linear-gradient(135deg,#8B2CFF,#C13BFF);
                              border-radius:8px;padding:6px 10px;
                              font-size:1.3rem;flex-shrink:0;">&lt;/&gt;</div>
                  <div style="min-width:0;overflow:hidden;">
                    <div style="font-weight:800;font-size:1.0rem;color:#F5F7FF;
                                line-height:1.2;white-space:nowrap;">
                      {APP_NAME}</div>
                    <div style="font-size:0.68rem;color:#AAB4D0;
                                letter-spacing:0.07em;white-space:nowrap;">
                      {APP_TAGLINE}</div>
                  </div>
                </div>
                """, unsafe_allow_html=True)

            with toggle_col:
                st.markdown("<div style='padding-top:16px;'>",
                            unsafe_allow_html=True)
                if st.button("«", key="sidebar_collapse_btn",
                             use_container_width=True):
                    st.session_state.sidebar_collapsed = True
                    st.rerun()
                st.markdown("</div>", unsafe_allow_html=True)

            st.markdown(
                "<hr style='border-color:rgba(139,92,246,0.3);"
                "margin:2px 0 10px 0;'>",
                unsafe_allow_html=True,
            )

            # Nav buttons — icon + label
            for icon, page in PAGES:
                is_active = st.session_state.active_page == page
                if st.button(
                    f"{icon}  {page}",
                    key=f"nav_{page}",
                    use_container_width=True,
                    type="primary" if is_active else "secondary",
                ):
                    st.session_state.active_page = page
                    st.rerun()

            st.markdown("<div style='height:40px;'></div>",
                        unsafe_allow_html=True)

            st.markdown("""
            <div style="position:absolute;bottom:20px;left:0;right:0;
                        text-align:center;font-size:0.72rem;
                        color:rgba(170,180,208,0.5);">
              BugDetector AI · Academic Project
            </div>
            """, unsafe_allow_html=True)

        else:
            # ── COLLAPSED STATE — icons only, centered ────────────────────

            st.markdown("<div style='height:10px;'></div>",
                        unsafe_allow_html=True)

            if st.button("»", key="sidebar_expand_btn",
                         use_container_width=True):
                st.session_state.sidebar_collapsed = False
                st.rerun()

            st.markdown(
                "<hr style='border-color:rgba(139,92,246,0.3);"
                "margin:8px 0 8px 0;'>",
                unsafe_allow_html=True,
            )

            for icon, page in PAGES:
                is_active = st.session_state.active_page == page
                # Wrap the button in a div with our custom CSS tooltip data attribute
                st.markdown(f'<div data-bd-tip="{page}">', unsafe_allow_html=True)
                if st.button(
                    icon.strip(),
                    key=f"nav_icon_{page}",
                    use_container_width=True,
                    # NO help= parameter — we provide our own CSS tooltip instead
                    type="primary" if is_active else "secondary",
                ):
                    st.session_state.active_page = page
                    st.rerun()
                st.markdown("</div>", unsafe_allow_html=True)

    return st.session_state.active_page
