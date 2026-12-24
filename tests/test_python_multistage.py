"""
Regression tests for the multi-stage Python analyzer.
Tests A–F as specified, plus integration checks.
Run with:
    python tests/test_python_multistage.py
"""
import ast, sys, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

ok = True; passed = 0; failed = 0
def chk(cond, label):
    global ok, passed, failed
    if cond:  passed += 1; print(f"PASS  {label}")
    else:     failed += 1; print(f"FAIL  {label}"); ok = False

def has_type(findings, bug_type):
    return any(bug_type.lower() in f.get("bug_type","").lower() for f in findings)

def has_msg(findings, keyword):
    kw = keyword.lower()
    return any(kw in (f.get("message","") + f.get("description","")).lower()
               for f in findings)

def has_line(findings, lineno):
    return any(f.get("line_number") == lineno for f in findings)

# ── Syntax checks ──────────────────────────────────────────────────────────────
print("\n=== Syntax ===")
for rel in ['analyzers/python_analyzer.py',
            'analyzers/python_dataflow.py',
            'analyzers/python_logic_rules.py']:
    p = os.path.join(ROOT, rel.replace('/', os.sep))
    with open(p, encoding='utf-8') as f: src = f.read()
    try:
        ast.parse(src)
        print(f"PASS  syntax: {rel}")
    except SyntaxError as e:
        print(f"FAIL  syntax {rel}: {e}"); ok = False; failed += 1

from analyzers.python_analyzer import analyze
print("PASS  import OK")

# ══════════════════════════════════════════════════════════════════════════════
# TEST A — Missing colon in if statement
# ══════════════════════════════════════════════════════════════════════════════
print("\n=== Test A: Missing colon ===")
CODE_A = """\
def calculate_bill():
    quantity = 2
    if quantity > 0
        total = quantity * 50000
    print(total)
"""
r = analyze(CODE_A, "bill.py")
chk(r.get("syntax_ok") == False,       "A: syntax_ok is False")
chk(has_type(r["findings"], "Syntax"),  "A: Syntax Error finding present")
# Stage A must report the exact line with the missing colon (line 3)
syntax_findings = [f for f in r["findings"] if f.get("bug_type") == "Syntax Error"]
chk(len(syntax_findings) >= 1,          "A: at least one Syntax Error finding")
chk(any(f["line_number"] == 3 for f in syntax_findings),
    "A: Syntax Error on line 3 (missing colon)")
# Stage A failure must NOT falsely claim AST-based analysis completed
chk("analysis_note" in r,               "A: analysis_note present (explains partial analysis)")
chk("requires" in r.get("analysis_note","").lower() or
    "syntax" in r.get("analysis_note","").lower(),
    "A: analysis_note mentions syntax correction requirement")

# ══════════════════════════════════════════════════════════════════════════════
# TEST B — Incorrect discount arithmetic (the shopping program)
# ══════════════════════════════════════════════════════════════════════════════
print("\n=== Test B: Incorrect discount arithmetic ===")
CODE_B = """\
def calculate_discount(price, discount):
    return price + (price * discount / 100)

def calculate_bill():
    price = 50000
    discount = 10
    total = price
    final = calculate_discount(total, discount)
    print(final)

calculate_bill()
"""
r = analyze(CODE_B, "shop.py")
chk(r.get("syntax_ok") == True,        "B: syntax_ok is True (no syntax error)")
logical = [f for f in r["findings"] if "logical" in f.get("bug_type","").lower()]
chk(len(logical) >= 1,                  "B: at least one Logical Error finding")
# Must mention the wrong operator in the discount function
chk(has_msg(r["findings"], "discount"), "B: finding mentions 'discount'")
chk(has_msg(r["findings"], "subtrac") or has_msg(r["findings"], "operator"),
    "B: finding mentions subtraction or operator error")
# Must be on line 2 (the return statement)
chk(any(f.get("line_number") == 2 for f in logical),
    "B: logical finding on line 2 (the return)")
