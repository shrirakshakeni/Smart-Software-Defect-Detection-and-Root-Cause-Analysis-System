# pages/about_project.py - Academic project information page

import streamlit as st
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from components.reusable_ui import load_css, page_header


def render():
    load_css()
    page_header("ℹ️", "About Project",
                "Learn about the AI-Based Software Bug Detection and Root Cause Analysis System.")

    top_left, top_right = st.columns(2)

    # ── Project Overview ───────────────────────────────────────────────────────
    with top_left:
        st.markdown("""
        <div class="bd-spotlight-card"
             style="background:#111A39;border:1px solid rgba(139,92,246,0.4);
                    border-radius:12px;padding:20px 24px;min-height:200px;">
          <div style="display:flex;align-items:center;gap:10px;margin-bottom:12px;">
            <div style="background:linear-gradient(135deg,#8B2CFF,#C13BFF);
                        border-radius:8px;padding:8px 10px;font-size:1.3rem;">🎯</div>
            <div style="font-weight:700;color:#F5F7FF;font-size:1rem;">Project Overview</div>
          </div>
          <p style="color:#AAB4D0;font-size:0.88rem;line-height:1.65;">
            The AI-Based Software Bug Detection and Root Cause Analysis System
            automatically detects bugs in Python, Java, JavaScript, and C programs,
            identifies their root cause, and suggests possible fixes using
            AI/ML and static analysis techniques.
          </p>
          <p style="color:#AAB4D0;font-size:0.88rem;line-height:1.65;">
            It integrates software metrics, failure-log analysis, and test-coverage-based
            fault localisation to help developers identify defect-prone modules,
            understand probable failure causes, and prioritise suspicious statements.
          </p>
        </div>
        """, unsafe_allow_html=True)

    # ── Key Features ───────────────────────────────────────────────────────────
    with top_right:
        features = [
            ("&lt;/&gt;", "#00D9FF", "Multi-Language Support"),
            ("🔍",  "#FF4444", "Bug Detection (Syntax, Runtime, Logical, etc.)"),
            ("🎯",  "#00E5A0", "Root Cause Analysis"),
            ("💡",  "#FFB000", "Fix Suggestions (With Explanation)"),
            ("🕐",  "#8B2CFF", "Analysis History"),
            ("📄",  "#FF36C9", "Report Generation (PDF/JSON/CSV)"),
        ]
        feat_html = "".join(
            f"""<div style="display:flex;align-items:center;gap:10px;
                            padding:8px 10px;border-radius:8px;margin-bottom:6px;
                            background:rgba(255,255,255,0.03);border:1px solid rgba(139,92,246,0.2);">
                  <span style="font-size:1rem;">{icon}</span>
                  <span style="color:{color};font-size:0.85rem;font-weight:500;">{label}</span>
                </div>"""
            for icon, color, label in features
        )
        st.markdown(f"""
        <div class="bd-spotlight-card"
             style="background:#111A39;border:1px solid rgba(139,92,246,0.4);
                    border-radius:12px;padding:20px 24px;">
          <div style="display:flex;align-items:center;gap:10px;margin-bottom:12px;">
            <div style="background:linear-gradient(135deg,#FFB000,#FF36C9);
                        border-radius:8px;padding:8px 10px;font-size:1.3rem;">⭐</div>
            <div style="font-weight:700;color:#F5F7FF;font-size:1rem;">Key Features</div>
          </div>
          {feat_html}
        </div>
        """, unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    bot_left, bot_right = st.columns(2)

    # ── Technology Stack ───────────────────────────────────────────────────────
    with bot_left:
        stack = [
            ("Programming",   "🐍", "Python",                      "#00D9FF"),
            ("Frontend (UI)", "🎨", "Streamlit",                   "#FF36C9"),
            ("AI / ML",       "🤖", "Scikit-learn, XGBoost",       "#8B2CFF"),
            ("Code Analysis", "🔍", "AST, Pyflakes, javac, Node.js, GCC", "#00E5A0"),
            ("Data & Reports","📊", "SQLite, Plotly, fpdf2","#FFB000"),
            ("Environment",   "💻", "VS Code",   "#00D9FF"),
        ]
        rows_html = "".join(
            f"""<tr>
                  <td style="padding:7px 10px;">
                    <span style="background:rgba(255,255,255,0.05);border-radius:6px;
                                 padding:3px 10px;font-size:0.8rem;color:#AAB4D0;">{cat}</span>
                  </td>
                  <td style="padding:7px 10px;">
                    <span style="font-size:1rem;">{icon}</span>
                  </td>
                  <td style="padding:7px 10px;color:{color};font-size:0.85rem;font-weight:500;">
                    {tech}
                  </td>
                </tr>"""
            for cat, icon, tech, color in stack
        )
        st.markdown(f"""
        <div class="bd-spotlight-card"
             style="background:#111A39;border:1px solid rgba(139,92,246,0.4);
                    border-radius:12px;padding:20px 24px;">
          <div style="display:flex;align-items:center;gap:10px;margin-bottom:12px;">
            <div style="background:linear-gradient(135deg,#00D9FF,#8B2CFF);
                        border-radius:8px;padding:8px 10px;font-size:1.3rem;">🗂️</div>
            <div style="font-weight:700;color:#F5F7FF;font-size:1rem;">Technology Stack</div>
          </div>
          <table style="width:100%;border-collapse:collapse;">
            <tbody>{rows_html}</tbody>
          </table>
        </div>
        """, unsafe_allow_html=True)

    # ── System Workflow ────────────────────────────────────────────────────────
    with bot_right:
        workflow_steps = [
            ("📥", "Upload / Paste Code",  "#8B2CFF"),
            ("🔍", "Detect Language",       "#00D9FF"),
            ("🐛", "Analyze & Detect Bugs", "#FF4444"),
            ("🎯", "Find Root Cause",        "#00E5A0"),
            ("💡", "Suggest Fixes",          "#FFB000"),
            ("📄", "Generate Report",        "#FF36C9"),
        ]
        steps_html = "".join(
            f"""<div style="display:flex;align-items:center;gap:0;">
                  <div style="background:#0D1330;border:1px solid {color}44;
                              border-radius:8px;padding:12px 10px;text-align:center;
                              min-width:85px;flex:1;">
                    <div style="font-size:1.3rem;">{icon}</div>
                    <div style="font-size:0.68rem;color:{color};margin-top:4px;
                                font-weight:600;">{label}</div>
                  </div>
                  <div style="color:#8B2CFF;font-size:1.2rem;padding:0 2px;">{"→" if i < len(workflow_steps)-1 else "&nbsp;"}</div>
                </div>"""
            for i, (icon, label, color) in enumerate(workflow_steps)
        )
        st.markdown(f"""
        <div class="bd-spotlight-card"
             style="background:#111A39;border:1px solid rgba(139,92,246,0.4);
                    border-radius:12px;padding:20px 24px;">
          <div style="display:flex;align-items:center;gap:10px;margin-bottom:16px;">
            <div style="background:linear-gradient(135deg,#00E5A0,#00D9FF);
                        border-radius:8px;padding:8px 10px;font-size:1.3rem;">⚙️</div>
            <div style="font-weight:700;color:#F5F7FF;font-size:1rem;">System Workflow</div>
          </div>
          <div style="display:flex;align-items:center;flex-wrap:wrap;gap:4px;">
            {steps_html}
          </div>
        </div>
        """, unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    # ── Project Information ────────────────────────────────────────────────────
    info_col, math_col = st.columns(2)

    with info_col:
        info_rows = [
            ("🎓 Domain",  "Artificial Intelligence &amp; Machine Learning"),
            ("🔬 Type",    "Academic / Research Project"),
            ("🌐 Languages","Python, Java, JavaScript, C"),
        ]
        rows_h = "".join(
            f'<div style="display:flex;gap:12px;padding:8px 0;'
            f'border-bottom:1px solid rgba(255,255,255,0.05);">'
            f'<span style="color:#AAB4D0;min-width:120px;font-size:0.85rem;">{k}</span>'
            f'<span style="color:#F5F7FF;font-size:0.85rem;">{v}</span></div>'
            for k, v in info_rows
        )
        st.markdown(f"""
        <div class="bd-spotlight-card"
             style="background:#111A39;border:1px solid rgba(139,92,246,0.4);
                    border-radius:12px;padding:20px 24px;">
          <div style="font-weight:700;color:#F5F7FF;margin-bottom:12px;">ℹ️ Project Information</div>
          {rows_h}
        </div>
        """, unsafe_allow_html=True)

    with math_col:
        st.markdown("""
        <div class="bd-spotlight-card"
             style="background:#111A39;border:1px solid rgba(139,92,246,0.4);
                    border-radius:12px;padding:20px 24px;">
          <div style="font-weight:700;color:#F5F7FF;margin-bottom:12px;">
            🧮 Research Methodology
          </div>

          <div style="margin-bottom:14px;">
            <div style="color:#8B2CFF;font-size:0.78rem;text-transform:uppercase;
                        letter-spacing:0.06em;margin-bottom:4px;">
              Defect Probability
            </div>
            <div style="background:#0A0E24;border-radius:6px;padding:8px 12px;
                        font-family:monospace;color:#00D9FF;font-size:0.85rem;">
              p(m) = RF predicted probability for module m
            </div>
          </div>

          <div style="margin-bottom:14px;">
            <div style="color:#00E5A0;font-size:0.78rem;text-transform:uppercase;
                        letter-spacing:0.06em;margin-bottom:4px;">
              Ochiai Suspiciousness
            </div>
            <div style="background:#0A0E24;border-radius:6px;padding:8px 12px;
                        font-family:monospace;color:#00E5A0;font-size:0.85rem;">
              Susp(s) = e_f / √(F × (e_f + e_p))
            </div>
            <div style="color:#AAB4D0;font-size:0.76rem;margin-top:4px;">
              e_f = failing tests executing s &nbsp;|&nbsp;
              e_p = passing tests executing s &nbsp;|&nbsp;
              F = total failing tests
            </div>
          </div>

          <div>
            <div style="color:#FFB000;font-size:0.78rem;text-transform:uppercase;
                        letter-spacing:0.06em;margin-bottom:4px;">
              Evidence Fusion
            </div>
            <div style="background:#0A0E24;border-radius:6px;padding:8px 12px;
                        font-family:monospace;color:#FFB000;font-size:0.85rem;">
              Priority(s) = p(m) × Susp(s)
            </div>
            <div style="color:#AAB4D0;font-size:0.76rem;margin-top:4px;">
              Prioritisation heuristic only — not proof of causation.
            </div>
          </div>
        </div>
        """, unsafe_allow_html=True)

    # ── Limitations ────────────────────────────────────────────────────────────
    st.markdown("<br>", unsafe_allow_html=True)
    limitations = [
        "The reference paper uses controlled synthetic datasets (3,000 modules, 1,800 log templates). "
        "Its reported metrics are not proof of real-world performance.",
        "The evidence-fusion rule requires separate empirical evaluation on real project data.",
        "Language-specific analysis depends on available system tools (pyflakes, javac, node, gcc/clang).",
        "Predictions are decision-support information, not proof of causation.",
        "Developers must verify and test every suggested correction before applying it.",
    ]
    items_html = "".join(
        f'<div style="display:flex;gap:10px;padding:7px 0;border-bottom:1px solid rgba(255,255,255,0.04);">'
        f'<span style="color:#FFB000;">⚠️</span>'
        f'<span style="color:#AAB4D0;font-size:0.85rem;">{lim}</span></div>'
        for lim in limitations
    )
    st.markdown(f"""
    <div class="bd-spotlight-card bd-spotlight-card--amber"
         style="background:rgba(255,176,0,0.04);border:1px solid rgba(255,176,0,0.25);
                border-radius:12px;padding:18px 24px;">
      <div style="font-weight:700;color:#FFB000;margin-bottom:10px;">
        ⚠️ Research Limitations and Disclaimer
      </div>
      {items_html}
    </div>
    """, unsafe_allow_html=True)
