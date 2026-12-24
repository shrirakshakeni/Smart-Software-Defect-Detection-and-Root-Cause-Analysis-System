"""
Regression tests for the C analyzer and line-number preprocessor.
Tests all scenarios from the problem specification.

Run with:
    python tests/test_c_analyzer.py
"""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

ok = True
passed = 0
failed = 0


def chk(cond: bool, label: str):
    global ok, passed, failed
    if cond:
        passed += 1
        print(f"PASS  {label}")
    else:
        failed += 1
        print(f"FAIL  {label}")
        ok = False


# ── Import targets ─────────────────────────────────────────────────────────────
from utils.validators import strip_line_number_prefix
from analyzers.c_analyzer import analyze, _run_compiler_check

# ── Reference programs ────────────────────────────────────────────────────────

BUGGY_C = """\
#include <stdio.h>

int main() {
    int marks
    printf("Enter student marks: ");
    scanf("%d", marks);
    if (marks >= 40); {
        printf("Result: Pass\\n");
    }
    else {
        printf("Result: Fail\\n");
    }
    return 0
}
"""

CLEAN_C = """\
#include <stdio.h>

int main() {
    int marks;
    printf("Enter student marks: ");
    scanf("%d", &marks);
    if (marks >= 40) {
        printf("Result: Pass\\n");
    } else {
        printf("Result: Fail\\n");
    }
    return 0;
}
"""

# ── SECTION A: strip_line_number_prefix ───────────────────────────────────────
print("\n=== A: Line-number prefix stripping ===")

# A1: dot separator — full numbering
dot = "1. #include <stdio.h>\n2. int main() {\n3.     return 0;\n4. }\n"
result, stripped = strip_line_number_prefix(dot)
chk(stripped, "A1: N. format detected")
chk(result.splitlines()[0] == "#include <stdio.h>", "A1: first line clean")
chk(result.splitlines()[2] == "    return 0;", "A1: indentation preserved")

# A2: colon separator
colon = "1: #include <stdio.h>\n2: int main(){\n3:     return 0;\n4: }\n"
result, stripped = strip_line_number_prefix(colon)
chk(stripped, "A2: N: format detected")
chk(result.splitlines()[0] == "#include <stdio.h>", "A2: first line clean")

# A3: pipe separator
pipe = "1 | #include <stdio.h>\n2 | int main(){\n3 |     return 0;\n4 | }\n"
result, stripped = strip_line_number_prefix(pipe)
chk(stripped, "A3: N | format detected")
chk(result.splitlines()[0] == "#include <stdio.h>", "A3: first line clean")

# A4: clean code untouched
result, stripped = strip_line_number_prefix(CLEAN_C)
chk(not stripped, "A4: clean code NOT stripped")
chk(result == CLEAN_C, "A4: clean code returned unchanged")

# A5: out-of-sequence numbers not stripped
ooo = "1. int a;\n3. int b;\n4. int c;\n"
result, stripped = strip_line_number_prefix(ooo)
chk(not stripped, "A5: out-of-sequence numbers not stripped")

# A6: mixed separators not stripped
mixed = "1. int a;\n2: int b;\n3. int c;\n"
result, stripped = strip_line_number_prefix(mixed)
chk(not stripped, "A6: mixed separators not stripped")

# A7: single line not stripped (below minimum)
single = "1. int x;\n"
result, stripped = strip_line_number_prefix(single)
chk(not stripped, "A7: single numbered line not stripped")

# A8: large starting number not stripped
large = "10. int a;\n11. int b;\n12. int c;\n"
result, stripped = strip_line_number_prefix(large)
chk(not stripped, "A8: large starting number not stripped")

# A9: buggy C with dot-prefixed lines strips correctly
buggy_numbered = "\n".join(
    f"{i}. {ln}" for i, ln in enumerate(BUGGY_C.splitlines(), 1)
) + "\n"
result, stripped = strip_line_number_prefix(buggy_numbered)
chk(stripped, "A9: numbered buggy C detected and stripped")
chk(result.strip() == BUGGY_C.strip(), "A9: stripped content equals raw buggy C")

# A10: blank lines inside numbered snippet are preserved
blank_mid = "1. int x;\n2. \n3. int y;\n"
result, stripped = strip_line_number_prefix(blank_mid)
chk(stripped, "A10: numbered with blank middle line stripped")
lines = result.splitlines()
chk(lines[0] == "int x;", "A10: line 1 correct")
chk(lines[1].strip() == "", "A10: blank line preserved")
chk(lines[2] == "int y;", "A10: line 3 correct")

# ── SECTION B: Compiler availability ─────────────────────────────────────────
print("\n=== B: Compiler availability ===")
_, compiler_available = _run_compiler_check(CLEAN_C, "clean.c")
print(f"  GCC/Clang available: {compiler_available}")

# ── SECTION C: Buggy C analysis ───────────────────────────────────────────────
print("\n=== C: Buggy C analysis (student_marks_check.c) ===")
result_buggy = analyze(BUGGY_C, "student_marks_check.c")
findings = result_buggy["findings"]

print(f"  Compiler available: {result_buggy.get('compiler_available')}")
print(f"  Total findings: {len(findings)}")
print(f"  bugs_found: {result_buggy['bugs_found']}")
for f in findings:
    print(f"  [{f['severity']:8}] line {f['line_number']:3d}  {f['bug_type']:25s}  {f['message'][:70]}")

# C1: at least one finding (something was detected)
chk(len(findings) > 0, "C1: at least one finding on buggy code")

