# analyzers/java_analyzer.py - Java static analysis (regex/heuristic + javac if available)

import re
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from analyzers.common import brace_metrics, count_bugs, dedupe, mask_code, stray_semicolon
from analyzers.defect_patterns import shared_checks
from utils.security import remove_temp_dir, run_subprocess, safe_temp_dir
from utils.logger import get_logger

log = get_logger("analyzer.java")

# javac lint categories that point at a likely defect; the rest is style advice.
_LINT_BUGS = {"divzero", "empty", "fallthrough", "finally", "overflow"}


def analyze(code: str, filename: str = "Code.java") -> dict:
    functions, classes = _extract_structure(code)

    # 1. javac (if installed)   2. heuristics   3. shared value tracking
    javac_findings, compiler_available = _run_javac(code)
    findings = javac_findings + _heuristic_checks(code) + shared_checks(code, "Java")

    deduped = dedupe(findings)
    return {
        "language":   "Java",
        "findings":   deduped,
        "bugs_found": count_bugs(deduped),
        "total_findings": len(deduped),
        "metrics":    brace_metrics(code, "Java"),
        "functions":  functions,
        "classes":    classes,
        "loc":        len(code.splitlines()),
        "primary_error_type": deduped[0]["bug_type"] if deduped else None,
        "compiler_available": compiler_available,
    }


def _source_name(code: str) -> str:
    """javac requires a public top-level class to live in a file of that name."""
    masked = mask_code(code, "Java")
    m = re.search(r"\bpublic\s+(?:(?:final|abstract|sealed|strictfp)\s+)*"
                  r"(?:class|interface|enum|record|@interface)\s+(\w+)", masked)
    if not m:
        m = re.search(r"\b(?:class|interface|enum|record)\s+(\w+)", masked)
    return (m.group(1) if m else "Main") + ".java"


def _classify(message: str, kind: str, lint: str) -> tuple[str, str]:
    """Return (bug_type, severity)."""
    msg = message.lower()
    if kind == "warning":
        if lint in _LINT_BUGS:
            return ("Runtime Error" if lint == "divzero" else "Logical Error"), "Medium"
        return "Code Quality", "Low"
    if "expected" in msg or "illegal start" in msg or "unclosed" in msg \
            or "reached end of file" in msg or "not a statement" in msg \
            or "without 'if'" in msg or "orphaned" in msg:
        return "Syntax Error", "High"
    if "cannot find symbol" in msg or "does not exist" in msg:
        return "Undefined Symbol", "High"
    if "incompatible types" in msg or "bad operand types" in msg or "cannot be applied" in msg:
        return "Type Error", "High"
    if "might not have been initialized" in msg:
        return "Uninitialized Variable", "High"
    if "missing return" in msg or "unreachable" in msg:
        return "Logical Error", "High"
    return "Compile Error", "High"


def _run_javac(code: str) -> tuple[list, bool]:
    findings = []
    directory, path = safe_temp_dir(_source_name(code), code)
    try:
        # -proc:none: never run annotation processors on submitted code.
        stdout, stderr, rc = run_subprocess(
            ["javac", "-J-Duser.language=en", "-encoding", "UTF-8", "-proc:none",
             "-Xlint:all", "-Xmaxerrs", "50", "-d", directory, path])
        if rc == -2:
            return [], False
        if rc in (-1, -3):
            log.warning(f"javac did not finish: {stderr.strip()}")
            return [], False
        lines = (stdout + stderr).splitlines()
        for i, line in enumerate(lines):
            m = re.search(r"\.java:(\d+): (error|warning): (?:\[([\w-]+)\] )?(.+)", line)
            if not m:
                continue
            lineno, kind, lint, message = int(m.group(1)), m.group(2), m.group(3) or "", m.group(4).strip()
            if message.startswith("package ") and "does not exist" in message:
                # A third-party library, not a defect in the submitted file.
                findings.append({
                    "bug_type": "Code Quality", "severity": "Info", "line_number": lineno,
                    "message": message, "source": "compiler", "certainty": "potential",
                    "description": "This external library is not available to the analyzer, so "
                                   "related compiler errors may appear as well.",
                })
                continue
            detail = ""
            for extra in lines[i + 1:i + 6]:
                sym = re.match(r"\s+symbol:\s+(.+)", extra)
                if sym:
                    detail = f" ({sym.group(1).strip()})"
                    break
                if ".java:" in extra:
                    break
            bug_type, severity = _classify(message, kind, lint)
            if lint == "divzero":
                message = "division by zero"
            findings.append({
                "bug_type":    bug_type,
                "severity":    severity,
                "line_number": lineno,
                "message":     message + detail,
                "description": f"javac {kind}: {message}{detail}",
                "source":      "compiler",
                "certainty":   "confirmed",
                "detection_method": "javac",
            })
        return findings, True
    except Exception as e:
        log.warning(f"javac check failed: {e}")
        return [], False
    finally:
        remove_temp_dir(directory)


