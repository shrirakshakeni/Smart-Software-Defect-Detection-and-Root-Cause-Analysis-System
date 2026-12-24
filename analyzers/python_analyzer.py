# analyzers/python_analyzer.py
#
# Multi-stage Python static analysis.
#
# Stage A — syntax check via ast.parse()
# Stage B — regex-based safe secondary analysis when Stage A fails
# Stage C — semantic/logical rules (discount logic, etc.)  python_logic_rules.py
# Stage D — AST data-flow: div-by-zero, None deref, conditional assignments
# CP      — constant-propagation div-by-zero                defect_patterns.py
#
# Design rules:
#   - Stage A failure does NOT stop Stages B, CP, or partial structural checks.
#   - Stages C and D run only when the AST is available (syntax-clean code).
#   - Every finding carries a 'detection_method' and 'certainty' field.
#   - No finding is fabricated; every one has explicit AST/regex evidence.
#   - Findings from different stages are merged and deduplicated.

import ast
import re
import sys
import os
import warnings

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from analyzers.common import count_bugs, dedupe
from utils.logger import get_logger

log = get_logger("analyzer.python")


# ── Public entry point ────────────────────────────────────────────────────────

def analyze(code: str, filename: str = "code.py") -> dict:
    findings:  list[dict] = []
    metrics:   dict       = {}
    functions: list       = []
    classes:   list       = []
    syntax_ok: bool       = False

    # ════════════════════════════════════════════════════════════════════════
    # Stage A — Syntax check
    # ════════════════════════════════════════════════════════════════════════
    tree = None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(code, filename=filename)
            # compile() never runs the code; it also catches errors ast.parse()
            # accepts, such as 'return' outside a function.
            compile(tree, filename, "exec")
        syntax_ok = True
    except (SyntaxError, ValueError, RecursionError) as e:
        if not isinstance(e, SyntaxError):
            e = SyntaxError(str(e) or "source code could not be parsed")
        findings.append({
            "bug_type":         "Syntax Error",
            "severity":         "High",
            "line_number":      e.lineno or 0,
            "message":          str(e.msg),
            "description":      (
                f"Python syntax error at line {e.lineno}: {e.msg}. "
                "Correct this error before full AST-based analysis can run."
            ),
            "source":           "static",
            "certainty":        "confirmed",
            "detection_method": "ast",
            "exception_name":   "SyntaxError",
            "root_cause":       f"Invalid Python syntax: {e.msg}",
            "fix_hint":         _syntax_fix_hint(e),
        })
        # Minimal metrics even on broken code
        lines = code.splitlines()
        metrics = {
            "loc":           len(lines),
            "cyclomatic":    "N/A",
            "halstead_volume": "N/A",
            "nesting_depth": "N/A",
            "fan_out":       "N/A",
        }

    # ════════════════════════════════════════════════════════════════════════
    # Stage B — Safe secondary analysis (runs regardless of syntax errors)
    # ════════════════════════════════════════════════════════════════════════
    stage_b = _stage_b_safe_checks(code)
    # Only add Stage B findings that are NOT on the same line as a Stage A error
    # (to avoid double-reporting a cascade from the same syntax problem)
    syntax_lines = {f["line_number"] for f in findings if f["bug_type"] == "Syntax Error"}
    for f in stage_b:
        if not syntax_ok and f["line_number"] not in syntax_lines:
            findings.append(f)

    # Constant-propagation div-by-zero is a text-level fallback. When the AST is
    # available, Stage D does the same job with full control-flow knowledge.
    if not syntax_ok:
        try:
            from analyzers.defect_patterns import find_division_by_zero
            findings += find_division_by_zero(code, "Python")
        except Exception as e:
            log.warning(f"Constant propagation failed: {e}")

    if not syntax_ok:
        # Return early — Stages C and D require a valid AST
        metrics = metrics or _extract_metrics_safe(code)
        result  = _build_result(findings, metrics, functions, classes, code, "Syntax Error")
        result["syntax_ok"]           = False
        result["stages_completed"]    = ["A (failed)", "B", "CP (partial)"]
        result["analysis_note"]       = (
            "Syntax error detected. Stage A identifies the error location. "
            "Stage B findings below are heuristic and require syntax correction to verify. "
            "Correct the syntax error and re-run for complete AST-based analysis."
        )
        return result

    # ════════════════════════════════════════════════════════════════════════
    # Stage A continued — AST-based checks (literal division by zero, etc.)
    # ════════════════════════════════════════════════════════════════════════
    findings += _ast_checks(tree, code)

    # ════════════════════════════════════════════════════════════════════════
    # Stage C — Logical / semantic rules
    # ════════════════════════════════════════════════════════════════════════
    try:
        from analyzers.python_logic_rules import check_logic
        findings += check_logic(tree, code)
    except Exception as e:
        log.warning(f"Stage C logic rules failed: {e}")

    # ════════════════════════════════════════════════════════════════════════
    # Stage D — Data-flow analysis
    # ════════════════════════════════════════════════════════════════════════
    try:
        from analyzers.python_dataflow import analyze_dataflow, check_conditional_assignments
        findings += analyze_dataflow(tree, code)
        findings += check_conditional_assignments(tree, code)
    except Exception as e:
        log.warning(f"Stage D dataflow failed: {e}")

    # ════════════════════════════════════════════════════════════════════════
    # Metrics, structure, pyflakes
    # ════════════════════════════════════════════════════════════════════════
    metrics = _extract_metrics(code)

    findings += _run_pyflakes(tree, filename)

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.append({"name": node.name, "line": node.lineno})
        elif isinstance(node, ast.ClassDef):
            classes.append({"name": node.name, "line": node.lineno})

    result = _build_result(findings, metrics, functions, classes, code, None)
    result["syntax_ok"]        = True
    result["stages_completed"] = ["A", "B", "C", "D", "pyflakes"]
    return result


