# analyzers/logical_bugs.py
#
# Logical bug detection: context-aware arithmetic pattern analysis.
#
# Detects cases where a variable's semantic role (inferred from its name)
# is inconsistent with the arithmetic operator applied to it.
#
# Design principles:
#   - Never flag a line unless name evidence AND operator evidence both
#     independently point to the same conclusion (two-signal requirement).
#   - Works on masked code so string contents and comments never trigger rules.
#   - Each pattern category is independent; a failure in one never hides others.
#   - False-positive rate is kept low by requiring strong name signals and by
#     ignoring expressions where the sign is ambiguous.

import re
from analyzers.common import mask_code, line_of

# ---------------------------------------------------------------------------
# Semantic name groups
#
# A variable is a member of a group when its lowercase name contains ANY of the
# listed substrings.  Groups are intentionally small and unambiguous.
# ---------------------------------------------------------------------------

# Quantities that must be ADDED to a salary/total (additive components)
_INCOME_TOKENS   = {"hra", "da", "allowance", "bonus", "incentive", "overtime",
                    "commission", "stipend", "increment", "raise", "reward",
                    "subsidy", "perk", "gratuity", "arrear", "increment",
                    "extra", "benefit"}

# Quantities that must be SUBTRACTED from a salary/total (deductive components)
_DEDUCT_TOKENS   = {"tax", "deduction", "pf", "providentfund", "esi", "tds",
                    "fine", "penalty", "loan", "advance", "recovery",
                    "insurance", "contribution", "cut", "deduct", "withhold"}

# Base/accumulator names that are the assignment target in salary expressions
_BASE_TOKENS     = {"salary", "pay", "wage", "earnings", "income", "ctc",
                    "remuneration", "compensation", "gross", "net", "total",
                    "package", "emolument"}

# Score/mark accumulator names
_SCORE_TOKENS    = {"total", "sum", "score", "marks", "grade", "result",
                    "points", "aggregate", "tally", "count"}

# Individual mark/score component names
_MARK_TOKENS     = {"mark", "score", "point", "grade", "obtained", "secured",
                    "subject", "math", "science", "english", "hindi", "physics",
                    "chemistry", "biology", "history", "geography", "language"}

# Variables whose value should always be positive in ordinary business logic
_POSITIVE_DOMAIN = _INCOME_TOKENS | _DEDUCT_TOKENS | _MARK_TOKENS | _BASE_TOKENS

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _lc(name: str) -> str:
    """Lowercase, strip common prefixes (m_, g_, s_, p_) and Hungarian notation."""
    n = name.lower()
    for pfx in ("m_", "g_", "s_", "p_", "my", "the", "a_", "l_"):
        if n.startswith(pfx):
            n = n[len(pfx):]
    return n


def _in_group(name: str, tokens: set) -> bool:
    lc = _lc(name)
    return any(tok in lc for tok in tokens)


def _is_income(name: str) -> bool:
    return _in_group(name, _INCOME_TOKENS)

def _is_deduction(name: str) -> bool:
    return _in_group(name, _DEDUCT_TOKENS)

def _is_base(name: str) -> bool:
    return _in_group(name, _BASE_TOKENS)

def _is_mark(name: str) -> bool:
    return _in_group(name, _MARK_TOKENS)

def _is_score_base(name: str) -> bool:
    return _in_group(name, _SCORE_TOKENS)


# ---------------------------------------------------------------------------
# Arithmetic expression parser
#
# Parses a right-hand side expression into a list of (sign, variable_name)
# tuples, where sign is +1 or -1.  Only handles top-level additions and
# subtractions (not inside parentheses that nest deeper than 1 level).
# ---------------------------------------------------------------------------

_VAR_RE = re.compile(r"[A-Za-z_$][\w$]*")


def _parse_terms(expr: str) -> list[tuple[int, str]]:
    """
    Return [(+1, 'hra'), (-1, 'bonus'), ...] for top-level sum/difference terms.
    Only variable names (no literals, no function calls with args).
    """
    terms = []
    sign = +1
    i = 0
    depth = 0
    cur_start = 0
    tokens = []     # (sign, raw_fragment)

    # Tokenise at top-level + and -
    while i < len(expr):
        c = expr[i]
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif depth == 0 and c in "+-":
            tokens.append((sign, expr[cur_start:i].strip()))
            sign = -1 if c == "-" else +1
            cur_start = i + 1
        i += 1
    tokens.append((sign, expr[cur_start:].strip()))

    for s, frag in tokens:
        if not frag:
            continue
        # Skip numeric literals and negated literals
        if re.fullmatch(r"-?\s*\d[\w.]*", frag):
            continue
        # Skip function calls (they contain parentheses)
        if "(" in frag:
            continue
        # Skip compound expressions with * or /
        if re.search(r"[*/]", frag):
            continue
        # Must be a plain variable name (possibly with a cast or ++ prefix)
        m = _VAR_RE.search(frag)
        if m:
            terms.append((s, m.group(0)))
    return terms


