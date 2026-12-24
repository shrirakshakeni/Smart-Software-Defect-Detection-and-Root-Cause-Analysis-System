# reports/csv_generator.py - CSV export of tabular diagnostic findings

import csv
import io
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))


class _SafeWriter:
    """Prefix cells a spreadsheet would run as a formula (=, +, -, @)."""

    def __init__(self, writer):
        self._writer = writer

    def writerow(self, row):
        self._writer.writerow([
            "'" + c if isinstance(c, str) and c[:1] in "=+-@\t\r" and c else c for c in row])


def generate_csv(record: dict) -> str:
    """Return a CSV string containing all diagnostic findings and metrics."""
    output = io.StringIO()
    writer = _SafeWriter(csv.writer(output))

    # Header block
    writer.writerow(["BugDetector AI — Analysis Report"])
    writer.writerow(["Generated At", datetime.now().isoformat()])
    writer.writerow(["File",         record.get("filename", "")])
    writer.writerow(["Language",     record.get("language", "")])
    writer.writerow(["Status",       record.get("status", "")])
    writer.writerow(["Bugs Detected", record.get("bugs_detected", 0)])
    writer.writerow([])

    # Findings
    findings = record.get("findings", [])
    if findings:
        writer.writerow(["# Diagnostic Findings"])
        writer.writerow(["#", "Bug Type", "Severity", "Line", "Message", "Description", "Source"])
        for i, f in enumerate(findings, 1):
            writer.writerow([
                i,
                f.get("bug_type", ""),
                f.get("severity", ""),
                f.get("line_number", ""),
                f.get("message", ""),
                f.get("description", ""),
                f.get("source", ""),
            ])
        writer.writerow([])

    # Metrics
    metrics = record.get("metrics", {})
    if metrics:
        writer.writerow(["# Software Metrics"])
        writer.writerow(["Metric", "Value"])
        for k, v in metrics.items():
            writer.writerow([k, v])
        writer.writerow([])

    # Root cause
    rca = record.get("root_cause") or {}
    if rca.get("available"):
        writer.writerow(["# Root Cause Predictions"])
        writer.writerow(["Rank", "Category", "Share / Probability", "Evidence"])
        for t in rca.get("top3", []):
            writer.writerow([t.get("rank"), t.get("category"), t.get("probability"), t.get("evidence", "")])
        writer.writerow([])

    # Suggested fixes
    fixes = record.get("fixes", [])
    if fixes:
        writer.writerow(["# Suggested Fixes"])
        writer.writerow(["Line", "Type", "Original", "Suggested", "Explanation"])
        for fx in fixes:
            writer.writerow([fx.get("line_number"), fx.get("fix_type", ""),
                             fx.get("original_code", ""), fx.get("fixed_code", ""),
                             fx.get("explanation", "")])
        writer.writerow([])

    # Defect prediction
    dp = record.get("defect_prediction", {})
    if dp.get("available"):
        writer.writerow(["# ML Defect Prediction"])
        writer.writerow(["Metric", "Value"])
        writer.writerow(["Defect Probability", dp.get("defect_probability")])
        writer.writerow(["Prediction",         dp.get("label")])
        writer.writerow(["Threshold",          dp.get("threshold")])
        writer.writerow([])

    # Fault localisation
    fl = record.get("fault_localization", {})
    if fl.get("available"):
        writer.writerow(["# Fault Localisation (Ochiai)"])
        writer.writerow(["Rank", "Line", "Statement", "ef", "ep", "Total Failing", "Ochiai Score"])
        for s in fl.get("ranked_statements", []):
            writer.writerow([
                s.get("rank"), s.get("line_number"), s.get("statement", ""),
                s.get("ef"), s.get("ep"), s.get("total_failing"), s.get("ochiai_score"),
            ])
        writer.writerow([])

    writer.writerow(["Note: ML predictions are based on synthetic-trained models. Use as decision support only."])

    return output.getvalue()