def _heuristic_checks(code: str) -> list:
    findings = []
    masked = mask_code(code, "Java")
    strings = set(re.findall(r"\bString\s+(\w+)\b(?!\s*\()", masked))

    def add(line, bug_type, severity, message, description, fix_hint):
        findings.append({
            "bug_type": bug_type, "severity": severity, "line_number": line,
            "message": message, "description": description, "source": "static",
            "certainty": "confirmed", "detection_method": "heuristic", "fix_hint": fix_hint,
        })

    for i, line in enumerate(masked.splitlines(), 1):
        # == / != on strings
        m = re.search(r"(?<![\w.])(\w+)\s*[!=]=\s*(\w+)(?![\w.(\[])", line)
        literal = re.search(r'"\s*[!=]=|[!=]=\s*"', line)
        both = m and m.group(1) in strings and m.group(2) in strings
        if literal or both:
            add(i, "Logical Error", "High",
                "String comparison with '==' instead of '.equals()'",
                "In Java, '==' compares object references, not string content. "
                "Use .equals() for value comparison.",
                "Use a.equals(b), or !a.equals(b) for inequality.")

        # if (...);   for (...);
        if stray_semicolon(line) in ("if", "for"):
            add(i, "Logical Error", "High",
                "Empty statement after if/for condition (stray semicolon).",
                "The semicolon ends the statement, so the following block always runs once.",
                "Remove the semicolon after the closing parenthesis.")

        # if (flag = true)
        if re.search(r"\b(?:if|while)\s*\(\s*\w+\s*=\s*(?:true|false)\s*\)", line):
            add(i, "Logical Error", "High",
                "Assignment '=' used inside a condition instead of comparison.",
                "The condition assigns the value instead of testing it.",
                "Use '==' or test the boolean directly.")

    # Empty catch blocks (a comment inside counts as intent)
    for m in re.finditer(r"\bcatch\s*\([^)]*\)\s*\{(\s*)\}", masked):
        if not code[m.start(1):m.end(1)].strip():
            add(masked.count("\n", 0, m.start()) + 1, "Code Quality", "Low",
                "Empty catch block silences exceptions.",
                "An empty catch block swallows exceptions, making debugging difficult.",
                "Log or rethrow the exception.")
    return findings


def _extract_structure(code: str) -> tuple[list, list]:
    functions = []
    classes   = []
    for i, line in enumerate(mask_code(code, "Java").splitlines(), 1):
        # Method
        m = re.search(r'(public|private|protected|static|\s)+[\w<>\[\]]+\s+(\w+)\s*\(', line)
        if m and 'class' not in line and not re.search(r'\b(?:new|return|else|throw)\b', line):
            functions.append({"name": m.group(2), "line": i})
        # Class
        c = re.search(r'\bclass\s+(\w+)', line)
        if c:
            classes.append({"name": c.group(1), "line": i})
    return functions, classes