# ---------------------------------------------------------------------------
# Rule 1 — Salary calculation logical error
#
# Pattern: a variable known to be an income component (hra, da, bonus, …)
# appears with a minus sign in an assignment whose target looks like a salary.
# ---------------------------------------------------------------------------

_ASSIGN_RE = re.compile(
    r"(?m)^\s*"
    r"(?:(?:int|long|double|float|var|auto|let|const|def\s+)?\s*)?"  # optional type or keyword
    r"(?P<lhs>[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)?)"             # target
    r"\s*(?:[-+*/])?=\s*"                                             # assignment op (not ==)
    r"(?!=)"
    r"(?P<rhs>[^\n;{]+)"                                              # right-hand side
)


def find_salary_calculation_errors(code: str, language: str) -> list[dict]:
    """
    Detect income components subtracted instead of added in salary expressions,
    and deduction components added instead of subtracted.
    """
    masked = mask_code(code, language)
    findings = []

    for m in _ASSIGN_RE.finditer(masked):
        lhs = m.group("lhs").split(".")[-1]   # strip object prefix
        rhs = m.group("rhs")

        # LHS must look like a salary/pay accumulator
        if not _is_base(lhs):
            continue

        terms = _parse_terms(rhs)
        if len(terms) < 2:
            continue

        line = line_of(masked, m.start())
        rhs_vars = {t[1] for t in terms}

        # Confirm at least one of the operands itself looks salary-related
        # (avoids flagging completely generic arithmetic like a - b)
        has_salary_ctx = any(_is_income(v) or _is_deduction(v) or _is_base(v)
                             for v in rhs_vars)
        if not has_salary_ctx:
            continue

        for sign, var in terms:
            if sign == -1 and _is_income(var):
                findings.append({
                    "bug_type":         "Logical Error",
                    "severity":         "High",
                    "line_number":      line,
                    "message":          f"Income component '{var}' is subtracted from '{lhs}' "
                                        f"— it should be added.",
                    "description":      f"'{var}' appears to be an income/allowance component "
                                        f"(e.g. HRA, DA, bonus) but is subtracted in the "
                                        f"calculation of '{lhs}'.  This reduces the total "
                                        f"instead of increasing it.",
                    "source":           "static",
                    "certainty":        "potential",
                    "root_cause":       "Incorrect arithmetic operator: '-' used where '+' was intended.",
                    "detection_method": "semantic-pattern",
                    "fix_hint":         f"Change '-{var}' to '+{var}' in the '{lhs}' formula.",
                    "original_code":    code.splitlines()[line - 1].strip() if line <= len(code.splitlines()) else "",
                    "fixed_code":       _suggest_sign_fix(
                                            code.splitlines()[line - 1] if line <= len(code.splitlines()) else "",
                                            var, "-", "+"),
                })
            elif sign == +1 and _is_deduction(var):
                findings.append({
                    "bug_type":         "Logical Error",
                    "severity":         "High",
                    "line_number":      line,
                    "message":          f"Deduction component '{var}' is added to '{lhs}' "
                                        f"— it should be subtracted.",
                    "description":      f"'{var}' appears to be a deduction (e.g. tax, PF, fine) "
                                        f"but is added in the calculation of '{lhs}'.  This "
                                        f"increases the total instead of decreasing it.",
                    "source":           "static",
                    "certainty":        "potential",
                    "root_cause":       "Incorrect arithmetic operator: '+' used where '-' was intended.",
                    "detection_method": "semantic-pattern",
                    "fix_hint":         f"Change '+{var}' to '-{var}' in the '{lhs}' formula.",
                    "original_code":    code.splitlines()[line - 1].strip() if line <= len(code.splitlines()) else "",
                    "fixed_code":       _suggest_sign_fix(
                                            code.splitlines()[line - 1] if line <= len(code.splitlines()) else "",
                                            var, "+", "-"),
                })
    return findings