# C2: status is Bug Found (bugs_found > 0)
chk(result_buggy["bugs_found"] > 0, "C2: bugs_found > 0")

# C3: missing semicolons detected (line 4 and/or line 13)
semicolon_findings = [
    f for f in findings
    if ("semicolon" in f.get("message", "").lower()
        or "expected ';'" in f.get("message", "").lower()
        or "syntax" in f.get("bug_type", "").lower())
    and f.get("severity") in ("High", "Medium")
]
chk(len(semicolon_findings) >= 1, "C3: at least one missing-semicolon / syntax error found")

# C4: a finding exists near line 4 (int marks — missing semicolon)
line4_findings = [f for f in findings if f.get("line_number") in (4, 5)]
chk(len(line4_findings) >= 1, "C4: finding near line 4 (missing semicolon after 'int marks')")

if compiler_available:
    # C5: scanf missing & detected (compiler warning)
    scanf_findings = [
        f for f in findings
        if ("format" in f.get("message", "").lower()
            and ("int *" in f.get("message", "") or "argument" in f.get("message", "").lower()))
        or ("scanf" in f.get("message", "").lower())
        or ("pointer" in f.get("bug_type", "").lower()
            and f.get("line_number") == 6)
        or ("type" in f.get("bug_type", "").lower()
            and f.get("line_number") == 6)
    ]
    print(f"  scanf findings: {len(scanf_findings)}")
    # Compiler may express this differently; check for a finding on line 6
    line6 = [f for f in findings if f.get("line_number") == 6]
    chk(
        len(scanf_findings) >= 1 or len(line6) >= 1,
        "C5: scanf missing-& issue flagged (line 6 or format warning)"
    )

    # C6: dangling else / stray semicolon detected
    else_findings = [
        f for f in findings
        if ("else" in f.get("message", "").lower()
            or "empty body" in f.get("message", "").lower()
            or "has no effect" in f.get("message", "").lower()
            or "dangling" in f.get("message", "").lower())
    ]
    chk(len(else_findings) >= 1, "C6: dangling-else / stray-semicolon issue flagged")
else:
    print("  Skipping C5/C6: compiler not available")

# ── SECTION D: Clean C analysis ───────────────────────────────────────────────
print("\n=== D: Clean C analysis ===")
result_clean = analyze(CLEAN_C, "clean.c")
print(f"  Total findings: {len(result_clean['findings'])}")
print(f"  bugs_found: {result_clean['bugs_found']}")
for f in result_clean["findings"]:
    print(f"  [{f['severity']:8}] line {f['line_number']:3d}  {f['message'][:70]}")

# D1: no compiler errors on clean code
compiler_errors = [
    f for f in result_clean["findings"]
    if f.get("severity") == "High" and f.get("source") == "compiler"
]
chk(len(compiler_errors) == 0, "D1: clean code — no High-severity compiler errors")

# D2: bugs_found is 0 for clean code
chk(result_clean["bugs_found"] == 0, "D2: clean code — bugs_found == 0")

# ── SECTION E: Numbered code variant (variation B from spec) ──────────────────
print("\n=== E: Numbered buggy code (variation B) ===")
buggy_dot = "\n".join(
    f"{i}. {ln}" for i, ln in enumerate(BUGGY_C.splitlines(), 1)
) + "\n"
clean_stripped, was_stripped = strip_line_number_prefix(buggy_dot)
result_stripped = analyze(clean_stripped, "student_marks_check.c")
chk(was_stripped, "E1: numbered variant was stripped before analysis")
chk(result_stripped["bugs_found"] > 0, "E2: stripped numbered variant still finds bugs")
chk(
    result_stripped["bugs_found"] == result_buggy["bugs_found"],
    "E3: bug count identical whether code has numbers or not"
)

# ── SECTION F: Multiple independent defects ───────────────────────────────────
print("\n=== F: Multiple independent defects ===")
multi = """\
#include <stdio.h>
int main() {
    int x = 10 / 0;
    char buf[10];
    gets(buf);
    strcpy(buf, "hello world");
    return 0;
}
"""
result_multi = analyze(multi, "multi.c")
print(f"  findings: {len(result_multi['findings'])}")
for f in result_multi["findings"]:
    print(f"  [{f['severity']:8}] line {f['line_number']:3d}  {f['message'][:70]}")
chk(result_multi["bugs_found"] >= 2, "F1: multiple defect program finds ≥ 2 bugs")
chk(any(f.get("line_number") == 5 for f in result_multi["findings"]),
    "F2: gets() detected at line 5")
chk(any(f.get("line_number") == 6 for f in result_multi["findings"]),
    "F3: strcpy() detected at line 6")

# ── SECTION G: Syntax checks ──────────────────────────────────────────────────
print("\n=== G: File syntax ===")
for rel in ['analyzers/c_analyzer.py', 'utils/validators.py']:
    p = os.path.join(ROOT, rel.replace('/', os.sep))
    with open(p, encoding='utf-8') as fh:
        src = fh.read()
    try:
        ast.parse(src)
        chk(True, f"G: syntax clean: {rel}")
    except SyntaxError as e:
        chk(False, f"G: syntax error in {rel}: {e}")

# ── Summary ───────────────────────────────────────────────────────────────────
print(f"\nResults: {passed} PASS, {failed} FAIL")
print("ALL CHECKS PASSED" if ok else "SOME CHECKS FAILED")
sys.exit(0 if ok else 1)