# ── Stage B: safe secondary checks (no AST required) ─────────────────────────

def _stage_b_safe_checks(code: str) -> list[dict]:
    """
    Regex-based heuristics that run even when the AST is unavailable.
    All findings are marked certainty="requires-syntax-correction" or
    "potential" and detection_method="regex".
    """
    findings = []
    lines    = code.splitlines()

    for i, raw_line in enumerate(lines, 1):
        line = raw_line.rstrip()
        stripped = line.lstrip()

        # ── B1: if / for / while / def / class missing colon ─────────────────
        # Pattern: keyword + expression that doesn't end with ':'
        # Already caught by Stage A with the exact line number; skip to avoid dup.

        # ── B2: Bare `return price + ...` in a discount-named function ────────
        # Heuristic: look for  return <name> + (  or  return <name> + <name>
        # where the containing function name contains "discount/reduce/cut"
        if re.match(r'\s*return\s+\w+\s*\+', line):
            func_name = _containing_function_name(lines, i - 1)
            if func_name and re.search(
                r'discount|reduce|cut|rebate|deduct|off|subtract', func_name, re.I
            ):
                findings.append({
                    "bug_type":         "Logical Error",
                    "severity":         "Medium",
                    "line_number":      i,
                    "message":          (
                        f"Heuristic: 'return ... + ...' in function '{func_name}' — "
                        "likely should subtract the discount, not add it."
                    ),
                    "description":      (
                        f"Function '{func_name}' suggests a price reduction, but its "
                        "return statement uses addition. If this is a discount calculation, "
                        "'+' should be '-'. "
                        "[Requires syntax correction to verify via full AST analysis.]"
                    ),
                    "source":           "static",
                    "certainty":        "potential",
                    "detection_method": "regex",
                    "root_cause":       "Possible arithmetic operator error in discount function.",
                    "fix_hint":         "Change '+' to '-' in the discount/reduction expression.",
                    "original_code":    stripped,
                })

        # ── B3: Variable used outside block after indent-only assignment ──────
        # Lightweight heuristic: a variable appears at deep indent then at shallow.
        # (Full check requires AST — marked as needing verification.)

    return findings


def _containing_function_name(lines: list[str], zero_based_idx: int) -> str | None:
    """Walk backwards from line idx to find the enclosing def name."""
    for j in range(zero_based_idx - 1, -1, -1):
        m = re.match(r'\s*(?:async\s+)?def\s+(\w+)\s*\(', lines[j])
        if m:
            return m.group(1)
    return None


# ── AST literal checks ────────────────────────────────────────────────────────

def _ast_checks(tree: ast.AST, code: str) -> list[dict]:
    findings = []

    for node in ast.walk(tree):
        # Bare except
        if isinstance(node, ast.ExceptHandler) and node.type is None:
            findings.append({
                "bug_type":         "Code Quality",
                "severity":         "Low",
                "line_number":      node.lineno,
                "message":          "Bare 'except:' catches all exceptions including KeyboardInterrupt.",
                "description":      "Use 'except Exception:' or a specific exception type.",
                "source":           "static",
                "certainty":        "confirmed",
                "detection_method": "ast",
            })

        # == None instead of is None
        if isinstance(node, ast.Compare):
            for op, comp in zip(node.ops, node.comparators):
                if (isinstance(op, (ast.Eq, ast.NotEq)) and
                        isinstance(comp, ast.Constant) and comp.value is None):
                    findings.append({
                        "bug_type":         "Code Quality",
                        "severity":         "Low",
                        "line_number":      node.lineno,
                        "message":          "Use 'is None' / 'is not None' instead of '== None'.",
                        "description":      "Comparing to None with '==' may produce unexpected results.",
                        "source":           "static",
                        "certainty":        "confirmed",
                        "detection_method": "ast",
                    })

        # Mutable default argument
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for default in node.args.defaults:
                if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                    findings.append({
                        "bug_type":         "Logical Error",
                        "severity":         "Medium",
                        "line_number":      node.lineno,
                        "message":          f"Mutable default argument in function '{node.name}'.",
                        "description":      "Mutable defaults are shared across all calls.",
                        "source":           "static",
                        "certainty":        "confirmed",
                        "detection_method": "ast",
                    })

    return findings