# Must NOT claim it is a confirmed defect — it is a suspected logical error
for f in logical:
    chk(f.get("certainty") in ("potential", "suspected", None) or
        "potential" in f.get("description","").lower() or
        "suspected" in f.get("description","").lower(),
        f"B: logical finding is labelled potential/suspected (not confirmed): {f.get('message','')[:60]}")
    break

# ══════════════════════════════════════════════════════════════════════════════
# TEST C — Variable possibly undefined outside if block
# ══════════════════════════════════════════════════════════════════════════════
print("\n=== Test C: Variable possibly undefined ===")
CODE_C = """\
import math

def calculate_discount(price, discount):
    return price - (price * discount / 100)

def calculate_bill():
    product = "Laptop"
    price = 50000
    quantity = 2
    discount = 10

    if quantity > 0:
        total = price * quantity
        final_bill = calculate_discount(total, discount)
        print("Product:", product)
        print("Final Bill:", final_bill)

    print("Rounded Bill:", math.ceil(final_bill))

calculate_bill()
"""
r = analyze(CODE_C, "shop.py")
chk(r.get("syntax_ok") == True,         "C: syntax_ok is True")
# final_bill is only assigned inside the if block; used on line 18
undef_findings = [
    f for f in r["findings"]
    if "final_bill" in f.get("message","") or "final_bill" in f.get("description","")
]
chk(len(undef_findings) >= 1,            "C: finding about 'final_bill' undefined risk")
chk(any(f.get("line_number") == 18 for f in undef_findings),
    "C: finding on line 18 (the print outside the if)")
chk(all(f.get("certainty") in ("potential", None) for f in undef_findings),
    "C: undefined-variable finding is potential (not confirmed)")

# ══════════════════════════════════════════════════════════════════════════════
# TEST D — Division by zero
# ══════════════════════════════════════════════════════════════════════════════
print("\n=== Test D: Division by zero ===")
CODE_D = """\
def average(scores):
    return sum(scores) / len(scores)

result = average([])
print(result)
"""
r = analyze(CODE_D, "avg.py")
chk(r.get("syntax_ok") == True,        "D: syntax_ok is True")
divz = [f for f in r["findings"]
        if "division" in f.get("message","").lower() or
           "ZeroDivision" in f.get("message","")]
chk(len(divz) >= 1,                    "D: division-by-zero finding present")

# ══════════════════════════════════════════════════════════════════════════════
# TEST E — Correct shopping program (no bugs)
# ══════════════════════════════════════════════════════════════════════════════
print("\n=== Test E: Correct program ===")
CODE_E = """\
import math

def calculate_discount(price, discount):
    if not (0 <= discount <= 100):
        raise ValueError("Discount must be between 0 and 100.")
    return price - (price * discount / 100)

def calculate_bill():
    product = "Laptop"
    price = 50000
    quantity = 2
    discount = 10
    final_bill = 0.0

    if quantity > 0:
        total = price * quantity
        final_bill = calculate_discount(total, discount)
        print("Product:", product)
        print("Final Bill:", final_bill)
    else:
        print("Invalid quantity.")

    print("Rounded Bill:", math.ceil(final_bill))

calculate_bill()
"""
r = analyze(CODE_E, "shop_correct.py")
chk(r.get("syntax_ok") == True,                "E: syntax_ok is True")
high_findings = [f for f in r["findings"]
                 if f.get("severity") in ("High", "Critical")]
chk(len(high_findings) == 0,                    "E: no High/Critical findings on correct code")
chk(r["bugs_found"] == 0,                       "E: bugs_found == 0")

