# _pages/account.py - Account / local profile page

import os
import sys

import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from components.reusable_ui import load_css, page_header
from database.settings_repository import get_profile, save_profile
from database.analysis_repository import get_dashboard_stats

# 10 avatar options
AVATAR_OPTIONS = ["🧑‍💻", "👩‍💻", "👨‍💻", "🦊", "🐱", "🐧", "🦉", "🤖", "🦸", "🧙"]

SECTION_STYLE = (
    "background:#111A39;border:1px solid rgba(139,92,246,0.4);"
    "border-radius:12px;padding:20px 24px;margin-bottom:18px;"
)

LABEL_STYLE = (
    "font-weight:700;color:#F5F7FF;font-size:0.95rem;"
    "margin-bottom:12px;letter-spacing:0.02em;"
)

NOTE_STYLE = (
    "background:rgba(255,176,0,0.08);border-left:3px solid #FFB000;"
    "padding:9px 14px;border-radius:6px;color:#AAB4D0;"
    "font-size:0.83rem;margin-top:8px;"
)


def render():
    load_css()
    page_header("👤", "Account", "Manage your local profile and view application statistics")

    # ── Load profile ───────────────────────────────────────────────────────────
    profile = get_profile()

    # ── SECTION 1 — Profile Card ───────────────────────────────────────────────
    st.markdown(f'<div style="{SECTION_STYLE}">', unsafe_allow_html=True)
    st.markdown(f'<div style="{LABEL_STYLE}">🪪 Profile</div>', unsafe_allow_html=True)

    avatar_col, fields_col = st.columns([1, 3], gap="medium")

    with avatar_col:
        cur_avatar = profile.get("avatar_emoji", "🧑‍💻")
        if cur_avatar not in AVATAR_OPTIONS:
            cur_avatar = AVATAR_OPTIONS[0]

        # Large avatar display
        st.markdown(
            f'<div style="font-size:4rem;text-align:center;'
            f'background:#0A1028;border:1px solid rgba(139,92,246,0.4);'
            f'border-radius:50%;width:90px;height:90px;line-height:90px;'
            f'margin:0 auto 10px auto;">{cur_avatar}</div>',
            unsafe_allow_html=True,
        )

        avatar = st.selectbox(
            "Choose avatar",
            options=AVATAR_OPTIONS,
            index=AVATAR_OPTIONS.index(cur_avatar),
            key="account_avatar",
            label_visibility="collapsed",
        )

    with fields_col:
        display_name = st.text_input(
            "Display Name",
            value=profile.get("display_name", "User"),
            key="account_display_name",
            placeholder="Enter your display name",
        )
        email = st.text_input(
            "Email (local only — not used for login)",
            value=profile.get("email", ""),
            key="account_email",
            placeholder="e.g. user@example.com",
        )
        bio = st.text_area(
            "Bio",
            value=profile.get("bio", ""),
            key="account_bio",
            placeholder="A short description about yourself",
            height=90,
        )

    st.markdown("</div>", unsafe_allow_html=True)

    # Save profile button
    save_col, _ = st.columns([1, 5])
    with save_col:
        if st.button("💾  Save Profile", key="btn_save_profile", use_container_width=True):
            save_profile(
                display_name=display_name or "User",
                email=email,
                avatar_emoji=avatar,
                bio=bio,
            )
            st.success("✅ Profile saved successfully.")
            st.rerun()

    # ── SECTION 2 — Account Information ───────────────────────────────────────
    st.markdown(f'<div style="{SECTION_STYLE}">', unsafe_allow_html=True)
    st.markdown(f'<div style="{LABEL_STYLE}">ℹ️ Account Information</div>', unsafe_allow_html=True)

    created_at = profile.get("created_at", "—")

    info_rows = [
        ("Account Type",  "Local Profile (no authentication)"),
        ("Member Since",  created_at),
        ("Storage",       "Local device — SQLite database"),
    ]

    for label, value in info_rows:
        st.markdown(
            f'<div style="display:flex;justify-content:space-between;'
            f'padding:7px 0;border-bottom:1px solid rgba(255,255,255,0.05);">'
            f'<span style="color:#AAB4D0;font-size:0.88rem;">{label}</span>'
            f'<span style="color:#F5F7FF;font-size:0.95rem;font-weight:600;">{value}</span>'
            f"</div>",
            unsafe_allow_html=True,
        )

    st.markdown(
        f'<div style="{NOTE_STYLE}">'
        "⚠️ This is a local profile stored on this device. "
        "No authentication is implemented — anyone with access to this device "
        "can view and edit this profile."
        "</div>",
        unsafe_allow_html=True,
    )
    st.markdown("</div>", unsafe_allow_html=True)

    # ── SECTION 3 — Application Stats ─────────────────────────────────────────
    st.markdown(f'<div style="{SECTION_STYLE}">', unsafe_allow_html=True)
    st.markdown(f'<div style="{LABEL_STYLE}">📊 Application Statistics</div>', unsafe_allow_html=True)

    try:
        stats = get_dashboard_stats()
    except Exception:
        stats = {"total_analyses": 0, "bugs_detected": 0,
                 "clean_programs": 0, "fixes_suggested": 0}

    stat_tiles = [
        ("📊", stats.get("total_analyses", 0),  "Total Analyses",   "#8B2CFF"),
        ("🐛", stats.get("bugs_detected",  0),  "Bugs Detected",    "#FF4444"),
        ("✅", stats.get("clean_programs", 0),  "Clean Programs",   "#00E5A0"),
        ("💡", stats.get("fixes_suggested", 0), "Fixes Suggested",  "#FFB000"),
    ]

    cols = st.columns(4, gap="small")
    for col, (icon, value, label, color) in zip(cols, stat_tiles):
        with col:
            st.markdown(
                f'<div style="background:#0A1028;border:1px solid {color}33;'
                f'border-top:3px solid {color};border-radius:10px;'
                f'padding:16px;text-align:center;">'
                f'<div style="font-size:1.5rem;">{icon}</div>'
                f'<div style="font-size:2rem;font-weight:800;color:#F5F7FF;'
                f'line-height:1.1;">{value}</div>'
                f'<div style="font-size:0.72rem;color:#AAB4D0;'
                f'text-transform:uppercase;letter-spacing:0.06em;'
                f'margin-top:4px;">{label}</div>'
                f"</div>",
                unsafe_allow_html=True,
            )

    st.markdown("</div>", unsafe_allow_html=True)