# ── Syntax error fix hints ────────────────────────────────────────────────────

def _syntax_fix_hint(e: SyntaxError) -> str:
    msg = (e.msg or "").lower()
    if "expected ':'" in msg or "invalid syntax" in msg:
        return "Check for a missing ':' at the end of an if / for / while / def / class statement."
    if "unexpected indent" in msg:
        return "Check for unexpected indentation — a line is indented more than expected."
    if "unindent" in msg:
        return "Check for inconsistent dedent — a line is indented less than expected."
    if "eol while scanning" in msg or "unterminated" in msg:
        return "Check for an unclosed string literal (missing closing quote)."
    if "unexpected eof" in msg or "was never closed" in msg:
        return "Check for unclosed parentheses, brackets, or braces."
    return "Review the syntax around the reported line."


# ── Metrics ───────────────────────────────────────────────────────────────────

def _extract_metrics(code: str) -> dict:
    metrics: dict = {}
    lines   = code.splitlines()
    metrics["loc"] = len(lines)

    try:
        from radon.complexity import cc_visit
        blocks = cc_visit(code)
        if blocks:
            metrics["cyclomatic"]     = round(max(b.complexity for b in blocks), 2)
            metrics["avg_cyclomatic"] = round(
                sum(b.complexity for b in blocks) / len(blocks), 2)
        else:
            metrics["cyclomatic"] = 1
        try:
            from radon.metrics import h_visit
            h = h_visit(code)
            if h:
                metrics["halstead_volume"] = round(h[0].total.volume, 2)
        except Exception:
            pass
    except ImportError:
        pass

    try:
        max_indent = max(
            (len(l) - len(l.lstrip())) // 4
            for l in lines if l.strip()
        ) if lines else 0
        metrics["nesting_depth"] = max_indent
    except Exception:
        pass

    try:
        tree  = ast.parse(code)
        calls = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    calls.add(node.func.id)
                elif isinstance(node.func, ast.Attribute):
                    calls.add(node.func.attr)
        metrics["fan_out"] = len(calls)
    except Exception:
        pass

    return metrics


def _extract_metrics_safe(code: str) -> dict:
    lines = code.splitlines()
    return {"loc": len(lines), "cyclomatic": "N/A",
            "halstead_volume": "N/A", "nesting_depth": "N/A", "fan_out": "N/A"}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _run_pyflakes(tree: ast.AST, filename: str) -> list[dict]:
    """Run pyflakes in-process (it only inspects the AST, never runs the code)."""
    try:
        from pyflakes.checker import Checker
        messages = sorted(Checker(tree, filename=filename).messages, key=lambda m: m.lineno)
    except Exception as e:
        log.warning(f"pyflakes unavailable: {e}")
        return []
    # Code that fills its namespace at run time defeats name checking.
    dynamic = any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                  and n.func.id in ("globals", "exec") for n in ast.walk(tree))
    out = []
    for m in messages:
        text = m.message % m.message_args
        bug_type, severity, certainty = _classify_pyflakes(text)
        if dynamic and bug_type == "Undefined Name":
            severity, certainty = "Low", "potential"
        out.append({
            "bug_type":         bug_type,
            "severity":         severity,
            "line_number":      m.lineno,
            "message":          text,
            "description":      f"pyflakes: {text}.",
            "source":           "static",
            "certainty":        certainty,
            "detection_method": "pyflakes",
        })
    return out


def _classify_pyflakes(msg: str) -> tuple[str, str, str]:
    """Return (bug_type, severity, certainty)."""
    m = msg.lower()
    if m.startswith("undefined name"):
        return "Undefined Name", "High", "confirmed"
    if "referenced before assignment" in m:
        return "Runtime Error", "High", "confirmed"
    if "format" in m and ("missing argument" in m or "placeholder" in m) and "f-string" not in m:
        return "Runtime Error", "Medium", "potential"
    if "to compare constant literals" in m or "assertion is always true" in m \
            or "raise notimplemented" in m or "is always true" in m:
        return "Logical Error", "Medium", "confirmed"
    return "Code Quality", "Low", "confirmed"


def _build_result(findings, metrics, functions, classes, code, error_type):
    deduped = dedupe(findings)
    return {
        "language":           "Python",
        "findings":           deduped,
        "bugs_found":         count_bugs(deduped),
        "total_findings":     len(deduped),
        "metrics":            metrics,
        "functions":          functions,
        "classes":            classes,
        "loc":                len(code.splitlines()),
        "primary_error_type": error_type or (deduped[0]["bug_type"] if deduped else None),
    }
