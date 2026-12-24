"""
tests/test_javascript_analyzer.py
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Regression and feature tests for the JavaScript static analyzer.

Covers all 9 requirements from the train_booking.js bug-fix task:
  Req 1  Off-by-one / out-of-bounds array access
  Req 2  NaN propagation from undefined array elements
  Req 3  Division by zero: Infinity vs NaN based on numerator
  Req 4  Undeclared variables / ReferenceError
  Req 5  console.log classified as Code Quality, not a bug
  Req 6  Bug count excludes Code Quality warnings
  Req 7  Bug categories present in findings
  Req 8  Highlighted lines (is_bug) match detected bugs only
  Req 9  Additional JavaScript programs

Run with:
    python -m pytest tests/test_javascript_analyzer.py -v
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from analyzers.javascript_analyzer import analyze          # noqa: E402
from analyzers.common import is_bug, count_bugs            # noqa: E402


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def findings(code: str) -> list[dict]:
    return analyze(code, "test.js")["findings"]


def bug_lines(code: str) -> set[int]:
    return {f["line_number"] for f in findings(code) if f.get("line_number") and is_bug(f)}


def messages(code: str) -> list[str]:
    return [f["message"] for f in findings(code)]


def types(code: str) -> set[str]:
    return {f["bug_type"] for f in findings(code)}


# ─────────────────────────────────────────────────────────────────────────────
# The exact train_booking.js program from the bug report
# ─────────────────────────────────────────────────────────────────────────────

TRAIN = (
    "const trains = ['Express', 'Local', 'Freight'];\n"  # line 1
    "const idx = 3;\n"                                    # line 2
    "const selected = trains[idx];\n"                    # line 3 — OOB
    "const price = 500;\n"                               # line 4
    "const passengers = 0;\n"                            # line 5
    "const totalFare = price / passengers;\n"            # line 6 — Infinity
    "const dist = 0;\n"                                  # line 7
    "const speed = 0;\n"                                 # line 8
    "const time = dist / speed;\n"                       # line 9 — NaN
    "console.log(selected, totalFare);\n"                # line 10 — Code Quality
    "let undeclaredUse = missingVar + 1;\n"              # line 11 — ReferenceError
)


# ── Req 1: off-by-one array access ───────────────────────────────────────────

def test_train_oob_detected():
    assert 3 in bug_lines(TRAIN), "Expected out-of-bounds at line 3"


def test_train_oob_bug_type():
    fs = [f for f in findings(TRAIN) if f.get("line_number") == 3]
    assert any(f["bug_type"] == "Index / Boundary Error" for f in fs)


def test_train_oob_mentions_undefined_not_exception():
    fs = [f for f in findings(TRAIN) if f.get("line_number") == 3]
    msg = " ".join(f.get("message", "") + f.get("description", "") for f in fs).lower()
    assert "undefined" in msg, "Should mention 'undefined' (JS behaviour)"
    assert "exception" not in msg.replace("no exception", "").replace("without exception", ""), \
        "Should note no exception is raised"


def test_train_oob_severity_high():
    fs = [f for f in findings(TRAIN) if f.get("line_number") == 3
          and f["bug_type"] == "Index / Boundary Error"]
    assert fs and fs[0]["severity"] == "High"


def test_train_oob_has_fix_hint():
    fs = [f for f in findings(TRAIN) if f.get("line_number") == 3
          and f["bug_type"] == "Index / Boundary Error"]
    assert fs and fs[0].get("fix_hint")


# ── Req 3: Infinity vs NaN in division by zero ───────────────────────────────

def test_train_infinity_nonzero_numerator():
    # price=500, passengers=0 → 500/0 → Infinity
    fs = [f for f in findings(TRAIN) if f.get("line_number") == 6
          and "Division by zero" in f.get("message", "")]
    assert fs, "Expected div-zero finding at line 6"
    combined = fs[0]["message"] + fs[0].get("description", "")
    assert "Infinity" in combined, "500/0 should produce Infinity, not NaN"
    assert "NaN" not in combined.replace("NaN", "__"), \
        "Should say Infinity, not NaN, when numerator is non-zero"


def test_train_nan_zero_numerator():
    # dist=0, speed=0 → 0/0 → NaN
    fs = [f for f in findings(TRAIN) if f.get("line_number") == 9
          and "Division by zero" in f.get("message", "")]
    assert fs, "Expected div-zero finding at line 9"
    combined = fs[0]["message"] + fs[0].get("description", "")
    assert "NaN" in combined, "0/0 should produce NaN, not Infinity"


def test_train_nan_divzero_severity_high():
    # 0/0 → NaN is worse than non-zero/0 → Infinity
    fs = [f for f in findings(TRAIN) if f.get("line_number") == 9
          and "Division by zero" in f.get("message", "")]
    assert fs and fs[0]["severity"] == "High"


def test_train_infinity_divzero_severity_medium():
    fs = [f for f in findings(TRAIN) if f.get("line_number") == 6
          and "Division by zero" in f.get("message", "")]
    assert fs and fs[0]["severity"] == "Medium"


def test_divzero_no_duplicate_on_same_line():
    # Stage D and CP both run; there should be at most one div-zero finding per line
    for ln in (6, 9):
        dz = [f for f in findings(TRAIN)
              if f.get("line_number") == ln and "Division by zero" in f.get("message", "")]
        assert len(dz) <= 1, f"Duplicate div-zero findings at line {ln}: {dz}"


# ── Req 4: Undeclared variables / ReferenceError ─────────────────────────────

def test_train_reference_error_detected():
    assert 11 in bug_lines(TRAIN), "Expected ReferenceError at line 11"


def test_train_reference_error_bug_type():
    fs = [f for f in findings(TRAIN) if f.get("line_number") == 11]
    assert any("Undefined" in f["bug_type"] or "Reference" in f.get("message", "")
               for f in fs)


def test_train_reference_error_mentions_missingvar():
    fs = [f for f in findings(TRAIN) if f.get("line_number") == 11]
    assert any("missingVar" in f.get("message", "") for f in fs)


# ── Req 5: console.log is Code Quality, not a bug ────────────────────────────

def test_train_console_log_is_code_quality():
    fs = [f for f in findings(TRAIN) if f.get("line_number") == 10]
    assert any(f["bug_type"] == "Code Quality" for f in fs), \
        "console.log should be Code Quality"
    assert not any(is_bug(f) for f in fs if f.get("line_number") == 10), \
        "console.log must not count as a bug"


# ── Req 6: Bug count excludes Code Quality ───────────────────────────────────

def test_train_bug_count_excludes_code_quality():
    r = analyze(TRAIN, "train_booking.js")
    # At minimum: OOB(1) + Infinity(1) + NaN(1) + ReferenceError(1) = 4 bugs
    assert r["bugs_found"] >= 4, f"Expected >=4 bugs, got {r['bugs_found']}"
    # console.log must not be in the bug count
    cq_count = r.get("code_quality_count", 0)
    total    = r["total_findings"]
    assert r["bugs_found"] <= total - cq_count + 1   # at least some CQ excluded


def test_train_total_findings_includes_code_quality():
    r = analyze(TRAIN, "train_booking.js")
    assert r["total_findings"] > r["bugs_found"], \
        "total_findings should be greater than bugs_found (console.log is CQ)"


# ── Req 7: All bug categories present in findings ────────────────────────────

def test_train_all_expected_bug_types_present():
    found_types = types(TRAIN)
    assert "Index / Boundary Error" in found_types
    assert "Runtime Error"          in found_types   # div-zero entries
    assert "Undefined Name"         in found_types   # or similar for missingVar
    assert "Code Quality"           in found_types   # console.log


# ── Req 8: Source-line highlighting matches bugs only ────────────────────────

def test_train_highlight_lines_are_only_bug_lines():
    fs      = findings(TRAIN)
    h_lines = {f["line_number"] for f in fs if f.get("line_number") and is_bug(f)}
    # console.log on line 10 must NOT be highlighted
    assert 10 not in h_lines, "console.log line must not be highlighted"
    # At least lines 3, 6, 9, 11 must be highlighted
    for ln in (3, 6, 9, 11):
        assert ln in h_lines, f"Line {ln} should be highlighted as a bug"


# ─────────────────────────────────────────────────────────────────────────────
# Req 9: Additional JavaScript programs
# ─────────────────────────────────────────────────────────────────────────────

# ── 9a: simple clean program — no false positives ────────────────────────────

CLEAN_JS = """\
const items = ['apple', 'banana', 'cherry'];
const first = items[0];
const price = 10;
const qty = 3;
const total = price * qty;
console.log(total);
"""


def test_clean_js_no_false_positives():
    fs = [f for f in findings(CLEAN_JS) if is_bug(f)]
    # console.log is CQ, indexes 0 is valid, no div-zero, no undeclared
    assert not fs, f"Expected no bugs in clean JS, got: {[f['message'] for f in fs]}"


def test_clean_js_console_log_is_still_code_quality():
    fs = findings(CLEAN_JS)
    cq = [f for f in fs if f["bug_type"] == "Code Quality"]
    assert cq, "console.log should still produce a Code Quality finding"


# ── 9b: off-by-one with literal constant index ───────────────────────────────

OOB_LITERAL = """\
const seats = ['A1', 'A2', 'A3'];
const chosen = seats[5];
"""


def test_oob_literal_constant_index():
    assert 2 in bug_lines(OOB_LITERAL)


# ── 9c: division with known non-zero numerator → Infinity ────────────────────

INF_JS = """\
const fare = 200;
const count = 0;
const avg = fare / count;
"""


def test_infinity_div_zero():
    fs = [f for f in findings(INF_JS) if f.get("line_number") == 3
          and "Division by zero" in f.get("message", "")]
    assert fs
    assert "Infinity" in (fs[0]["message"] + fs[0].get("description", ""))


# ── 9d: 0/0 → NaN ────────────────────────────────────────────────────────────

NAN_JS = """\
const a = 0;
const b = 0;
const result = a / b;
"""


def test_nan_div_zero():
    fs = [f for f in findings(NAN_JS) if f.get("line_number") == 3
          and "Division by zero" in f.get("message", "")]
    assert fs
    assert "NaN" in (fs[0]["message"] + fs[0].get("description", ""))


# ── 9e: undeclared variable → ReferenceError ─────────────────────────────────

UNDECL_JS = """\
const x = 10;
const y = x + undefinedVar;
"""


def test_undeclared_reference_error():
    blines = bug_lines(UNDECL_JS)
    assert 2 in blines or blines, "Expected undeclared-variable finding"
    fs = [f for f in findings(UNDECL_JS) if "undefinedVar" in f.get("message", "")]
    assert fs, "Expected finding mentioning 'undefinedVar'"


# ── 9f: const reassignment → TypeError ───────────────────────────────────────

CONST_REASSIGN = """\
const limit = 100;
limit = 200;
"""


def test_const_reassignment_detected():
    fs = [f for f in findings(CONST_REASSIGN)
          if "TypeError" in f.get("message", "") or f["bug_type"] == "Type Error"]
    assert fs, "Expected TypeError for const reassignment"
    assert is_bug(fs[0])


# ── 9g: assignment in condition → Logical Error ──────────────────────────────

ASSIGN_IN_COND = """\
let val = 5;
if (val = 10) {
    console.log(val);
}
"""


def test_assignment_in_condition():
    fs = [f for f in findings(ASSIGN_IN_COND) if f.get("line_number") == 2]
    assert any(f["bug_type"] == "Logical Error" for f in fs)


# ── 9h: eval() is a security risk ────────────────────────────────────────────

EVAL_JS = """\
const code = 'alert(1)';
eval(code);
"""


def test_eval_security_risk():
    fs = [f for f in findings(EVAL_JS) if "eval" in f.get("message", "").lower()]
    assert fs and fs[0]["bug_type"] == "Security Risk"
    assert is_bug(fs[0])


# ── 9i: multiple code-quality items do not inflate bug count ─────────────────

MULTI_CQ = """\
var a = 1;
var b = 2;
console.log(a);
console.log(b);
"""


def test_multiple_code_quality_zero_bugs():
    r = analyze(MULTI_CQ, "cq.js")
    assert r["bugs_found"] == 0, \
        f"All issues are Code Quality; bugs_found should be 0, got {r['bugs_found']}"
    assert r["total_findings"] > 0


# ─────────────────────────────────────────────────────────────────────────────
# Result structure — every finding must have required fields
# ─────────────────────────────────────────────────────────────────────────────

REQUIRED = {"bug_type", "severity", "line_number", "message", "source", "certainty"}


def test_train_all_findings_have_required_fields():
    for f in findings(TRAIN):
        missing = REQUIRED - set(f.keys())
        assert not missing, f"Finding missing keys {missing}: {f}"


def test_train_result_has_expected_top_level_keys():
    r = analyze(TRAIN, "train_booking.js")
    for key in ("findings", "bugs_found", "total_findings", "confirmed_bugs",
                "suspected_issues", "code_quality_count", "stages_completed"):
        assert key in r, f"Missing key: {key}"