# ---------------------------------------------------------------------------
# Rule 2 — Score/marks calculation logical error
#
# Pattern: a variable that looks like a subject score appears with a minus
# sign in a sum/total/marks assignment.
# ---------------------------------------------------------------------------

def find_marks_calculation_errors(code: str, language: str) -> list[dict]:
    """
    Detect subject scores subtracted instead of added in a total-marks formula.
    """
    masked = mask_code(code, language)
    findings = []

    for m in _ASSIGN_RE.finditer(masked):
        lhs = m.group("lhs").split(".")[-1]
        rhs = m.group("rhs")

        # LHS must look like a score accumulator
        if not _is_score_base(lhs):
            continue

        terms = _parse_terms(rhs)
        if len(terms) < 2:
            continue

        line = line_of(masked, m.start())
        rhs_vars = {t[1] for t in terms}

        # Confirm at least one operand looks like a score/mark
        has_mark_ctx = any(_is_mark(v) for v in rhs_vars)
        if not has_mark_ctx:
            continue

        for sign, var in terms:
            if sign == -1 and _is_mark(var):
                findings.append({
                    "bug_type":         "Logical Error",
                    "severity":         "High",
                    "line_number":      line,
                    "message":          f"Score variable '{var}' is subtracted from '{lhs}' "
                                        f"— it should be added.",
                    "description":      f"'{var}' appears to be a subject score or marks variable "
                                        f"but is subtracted in the total '{lhs}' calculation.  "
                                        f"This reduces the total instead of contributing to it.",
                    "source":           "static",
                    "certainty":        "potential",
                    "root_cause":       "Incorrect arithmetic operator: '-' used where '+' was intended.",
                    "detection_method": "semantic-pattern",
                    "fix_hint":         f"Change '-{var}' to '+{var}' in the '{lhs}' formula.",
                    "original_code":    code.splitlines()[line - 1].strip() if line <= len(code.splitlines()) else "",
                    "fixed_code":       _suggest_sign_fix(
                                            code.splitlines()[line - 1] if line <= len(code.splitlines()) else "",
                                            var, "-", "+"),
                })
    return findings


# ---------------------------------------------------------------------------
# Rule 3 — Negated positive-domain variable
#
# Pattern: a variable known to represent a quantity that must always be
# positive (scores, marks, bonuses) is directly negated or used as -var in
# an expression context (not inside a subtraction from an accumulator,
# which is handled above).
# ---------------------------------------------------------------------------

_NEGATION_RE = re.compile(
    r"(?<![A-Za-z0-9_$=!<>+\-*/%&|^(,])"   # not preceded by an operator or identifier
    r"-\s*(?P<var>[A-Za-z_$][\w$]*)"        # leading minus
    r"(?![\w$=])"                            # not followed by identifier chars or =
)


def find_negated_positive_vars(code: str, language: str) -> list[dict]:
    """
    Detect negation of variables that should always be positive
    (bonus, marks, etc.) in contexts outside of plain subtraction from an
    accumulator (which is covered by rules 1 and 2).
    """
    masked = mask_code(code, language)
    findings = []

    for m in _NEGATION_RE.finditer(masked):
        var = m.group("var")
        if not (_is_income(var) or _is_mark(var)):
            continue

        # Only flag in assignment RHS or return/print argument contexts
        line_start = masked.rfind("\n", 0, m.start()) + 1
        line_text  = masked[line_start:masked.find("\n", m.start())]

        # Skip if this is simply part of a += / -= expression
        if re.search(r"[+\-]={1}", line_text[:m.start() - line_start]):
            continue

        # Skip if already covered by Rule 1 or 2 (accumulator assignment on same line)
        lhs_m = re.match(r"\s*(?:\w+\s+)?(\w+)\s*(?:[-+*/])?=\s*(?!=)", line_text)
        if lhs_m and (_is_base(lhs_m.group(1)) or _is_score_base(lhs_m.group(1))):
            continue   # covered by Rule 1 / 2

        line = line_of(masked, m.start())
        raw_line = code.splitlines()[line - 1].strip() if line <= len(code.splitlines()) else ""
        findings.append({
            "bug_type":         "Logical Error",
            "severity":         "Medium",
            "line_number":      line,
            "message":          f"'{var}' is negated but should always be positive in this context.",
            "description":      f"'{var}' represents a quantity (bonus, mark, allowance, etc.) "
                                f"that is typically non-negative.  Applying a unary minus "
                                f"here may indicate a sign error.",
            "source":           "static",
            "certainty":        "potential",
            "root_cause":       "Unexpected unary minus applied to a non-negative quantity.",
            "detection_method": "semantic-pattern",
            "fix_hint":         f"Check whether '-{var}' should be '+{var}'.",
            "original_code":    raw_line,
            "fixed_code":       "",
        })
    return findings


