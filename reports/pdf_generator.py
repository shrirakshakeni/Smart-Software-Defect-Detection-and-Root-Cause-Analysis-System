# reports/pdf_generator.py - Generate PDF analysis reports using fpdf2

import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from utils.helpers import format_datetime
from utils.logger import get_logger

log = get_logger("reports.pdf")


_REPLACEMENTS = str.maketrans({
    "\u2014": "-", "\u2013": "-", "\u2018": "'", "\u2019": "'", "\u201c": '"',
    "\u201d": '"', "\u2026": "...", "\u2022": "-", "\u2192": "->", "\u00d7": "x",
    "\t": "    ",
})


def _safe(text) -> str:
    """Make text printable with fpdf2's built-in Latin-1 fonts."""
    if text is None:
        return ""
    text = str(text).translate(_REPLACEMENTS)
    return text.encode("latin-1", errors="replace").decode("latin-1")


def generate_pdf(record: dict) -> bytes:
    """Generate a PDF report for the given analysis record. Returns raw PDF bytes."""
    try:
        from fpdf import FPDF
    except ImportError:
        log.error("fpdf2 not installed")
        raise

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # ── Header ────────────────────────────────────────────────────────────────
    pdf.set_font("Helvetica", "B", 20)
    pdf.set_text_color(100, 50, 200)
    pdf.cell(0, 12, "BugDetector AI", new_x="LMARGIN", new_y="NEXT", align="C")

    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(100, 100, 100)
    pdf.cell(0, 6, "Smart Software Defect Detection and Root Cause Diagnosis Report", new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.ln(4)

    # ── Summary box ───────────────────────────────────────────────────────────
    pdf.set_fill_color(240, 240, 255)
    pdf.set_draw_color(140, 44, 255)
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(30, 30, 30)
    pdf.cell(0, 8, "Analysis Summary", new_x="LMARGIN", new_y="NEXT", fill=True)
    pdf.set_font("Helvetica", "", 10)

    rca = record.get("root_cause") or {}
    fields = [
        ("File",           record.get("filename", "N/A")),
        ("Language",       record.get("language", "N/A")),
        ("Analysed On",    format_datetime(record.get("analysis_date", ""))),
        ("Status",         record.get("status", "N/A")),
        ("Total Lines",    str(record.get("metrics", {}).get("loc", "N/A"))),
        ("Bugs Detected",  str(record.get("bugs_detected", 0))),
    ]
    if rca.get("available"):
        fields.append(("Root Cause",
                        f"{rca.get('top_category','')} "
                        f"({(rca.get('top_probability') or 0)*100:.1f}%)"))

    for label, value in fields:
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(50, 7, f"{_safe(label)}:")
        pdf.set_font("Helvetica", "", 10)
        pdf.cell(0, 7, _safe(str(value)), new_x="LMARGIN", new_y="NEXT")

    pdf.ln(4)

    # ── Bug Findings ──────────────────────────────────────────────────────────
    findings = record.get("findings", [])
    if findings:
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_fill_color(240, 240, 255)
        pdf.cell(0, 8, _safe(f"Diagnostic Findings ({len(findings)})"), new_x="LMARGIN", new_y="NEXT", fill=True)
        for i, f in enumerate(findings, 1):
            pdf.set_font("Helvetica", "B", 9)
            heading = (f"[{i}] {f.get('bug_type','?')} -- "
                       f"Line {f.get('line_number','?')} -- {f.get('severity','?')}")
            pdf.cell(0, 6, _safe(heading), new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", "", 9)
            pdf.set_text_color(60, 60, 60)
            desc = f.get("description") or f.get("message", "")
            pdf.multi_cell(0, 5, new_x="LMARGIN", new_y="NEXT", text=_safe(desc))
            pdf.set_text_color(30, 30, 30)
            pdf.ln(1)
        pdf.ln(2)

    # ── Root cause ────────────────────────────────────────────────────────────
    if rca.get("available"):
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_fill_color(240, 240, 255)
        pdf.cell(0, 8, "Root Cause Analysis", new_x="LMARGIN", new_y="NEXT", fill=True)
        pdf.set_font("Helvetica", "", 9)
        for t in rca.get("top3", []):
            pdf.multi_cell(0, 5, new_x="LMARGIN", new_y="NEXT", text=_safe(
                f"{t.get('rank')}. {t.get('category')} - {(t.get('probability') or 0) * 100:.1f}%"))
            if t.get("evidence"):
                pdf.set_text_color(90, 90, 90)
                pdf.multi_cell(0, 4, new_x="LMARGIN", new_y="NEXT", text=_safe(t["evidence"][:500]))
                pdf.set_text_color(30, 30, 30)
        pdf.set_font("Helvetica", "I", 8)
        pdf.multi_cell(0, 4, new_x="LMARGIN", new_y="NEXT", text=_safe(
            f"Basis: {rca.get('basis', 'log classifier')}. {rca.get('note', '')}"))
        pdf.ln(2)

    # ── Metrics ───────────────────────────────────────────────────────────────
    metrics = record.get("metrics", {})
    if metrics:
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_fill_color(240, 240, 255)
        pdf.cell(0, 8, "Software Metrics", new_x="LMARGIN", new_y="NEXT", fill=True)
        pdf.set_font("Helvetica", "", 10)
        metric_labels = {
            "loc":             "Lines of Code",
            "cyclomatic":      "Cyclomatic Complexity",
            "halstead_volume": "Halstead Volume",
            "nesting_depth":   "Nesting Depth",
            "fan_out":         "Fan-Out",
            "test_coverage":   "Test Coverage",
        }
        for key, label in metric_labels.items():
            val = metrics.get(key)
            if val is not None:
                pdf.cell(70, 6, f"{label}:")
                pdf.cell(0, 6, _safe(str(val)), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)

    # ── Defect Prediction ─────────────────────────────────────────────────────
    dp = record.get("defect_prediction", {})
    if dp.get("available"):
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_fill_color(240, 240, 255)
        pdf.cell(0, 8, "ML Defect Prediction", new_x="LMARGIN", new_y="NEXT", fill=True)
        pdf.set_font("Helvetica", "", 10)
        pdf.cell(70, 6, "Defect Probability:")
        pdf.cell(0, 6, f"{dp['defect_probability']*100:.1f}%", new_x="LMARGIN", new_y="NEXT")
        pdf.cell(70, 6, "Prediction:")
        pdf.cell(0, 6, _safe(dp.get("label", "N/A")), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "I", 8)
        pdf.set_text_color(100, 100, 100)
        pdf.multi_cell(0, 5, new_x="LMARGIN", new_y="NEXT", text=_safe(dp.get("note", "")))
        pdf.set_text_color(30, 30, 30)
        pdf.ln(2)

    # ── Fault localisation ────────────────────────────────────────────────────
    ranked = (record.get("fault_localization") or {}).get("ranked_statements") or []
    if ranked:
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_fill_color(240, 240, 255)
        pdf.cell(0, 8, "Fault Localisation (Ochiai)", new_x="LMARGIN", new_y="NEXT", fill=True)
        pdf.set_font("Helvetica", "", 9)
        for st_ in ranked[:15]:
            pdf.multi_cell(0, 5, new_x="LMARGIN", new_y="NEXT", text=_safe(
                f"#{st_.get('rank')}  line {st_.get('line_number')}  "
                f"score {st_.get('ochiai_score')}  {st_.get('statement', '')}"))
        pdf.ln(2)

    # ── Suggested Fixes ───────────────────────────────────────────────────────
    fixes = record.get("fixes", [])
    if fixes:
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_fill_color(240, 240, 255)
        pdf.cell(0, 8, _safe(f"Suggested Fixes ({len(fixes)})"), new_x="LMARGIN", new_y="NEXT", fill=True)
        for i, fx in enumerate(fixes, 1):
            pdf.set_font("Helvetica", "B", 9)
            pdf.cell(0, 6,
                     _safe(f"[{i}] Line {fx.get('line_number','?')} -- "
                           f"{fx.get('fix_type','')}"), new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", "", 9)
            pdf.multi_cell(0, 5, new_x="LMARGIN", new_y="NEXT", text=_safe(f"Explanation: {fx.get('explanation','')}"))
            if fx.get("fixed_code"):
                pdf.set_font("Courier", "", 8)
                pdf.set_text_color(30, 100, 30)
                pdf.multi_cell(0, 4, new_x="LMARGIN", new_y="NEXT", text=_safe(fx["fixed_code"][:1500]))
                pdf.set_text_color(30, 30, 30)
            pdf.set_font("Helvetica", "I", 8)
            pdf.set_text_color(150, 100, 0)
            pdf.multi_cell(0, 4, new_x="LMARGIN", new_y="NEXT", text=_safe(fx.get("disclaimer", "")))
            pdf.set_text_color(30, 30, 30)
            pdf.ln(2)

    # ── Limitations ───────────────────────────────────────────────────────────
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_fill_color(240, 240, 255)
    pdf.cell(0, 8, "Limitations and Disclaimer", new_x="LMARGIN", new_y="NEXT", fill=True)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(80, 80, 80)
    limitations = [
        "Models are trained on synthetic datasets; metrics reflect synthetic evaluation only.",
        "Predictions are decision-support information, not proof of defect causation.",
        "Suggested fixes are generated by pattern matching and must be reviewed by a developer.",
        "Language-specific analysis depends on available tools (pyflakes, javac, node, gcc/clang).",
        "Evidence fusion is a prioritisation heuristic, not a guaranteed fault location.",
        "Missing features (code churn, test coverage) reduce defect prediction reliability.",
    ]
    for lim in limitations:
        pdf.multi_cell(0, 5, new_x="LMARGIN", new_y="NEXT", text=_safe(f"- {lim}"))
        pdf.ln(1)

    pdf.set_text_color(30, 30, 30)
    pdf.ln(4)
    pdf.set_font("Helvetica", "I", 8)
    pdf.set_text_color(120, 120, 120)
    pdf.cell(0, 5,
             f"Generated by BugDetector AI on "
             f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
             align="C")

    return bytes(pdf.output())
