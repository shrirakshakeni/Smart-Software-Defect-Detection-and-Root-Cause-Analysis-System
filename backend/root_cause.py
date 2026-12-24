# backend/root_cause.py - Root-cause analysis from logs and static findings
#
# Evidence is used in this order:
#   1. A known exception / error name in the supplied logs (deterministic).
#   2. The TF-IDF + Logistic Regression log classifier, when it is confident.
#   3. The defects found by static analysis (no logs needed).
#
# A probability is shown only when a model produced one. For the other sources
# "probability" is the share of the available evidence, and `basis` says so.

import re

from analyzers.common import SEVERITY_RANK, is_bug
from ml.log_classifier import classify_log

_MIN_CONFIDENCE = 0.40

# Exception names -> category. Checked against the logs, first match wins per line.
_LOG_RULES = [
    ("Arithmetic Error", r"ZeroDivisionError|ArithmeticException|division by zero|divide by zero|"
                         r"floating point exception|SIGFPE"),
    ("Null Reference", r"NullPointerException|NullReferenceException|'NoneType'|null pointer|"
                       r"(?:Cannot read propert(?:y|ies)|Cannot set propert(?:y|ies)) of (?:null|undefined)"),
    ("Index / Boundary Error", r"IndexError|IndexOutOfBounds|StringIndexOutOfBounds|buffer overflow|"
                               r"stack smashing|index out of range"),
    ("Memory Error", r"segmentation fault|SIGSEGV|use.after.free|double free"),
    ("Resource Exhaustion", r"OutOfMemoryError|MemoryError|StackOverflowError|RecursionError|"
                            r"Maximum call stack|too many open files|heap out of memory"),
    ("Concurrency Fault", r"deadlock|race condition|ConcurrentModificationException|"
                          r"InterruptedException|data race"),
    ("Database / I/O Failure", r"SQLException|OperationalError|IntegrityError|database is locked|"
                               r"connection (?:refused|reset)|ECONNREFUSED|IOException|broken pipe"),
    ("Configuration Error", r"ModuleNotFoundError|ImportError|ClassNotFoundException|"
                            r"NoClassDefFoundError|Cannot find module|environment variable|"
                            r"FileNotFoundError: .*(?:conf|cfg|ini|yaml|yml|json|env)"),
    ("Type Mismatch", r"TypeError|ClassCastException|incompatible types"),
    ("Undefined Name / Symbol", r"NameError|ReferenceError|UnboundLocalError|cannot find symbol|undeclared"),
    ("Syntax Error", r"SyntaxError|IndentationError|TabError|expected ';'"),
    ("Invalid Input", r"ValueError|NumberFormatException|InputMismatchException|KeyError"),
    ("Database / I/O Failure", r"FileNotFoundError|FileNotFoundException|PermissionError|ENOENT"),
]

# bug_type -> category for static findings (message patterns are tried first).
_FINDING_PATTERNS = [
    ("Arithmetic Error", r"division by zero|ZeroDivision|/ by zero"),
    ("Null Reference", r"null dereference|NoneType|null pointer|checked for NULL"),
    ("Index / Boundary Error", r"IndexError|KeyError|out of bounds|array bounds|off-by-one"),
    ("Resource Exhaustion", r"infinite (?:loop|recursion)|memory leak"),
    ("Uninitialized Variable", r"NameError risk|uninitialized|not have been initialized"),
    ("Type Mismatch", r"TypeError"),
]
_TYPE_CATEGORY = {
    "Syntax Error": "Syntax Error", "Compile Error": "Syntax Error",
    "Null Reference": "Null Reference", "Index / Boundary Error": "Index / Boundary Error",
    "Type Error": "Type Mismatch", "Type / Pointer Error": "Type Mismatch",
    "Undefined Name": "Undefined Name / Symbol", "Undefined Symbol": "Undefined Name / Symbol",
    "Uninitialized Variable": "Uninitialized Variable", "Memory Error": "Memory Error",
    "Security Risk": "Unsafe Function Use", "Logical Error": "Incorrect Logic",
    "Runtime Error": "Runtime Fault", "Warning": "Compiler Warning",
}