# ---------------------------------------------------------------------------
# Rule 4 — Wrong accumulation operator (+=  vs  -=)
#
# Pattern: compound assignment -= on an income variable, or +=  on a deduction.
# ---------------------------------------------------------------------------

_COMPOUND_RE = re.compile(
    r"(?P<lhs>[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)?)"
    r"\s*(?P<op>[+\-])=\s*"
    r"(?P<rhs>[A-Za-z_$][\w$]*)"
)


def find_compound_assignment_errors(code: str, language: str) -> list[dict]:
    """
    Detect -= totalSalary -= bonus  (income deducted instead of accumulated)
    and     += totalSalary += tax   (deduction added instead of subtracted).
    """
    masked = mask_code(code, language)
    findings = []

    for m in _COMPOUND_RE.finditer(masked):
        lhs = m.group("lhs").split(".")[-1]
        op  = m.group("op")
        rhs = m.group("rhs")

        if not _is_base(lhs):
            continue

        line = line_of(masked, m.start())
        raw  = code.splitlines()[line - 1].strip() if line <= len(code.splitlines()) else ""

        if op == "-" and _is_income(rhs):
            findings.append({
                "bug_type":         "Logical Error",
                "severity":         "High",
                "line_number":      line,
                "message":          f"Income component '{rhs}' is subtracted from '{lhs}' "
                                    f"with '-=' — it should use '+='.",
                "description":      f"'{rhs}' is an income/allowance component but is being "
                                    f"deducted from '{lhs}' using '-='.  This reduces the total.",
                "source":           "static",
                "certainty":        "potential",
                "root_cause":       "Incorrect compound assignment: '-=' used where '+=' was intended.",
                "detection_method": "semantic-pattern",
                "fix_hint":         f"Change '{lhs} -= {rhs}' to '{lhs} += {rhs}'.",
                "original_code":    raw,
                "fixed_code":       raw.replace(f"-= {rhs}", f"+= {rhs}", 1),
            })
        elif op == "+" and _is_deduction(rhs):
            findings.append({
                "bug_type":         "Logical Error",
                "severity":         "High",
                "line_number":      line,
                "message":          f"Deduction '{rhs}' is added to '{lhs}' "
                                    f"with '+=' — it should use '-='.",
                "description":      f"'{rhs}' is a deduction component but is being "
                                    f"added to '{lhs}' using '+='.  This inflates the total.",
                "source":           "static",
                "certainty":        "potential",
                "root_cause":       "Incorrect compound assignment: '+=' used where '-=' was intended.",
                "detection_method": "semantic-pattern",
                "fix_hint":         f"Change '{lhs} += {rhs}' to '{lhs} -= {rhs}'.",
                "original_code":    raw,
                "fixed_code":       raw.replace(f"+= {rhs}", f"-= {rhs}", 1),
            })
    return findings


# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------

def _suggest_sign_fix(raw_line: str, var_name: str, old_sign: str, new_sign: str) -> str:
    """
    Replace the first occurrence of `old_sign + var_name` (with optional
    spaces) with `new_sign + var_name` in raw_line.
    Returns the stripped replacement, or '' if no match.
    """
    pattern = re.compile(
        rf"(?<![A-Za-z0-9_$]){re.escape(old_sign)}\s*{re.escape(var_name)}(?![A-Za-z0-9_$])"
    )
    new_line = pattern.sub(f"{new_sign} {var_name}", raw_line, count=1)
    return new_line.strip() if new_line != raw_line else ""


# ---------------------------------------------------------------------------
# Public entry point — called from shared_checks in defect_patterns.py
# ---------------------------------------------------------------------------

def find_logical_arithmetic_bugs(code: str, language: str) -> list[dict]:
    """
    Run all arithmetic-semantic rules.  Each rule is independent; a failure
    in one never suppresses results from the others.
    """
    from utils.logger import get_logger
    log = get_logger("analyzer.logical_bugs")
    out = []
    for check in (find_salary_calculation_errors,
                  find_marks_calculation_errors,
                  find_compound_assignment_errors,
                  find_negated_positive_vars):
        try:
            out += check(code, language)
        except Exception as e:
            log.error(f"{check.__name__} ({language}): {e}")
    return out
