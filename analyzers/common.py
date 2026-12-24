# analyzers/common.py
#
# Helpers shared by all four language analyzers:
#   mask_code()    - blank out comments and string contents (keeps line layout)
#   dedupe()       - merge findings that describe the same defect on one line
#   count_bugs()   - single, consistent definition of "bug" for every language

import re

SEVERITY_RANK = {"Critical": 5, "High": 4, "Medium": 3, "Low": 2, "Info": 1}

# Findings of these types are advice, not program defects.
NON_BUG_TYPES = {"Code Quality", "Analyzer Error", "Analyzer Warning", "Info"}


def is_bug(finding: dict) -> bool:
    """A bug is a Critical/High/Medium finding that is not mere style advice."""
    return (SEVERITY_RANK.get(finding.get("severity"), 0) >= 3
            and finding.get("bug_type") not in NON_BUG_TYPES)


def count_bugs(findings: list[dict]) -> int:
    return sum(1 for f in findings if is_bug(f))


# ── Deduplication ─────────────────────────────────────────────────────────────

_FAMILIES = [
    ("div-zero", re.compile(r"division by zero|zerodivision|/ by zero|div-by-zero", re.I)),
    ("null",     re.compile(r"nonetype|null dereference|null pointer|may be none", re.I)),
    ("index",    re.compile(r"indexerror|out of bounds|out-of-bounds|above array bounds", re.I)),
    ("assign-cond", re.compile(r"assignment.*(condition|truth value)", re.I)),
    ("empty-body",  re.compile(r"empty body|stray semicolon|empty statement", re.I)),
]
_IMPLICIT_RE = re.compile(r"implicit declaration of (?:built-in )?function '(\w+)'", re.I)


def _family(finding: dict) -> str:
    msg = finding.get("message") or ""
    m = _IMPLICIT_RE.search(msg)
    if m:
        return f"implicit:{m.group(1)}"
    for name, pattern in _FAMILIES:
        if pattern.search(msg):
            return name
    return msg[:80].lower()


def dedupe(findings: list[dict]) -> list[dict]:
    """Keep one finding per (line, defect family): the most severe one."""
    best: dict[tuple, dict] = {}
    for f in findings:
        key = (f.get("line_number"), _family(f))
        cur = best.get(key)
        if cur is None or (SEVERITY_RANK.get(f.get("severity"), 0)
                           > SEVERITY_RANK.get(cur.get("severity"), 0)):
            best[key] = f
    out = list(best.values())
    out.sort(key=lambda f: (-int(is_bug(f)),
                            -SEVERITY_RANK.get(f.get("severity"), 0),
                            f.get("line_number") or 0))
    return out


# ── Masking ───────────────────────────────────────────────────────────────────

def _blank(text: str) -> str:
    return re.sub(r"[^\n]", " ", text)


_PY_TOKEN = re.compile(
    r"#[^\n]*"
    r"|'''(?:\\.|[^\\])*?(?:'''|\Z)"
    r'|"""(?:\\.|[^\\])*?(?:"""|\Z)'
    r"|'(?:\\.|[^'\\\n])*'?"
    r'|"(?:\\.|[^"\\\n])*"?',
    re.S,
)
_BRACE_TOKEN = re.compile(
    r"//[^\n]*"
    r"|/\*.*?(?:\*/|\Z)"
    r"|'(?:\\.|[^'\\\n])*'?"
    r'|"(?:\\.|[^"\\\n])*"?',
    re.S,
)
_JS_TOKEN = re.compile(
    _BRACE_TOKEN.pattern
    + r"|`(?:\\.|[^`\\])*(?:`|\Z)"
    # Regex literal: only where an expression is expected, so never a division.
    + r"|(?<=[=(,:;!&|?{}\[])[ \t]*/(?![/*])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/[a-z]*"
    + r"|(?<=return)[ \t]+/(?![/*])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/[a-z]*",
    re.S,
)
_C_INCLUDE = re.compile(r"(?m)^[ \t]*#[^\n]*")


def mask_code(code: str, language: str) -> str:
    """
    Replace comments and string/char/regex literal *contents* with spaces.
    Length, columns and line numbers are preserved; quote marks are kept so
    callers can still see that a literal was there.
    """
    def repl(m: re.Match) -> str:
        s = m.group(0)
        if s[0] in "'\"`":
            if len(s) >= 2 and s[-1] == s[0]:
                return s[0] + _blank(s[1:-1]) + s[-1]
            return s[0] + _blank(s[1:])
        return _blank(s)

    if language == "Python":
        return _PY_TOKEN.sub(repl, code)
    if language == "JavaScript":
        return _JS_TOKEN.sub(repl, code)
    masked = _BRACE_TOKEN.sub(repl, code)
    if language == "C":
        masked = _C_INCLUDE.sub(lambda m: _blank(m.group(0)), masked)
    return masked


def line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def match_brace(text: str, open_pos: int) -> int:
    """Index of the '}' / ')' matching the opener at open_pos (or len(text))."""
    opener = text[open_pos]
    closer = {"{": "}", "(": ")", "[": "]"}[opener]
    depth = 0
    for i in range(open_pos, len(text)):
        if text[i] == opener:
            depth += 1
        elif text[i] == closer:
            depth -= 1
            if depth == 0:
                return i
    return len(text)


def stray_semicolon(line: str) -> str | None:
    """Keyword when the line is exactly `if/for/while (...) ;`, else None."""
    m = re.match(r"\s*(?:\}\s*)?(?:else\s+)?(if|for|while)\s*\(", line)
    if not m:
        return None
    close = match_brace(line, m.end() - 1)
    return m.group(1) if line[close + 1:].strip() == ";" else None


def split_args(text: str) -> list[str]:
    """Split a call/parameter list on top-level commas."""
    out, depth, cur = [], 0, ""
    for ch in text:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


# ── Metrics for brace languages ───────────────────────────────────────────────

_NOT_CALLS = {"if", "for", "while", "switch", "catch", "return", "sizeof",
              "function", "synchronized", "try", "super", "this"}
_TOKEN_RE = re.compile(
    r"[A-Za-z_$][\w$]*|\d[\w.]*|<<=|>>=|===|!==|&&|\|\||[-+*/%&|^<>=!]=|\+\+|--|->|=>|[^\s\w]")


def brace_metrics(code: str, language: str) -> dict:
    """LOC, cyclomatic complexity, nesting, fan-out, Halstead volume."""
    import math
    masked = mask_code(code, language)
    decisions = len(re.findall(r"\b(?:if|while|for|case|catch)\b|&&|\|\||\?(?![.?])", masked))
    depth = max_depth = 0
    for ch in masked:
        if ch == "{":
            depth += 1
            max_depth = max(max_depth, depth)
        elif ch == "}":
            depth = max(0, depth - 1)
    calls = set(re.findall(r"([A-Za-z_$][\w$]*)\s*\(", masked)) - _NOT_CALLS
    tokens = _TOKEN_RE.findall(masked)
    vocab = len(set(tokens))
    volume = round(len(tokens) * math.log2(vocab), 2) if vocab > 1 else 0.0
    return {
        "loc":             len(code.splitlines()),
        "cyclomatic":      decisions + 1,
        "nesting_depth":   max_depth,
        "fan_out":         len(calls),
        "halstead_volume": volume,
    }