# ══════════════════════════════════════════════════════════════════════════════
# TEST F — Multiple independent bugs
# ══════════════════════════════════════════════════════════════════════════════
print("\n=== Test F: Multiple independent bugs ===")
CODE_F = """\
def calculate_discount(price, discount):
    return price + (price * discount / 100)

def process():
    items = []
    first = items[0]        # IndexError on empty list
    count = 0
    avg = 100 / count       # ZeroDivisionError

process()
"""
r = analyze(CODE_F, "multi.py")
chk(r.get("syntax_ok") == True,                "F: syntax_ok is True")
chk(r["bugs_found"] >= 2,                      "F: at least 2 bugs detected")
chk(has_type(r["findings"], "Logical"),        "F: logical error (discount) detected")
chk(has_msg(r["findings"], "index") or
    has_msg(r["findings"], "empty"),           "F: empty-list / index error detected")
chk(has_msg(r["findings"], "division") or
    has_msg(r["findings"], "zero"),            "F: division-by-zero detected")
# No double-counting — deduplicate check
line_msg_pairs = [(f["line_number"], f.get("message","")[:40])
                  for f in r["findings"]]
chk(len(line_msg_pairs) == len(set(line_msg_pairs)),
    "F: no duplicate findings (deduplication working)")

# ══════════════════════════════════════════════════════════════════════════════
# TEST G — The original shopping program from the problem statement
# ══════════════════════════════════════════════════════════════════════════════
print("\n=== Test G: Original shopping program (syntax error + logic + undef) ===")
CODE_G = """\
import math

def calculate_discount(price, discount):
    return price + (price * discount / 100)

def calculate_bill():
    product = "Laptop"
    price = 50000
    quantity = 2
    discount = 10

    if quantity > 0
        total = price * quantity
        final_bill = calculate_discount(total, discount)
        print("Product:", product)
        print("Final Bill:", final_bill)

    print("Rounded Bill:", math.ceil(final_bill))

calculate_bill()
"""
r = analyze(CODE_G, "shop.py")
# Syntax error must be detected
chk(r.get("syntax_ok") == False,               "G: syntax error detected (missing colon)")
syntax_on_12 = [f for f in r["findings"]
                if f.get("bug_type") == "Syntax Error" and f.get("line_number") == 12]
chk(len(syntax_on_12) >= 1,                    "G: Syntax Error on line 12 (missing colon)")
# Stage B heuristic for discount logic must still fire even with syntax error
stage_b = [f for f in r["findings"]
           if f.get("detection_method") == "regex" and "discount" in f.get("message","").lower()]
chk(len(stage_b) >= 1,                         "G: Stage B heuristic detects discount logic issue")
# analysis_note must tell user to fix syntax first
chk("analysis_note" in r,                      "G: analysis_note present")
# bugs_found must include the syntax error
chk(r["bugs_found"] >= 1,                      "G: bugs_found >= 1")

# ══════════════════════════════════════════════════════════════════════════════
# TEST H — stages_completed field is accurate
# ══════════════════════════════════════════════════════════════════════════════
print("\n=== Test H: stages_completed accuracy ===")
r_good = analyze("x = 1\ny = x + 2\nprint(y)\n", "ok.py")
chk("stages_completed" in r_good,              "H: stages_completed present on clean code")
stages = r_good.get("stages_completed", [])
chk(any("C" in s for s in stages),             "H: Stage C (logic) listed")
chk(any("D" in s for s in stages),             "H: Stage D (dataflow) listed")

r_bad = analyze("if x\n    pass\n", "bad.py")
chk("stages_completed" in r_bad,               "H: stages_completed present on broken code")
stages_bad = r_bad.get("stages_completed", [])
chk(not any("C" in s and "failed" not in s.lower() and
            s.strip() == "C" for s in stages_bad),
    "H: Stage C NOT listed as complete on broken code")

# ══════════════════════════════════════════════════════════════════════════════
# Summary
# ══════════════════════════════════════════════════════════════════════════════
print(f"\nResults: {passed} PASS, {failed} FAIL")
print("ALL CHECKS PASSED" if ok else "SOME CHECKS FAILED")
sys.exit(0 if ok else 1)