EXPLANATIONS = {
    "Arithmetic Error":        "A calculation uses a value it cannot accept, usually a zero divisor.",
    "Null Reference":          "A variable is used although it holds no object or valid address.",
    "Index / Boundary Error":  "An index or key lies outside the collection being accessed.",
    "Memory Error":            "Memory is leaked, or used when it is no longer valid.",
    "Resource Exhaustion":     "The program consumes time, stack or memory without limit.",
    "Concurrency Fault":       "Threads access shared state without correct coordination.",
    "Configuration Error":     "A required module, file or setting is missing or invalid.",
    "Database / I/O Failure":  "A file, network or database operation failed.",
    "Type Mismatch":           "Values of incompatible types are combined, or a call does not match its definition.",
    "Undefined Name / Symbol": "A name is used that was never declared, imported or spelled correctly.",
    "Uninitialized Variable":  "A variable can be read before it has been given a value.",
    "Syntax Error":            "The code breaks the language grammar, so it cannot be compiled or run.",
    "Unsafe Function Use":     "A function that is known to be unsafe is called.",
    "Incorrect Logic":         "The code runs but does not do what it appears intended to do.",
    "Invalid Input":           "Input was not validated before it was converted or looked up.",
    "Runtime Fault":           "The code raises an error when this line runs.",
    "Compiler Warning":        "The compiler reports a construct that is probably a mistake.",
}


def category_for_finding(finding: dict) -> str:
    text = f"{finding.get('message', '')} {finding.get('root_cause', '')}"
    if finding.get("bug_type") not in ("Syntax Error", "Undefined Name"):
        for category, pattern in _FINDING_PATTERNS:
            if re.search(pattern, text, re.I):
                return category
    return _TYPE_CATEGORY.get(finding.get("bug_type"), "Incorrect Logic")


def _rank(weights: dict[str, float], evidence: dict[str, str]) -> list[dict]:
    total = sum(weights.values())
    ranked = sorted(weights.items(), key=lambda kv: -kv[1])[:3]
    return [{"category": c, "probability": round(w / total, 4), "rank": i,
             "evidence": evidence.get(c, "")} for i, (c, w) in enumerate(ranked, 1)]


def _from_findings(findings: list[dict]) -> dict | None:
    bugs = [f for f in findings if is_bug(f)]
    if not bugs:
        return None
    weights, evidence = {}, {}
    for f in bugs:
        c = category_for_finding(f)
        w = SEVERITY_RANK.get(f.get("severity"), 1) * (0.6 if f.get("certainty") == "potential" else 1.0)
        weights[c] = weights.get(c, 0) + w
        line = f"Line {f.get('line_number') or '?'}: {f.get('root_cause') or f.get('message', '')}"
        evidence[c] = f"{evidence[c]}\n{line}" if c in evidence else line
    top3 = _rank(weights, evidence)
    return _result(top3, "static findings",
                   "Derived from the defects found in the code. Percentages are each cause's share "
                   "of the severity-weighted findings, not a model probability.")


def _from_log_rules(text: str) -> dict | None:
    weights, evidence = {}, {}
    for line in text.splitlines():
        for category, pattern in _LOG_RULES:
            if re.search(pattern, line, re.I):
                weights[category] = weights.get(category, 0) + 1
                evidence.setdefault(category, line.strip()[:200])
                break
    if not weights:
        return None
    return _result(_rank(weights, evidence), "known error names in the logs",
                   "Matched by exception/error name. Percentages are the share of matching log lines.")


def _result(top3: list[dict], basis: str, note: str) -> dict:
    top = top3[0]
    return {
        "available":       True,
        "basis":           basis,
        "top_category":    top["category"],
        "top_probability": top["probability"],
        "explanation":     EXPLANATIONS.get(top["category"], ""),
        "evidence":        top.get("evidence", ""),
        "top3":            top3,
        "note":            note,
    }


def analyze_root_cause(findings: list[dict], log_text: str = "") -> dict:
    log_text = (log_text or "").strip()
    if log_text:
        ruled = _from_log_rules(log_text)
        model = classify_log(log_text)
        if ruled:
            ruled["model_opinion"] = model
            return ruled
        if model.get("available") and model["top_probability"] >= _MIN_CONFIDENCE:
            model["basis"] = "log classifier"
            model["explanation"] = EXPLANATIONS.get(model["top_category"], "")
            return model
    static = _from_findings(findings)
    if static:
        return static
    if log_text:
        return {"available": False,
                "reason": "The logs do not match any known failure pattern with enough confidence, "
                          "and no defects were found in the code."}
    return {"available": False,
            "reason": "No defects were found and no logs were provided, so there is no root cause to report."}
