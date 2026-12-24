"""
tests/test_logical_bugs.py
~~~~~~~~~~~~~~~~~~~~~~~~~~
Unit tests for the logical arithmetic bug detector
(analyzers/logical_bugs.py + its integration via defect_patterns.shared_checks).

Coverage
--------
Positive cases  – bugs that MUST be detected
Negative cases  – correct code that MUST NOT produce findings

Run with:
    python -m pytest tests/test_logical_bugs.py -v
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from analyzers.logical_bugs import find_logical_arithmetic_bugs   # noqa: E402
from analyzers.defect_patterns import shared_checks               # noqa: E402


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def bug_lines(code: str, lang: str) -> set[int]:
    """Line numbers of every logical-arithmetic finding."""
    return {r["line_number"] for r in find_logical_arithmetic_bugs(code, lang)}


def bug_messages(code: str, lang: str) -> list[str]:
    return [r["message"] for r in find_logical_arithmetic_bugs(code, lang)]


def via_shared(code: str, lang: str) -> list[dict]:
    """Findings coming through the shared_checks integration path."""
    return [f for f in shared_checks(code, lang)
            if f.get("detection_method") == "semantic-pattern"]


# ─────────────────────────────────────────────────────────────────────────────
# 1. Java – Employee salary
# ─────────────────────────────────────────────────────────────────────────────

JAVA_SALARY_BUG = """\
public class Employee {
    public static void main(String[] args) {
        double basicSalary = 50000;
        double hra         = 10000;
        double bonus       = 5000;
        double totalSalary = basicSalary + hra - bonus;
        System.out.println("Total: " + totalSalary);
    }
}
"""

JAVA_SALARY_OK = """\
public class Employee {
    public static void main(String[] args) {
        double basicSalary = 50000;
        double hra         = 10000;
        double bonus       = 5000;
        double totalSalary = basicSalary + hra + bonus;
        System.out.println("Total: " + totalSalary);
    }
}
"""

JAVA_TAX_BUG = """\
public class Payroll {
    double calc(double grossSalary, double tax) {
        double netSalary = grossSalary + tax;   // tax should be subtracted
        return netSalary;
    }
}
"""

JAVA_TAX_OK = """\
public class Payroll {
    double calc(double grossSalary, double tax) {
        double netSalary = grossSalary - tax;
        return netSalary;
    }
}
"""

JAVA_COMPOUND_BUG = """\
class Payroll {
    void adjust(double hra) {
        double totalSalary = 50000;
        totalSalary -= hra;   // wrong: should be +=
    }
}
"""

JAVA_COMPOUND_OK = """\
class Payroll {
    void adjust(double hra) {
        double totalSalary = 50000;
        totalSalary += hra;
    }
}
"""


def test_java_bonus_subtracted_detected():
    lines = bug_lines(JAVA_SALARY_BUG, "Java")
    assert 6 in lines, f"Expected line 6, got {lines}"


def test_java_bonus_subtracted_message():
    msgs = bug_messages(JAVA_SALARY_BUG, "Java")
    assert any("bonus" in m and "subtracted" in m for m in msgs), msgs


def test_java_bonus_subtracted_has_fix_hint():
    findings = find_logical_arithmetic_bugs(JAVA_SALARY_BUG, "Java")
    sal = [f for f in findings if "bonus" in f.get("message", "")]
    assert sal and sal[0].get("fix_hint"), "Expected a fix_hint"


def test_java_bonus_subtracted_root_cause():
    findings = find_logical_arithmetic_bugs(JAVA_SALARY_BUG, "Java")
    sal = [f for f in findings if "bonus" in f.get("message", "")]
    assert sal and "−" in sal[0].get("root_cause", "") or "'-'" in sal[0].get("root_cause", "")


def test_java_correct_salary_no_false_positive():
    assert bug_lines(JAVA_SALARY_OK, "Java") == set()


def test_java_tax_added_detected():
    lines = bug_lines(JAVA_TAX_BUG, "Java")
    assert 3 in lines, f"Expected line 3, got {lines}"


def test_java_correct_tax_no_false_positive():
    assert bug_lines(JAVA_TAX_OK, "Java") == set()


def test_java_compound_hra_subtracted_detected():
    lines = bug_lines(JAVA_COMPOUND_BUG, "Java")
    assert 4 in lines, f"Expected line 4, got {lines}"


def test_java_compound_correct_no_false_positive():
    assert bug_lines(JAVA_COMPOUND_OK, "Java") == set()


# ─────────────────────────────────────────────────────────────────────────────
# 2. Python – Employee salary
# ─────────────────────────────────────────────────────────────────────────────

PY_SALARY_BUG = """\
basic_salary = 50000
hra          = 10000
bonus        = 5000
total_salary = basic_salary + hra - bonus
print(total_salary)
"""

PY_SALARY_OK = """\
basic_salary = 50000
hra          = 10000
bonus        = 5000
total_salary = basic_salary + hra + bonus
print(total_salary)
"""

PY_TAX_BUG = """\
gross = 60000
tax   = 5000
net_salary = gross + tax
"""

PY_TAX_OK = """\
gross = 60000
tax   = 5000
net_salary = gross - tax
"""


def test_python_bonus_subtracted_detected():
    assert 4 in bug_lines(PY_SALARY_BUG, "Python")


def test_python_correct_salary_no_false_positive():
    assert bug_lines(PY_SALARY_OK, "Python") == set()


def test_python_tax_added_detected():
    assert 3 in bug_lines(PY_TAX_BUG, "Python")


def test_python_correct_tax_no_false_positive():
    assert bug_lines(PY_TAX_OK, "Python") == set()


# ─────────────────────────────────────────────────────────────────────────────
# 3. Java – Student marks
# ─────────────────────────────────────────────────────────────────────────────

JAVA_MARKS_BUG = """\
public class Student {
    public static void main(String[] args) {
        int math    = 85;
        int science = 90;
        int english = 78;
        int totalMarks = math + science - english;
        System.out.println(totalMarks);
    }
}
"""

JAVA_MARKS_OK = """\
public class Student {
    public static void main(String[] args) {
        int math    = 85;
        int science = 90;
        int english = 78;
        int totalMarks = math + science + english;
        System.out.println(totalMarks);
    }
}
"""

PY_MARKS_BUG = """\
math    = 85
science = 90
english = 78
total_marks = math + science - english
print(total_marks)
"""

PY_MARKS_OK = """\
math    = 85
science = 90
english = 78
total_marks = math + science + english
print(total_marks)
"""


def test_java_marks_english_subtracted_detected():
    lines = bug_lines(JAVA_MARKS_BUG, "Java")
    assert 6 in lines, f"Expected line 6, got {lines}"


def test_java_marks_english_subtracted_message():
    msgs = bug_messages(JAVA_MARKS_BUG, "Java")
    assert any("english" in m.lower() and "subtracted" in m for m in msgs), msgs


def test_java_correct_marks_no_false_positive():
    assert bug_lines(JAVA_MARKS_OK, "Java") == set()


def test_python_marks_english_subtracted_detected():
    assert 4 in bug_lines(PY_MARKS_BUG, "Python")


def test_python_correct_marks_no_false_positive():
    assert bug_lines(PY_MARKS_OK, "Python") == set()


# ─────────────────────────────────────────────────────────────────────────────
# 4. C and JavaScript – cross-language
# ─────────────────────────────────────────────────────────────────────────────

C_SALARY_BUG = """\
void calculateSalary() {
    double basicSalary = 50000, hra = 10000, bonus = 5000;
    double totalSalary = basicSalary + hra - bonus;
}
"""

C_SALARY_OK = """\
void calculateSalary() {
    double basicSalary = 50000, hra = 10000, bonus = 5000;
    double totalSalary = basicSalary + hra + bonus;
}
"""

JS_SALARY_BUG = """\
function calculateSalary() {
    let basicSalary = 50000, hra = 10000, bonus = 5000;
    let totalSalary = basicSalary + hra - bonus;
    return totalSalary;
}
"""

JS_SALARY_OK = """\
function calculateSalary() {
    let basicSalary = 50000, hra = 10000, bonus = 5000;
    let totalSalary = basicSalary + hra + bonus;
    return totalSalary;
}
"""


def test_c_bonus_subtracted_detected():
    assert 3 in bug_lines(C_SALARY_BUG, "C")


def test_c_correct_salary_no_false_positive():
    assert bug_lines(C_SALARY_OK, "C") == set()


def test_javascript_bonus_subtracted_detected():
    assert 3 in bug_lines(JS_SALARY_BUG, "JavaScript")


def test_javascript_correct_salary_no_false_positive():
    assert bug_lines(JS_SALARY_OK, "JavaScript") == set()


# ─────────────────────────────────────────────────────────────────────────────
# 5. False-positive guard – generic arithmetic must NOT be flagged
# ─────────────────────────────────────────────────────────────────────────────

GENERIC_MATH_JAVA = """\
class Calculator {
    int f(int a, int b, int c) {
        int result = a + b - c;
        return result;
    }
}
"""

GENERIC_MATH_PY = """\
a = 10
b = 5
c = 3
result = a + b - c
"""

VECTOR_MATH = """\
class Vector {
    void f() {
        double x = 3.0, y = 4.0, z = 1.0;
        double magnitude = x + y - z;
    }
}
"""


def test_no_fp_generic_java_math():
    assert bug_lines(GENERIC_MATH_JAVA, "Java") == set()


def test_no_fp_generic_python_math():
    assert bug_lines(GENERIC_MATH_PY, "Python") == set()


def test_no_fp_vector_math():
    assert bug_lines(VECTOR_MATH, "Java") == set()


# ─────────────────────────────────────────────────────────────────────────────
# 6. Result structure – every finding must carry required fields
# ─────────────────────────────────────────────────────────────────────────────

REQUIRED_FIELDS = {
    "bug_type", "severity", "line_number", "message",
    "description", "source", "certainty", "root_cause",
    "detection_method", "fix_hint",
}


def test_finding_has_all_required_fields():
    findings = find_logical_arithmetic_bugs(JAVA_SALARY_BUG, "Java")
    assert findings, "Expected at least one finding"
    for f in findings:
        missing = REQUIRED_FIELDS - set(f.keys())
        assert not missing, f"Missing keys: {missing}"


def test_bug_type_is_logical_error():
    findings = find_logical_arithmetic_bugs(JAVA_SALARY_BUG, "Java")
    for f in findings:
        assert f["bug_type"] == "Logical Error", f["bug_type"]


def test_severity_is_high_or_medium():
    findings = find_logical_arithmetic_bugs(JAVA_SALARY_BUG, "Java")
    for f in findings:
        assert f["severity"] in ("High", "Medium"), f["severity"]


def test_source_is_static():
    findings = find_logical_arithmetic_bugs(JAVA_SALARY_BUG, "Java")
    for f in findings:
        assert f["source"] == "static"


def test_detection_method_is_semantic_pattern():
    findings = find_logical_arithmetic_bugs(JAVA_SALARY_BUG, "Java")
    for f in findings:
        assert f["detection_method"] == "semantic-pattern"


# ─────────────────────────────────────────────────────────────────────────────
# 7. Integration – findings appear via shared_checks (the live pipeline path)
# ─────────────────────────────────────────────────────────────────────────────

def test_shared_checks_java_includes_logical_bug():
    findings = via_shared(JAVA_SALARY_BUG, "Java")
    assert findings, "shared_checks did not surface the logical bug"
    assert any("bonus" in f.get("message", "") for f in findings)


def test_shared_checks_python_includes_logical_bug():
    findings = via_shared(PY_SALARY_BUG, "Python")
    assert findings, "shared_checks did not surface the Python logical bug"


def test_shared_checks_correct_code_no_logical_findings():
    findings = via_shared(JAVA_SALARY_OK, "Java")
    assert findings == [], f"False positives from shared_checks: {findings}"


# ─────────────────────────────────────────────────────────────────────────────
# 8. Dashboard bug count – count_bugs() must include logical findings
# ─────────────────────────────────────────────────────────────────────────────

def test_count_bugs_includes_logical_error():
    from analyzers.common import count_bugs, is_bug
    findings = find_logical_arithmetic_bugs(JAVA_SALARY_BUG, "Java")
    assert findings, "No findings to count"
    assert all(is_bug(f) for f in findings), \
        "Logical error findings should be counted as bugs"
    assert count_bugs(findings) >= 1
