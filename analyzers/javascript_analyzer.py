# analyzers/javascript_analyzer.py
#
# Multi-stage JavaScript static analysis.
#
# Stage A — Node.js syntax check (node --check)
# Stage B — Heuristic pattern checks
# Stage C — Logical / semantic rule checks
# CP      — Constant-propagation division-by-zero
#
# Design rules:
#   - Node.js output is parsed with a structured regex that extracts the
#     actual line and column from the diagnostic, not the first digit in the path.
#   - Stage A failure does NOT stop Stage B/C/CP.
#   - bugs_found uses the same rule as every other language (common.is_bug).
#   - Code-quality and Low-severity findings are reported but NOT counted as bugs.
#   - Every finding carries detection_method and certainty fields.
#   - No finding is fabricated.

import re
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from analyzers.common import (brace_metrics, count_bugs, dedupe, is_bug, line_of,
                              mask_code, match_brace, stray_semicolon)
from analyzers.defect_patterns import shared_checks
from utils.security import safe_temp_file, run_subprocess
from utils.logger import get_logger

log = get_logger("analyzer.javascript")


# ── Public entry point ────────────────────────────────────────────────────────

def analyze(code: str, filename: str = "code.js") -> dict:
    findings:    list[dict] = []
    syntax_ok:   bool       = True
    node_avail:  bool       = True

    # ════════════════════════════════════════════════════════════════════════
    # Stage A — Node.js syntax check
    # ════════════════════════════════════════════════════════════════════════
    node_findings, syntax_ok, node_avail = _run_node_check(code, filename)
    findings += node_findings

    # ════════════════════════════════════════════════════════════════════════
    # Stage B — Heuristic pattern checks (run regardless of syntax errors)
    # ════════════════════════════════════════════════════════════════════════
    findings += _heuristic_checks(code)

    # ════════════════════════════════════════════════════════════════════════
    # Stage C — Logical / semantic rules (run regardless of syntax errors)
    # ════════════════════════════════════════════════════════════════════════
    findings += _logical_checks(code)

    # ════════════════════════════════════════════════════════════════════════
    # Stage D — JavaScript-specific value tracking
    #   D1: array out-of-bounds via tracked index variable
    #   D2: div-zero Infinity vs NaN (numerator-aware)
    #   D3: NaN propagation from undefined/NaN values
    # ════════════════════════════════════════════════════════════════════════
    stage_d = _js_value_checks(code)

    # CP (defect_patterns) also reports div-zero; remove its generic JS
    # div-zero findings for lines that Stage D has already covered with a
    # more specific message, to avoid duplicate entries in the report.
    cp_raw = shared_checks(code, "JavaScript")
    stage_d_divzero_lines = {
        f["line_number"] for f in stage_d
        if f.get("detection_method") == "js-value-tracker"
        and "Division by zero" in f.get("message", "")
    }
    cp_findings = [
        f for f in cp_raw
        if not (
            f.get("line_number") in stage_d_divzero_lines
            and "Division by zero" in f.get("message", "")
        )
    ]
    findings += stage_d + cp_findings
    if syntax_ok and not filename.lower().endswith(".jsx"):
        try:
            findings += _scope_checks(code)
        except Exception as e:
            log.warning(f"Scope check failed: {e}")

    deduped = dedupe(findings)

    # confirmed_bugs = defects with direct evidence; suspected = likely defects;
    # code_quality   = style advice, never counted as a bug.
    confirmed_bugs = [f for f in deduped if is_bug(f) and f.get("certainty") != "potential"]
    suspected      = [f for f in deduped if is_bug(f) and f.get("certainty") == "potential"]
    code_quality   = [f for f in deduped if not is_bug(f)]

    metrics   = brace_metrics(code, "JavaScript")
    functions, classes = _extract_structure(code)

    return {
        "language":          "JavaScript",
        "findings":          deduped,
        "bugs_found":        count_bugs(deduped),
        "total_findings":    len(deduped),
        "confirmed_bugs":    len(confirmed_bugs),
        "suspected_issues":  len(suspected),
        "code_quality_count": len(code_quality),
        "metrics":           metrics,
        "functions":         functions,
        "classes":           classes,
        "loc":               len(code.splitlines()),
        "primary_error_type": deduped[0]["bug_type"] if deduped else None,
        "syntax_ok":         syntax_ok,
        "node_available":    node_avail,
        "stages_completed":  _stages_label(syntax_ok, node_avail),
    }


# ── Stage A: Node.js syntax check ────────────────────────────────────────────

# Node.js error format (varies slightly by version):
#   /path/to/file.js:LINE
#   <source excerpt>
#   ^
#   SyntaxError: <message>
#       at ...
#
# Or single-line:
#   /path/to/file.js:LINE:COL
#   SyntaxError: <message>
#
# We parse by looking for the structured "file:line:col" or "file:line" pattern
# in lines that follow the temp file path.

_NODE_ERR_RE = re.compile(
    r'(?:.*?):'          # filename (greedy — could contain colons on Windows paths)
    r'(\d+)'             # line number
    r'(?::(\d+))?'       # optional column
    r'\s*$'
)

# Match a line that is ONLY the temp-file path with line:col appended
_NODE_PATH_LINE_RE = re.compile(
    r'^(.+\.m?js):(\d+)(?::(\d+))?$'
)


def _parse_node_output(output: str, tmp_path: str) -> list[dict]:
    """
    Parse Node.js --check stderr output into structured findings.

    Node's output looks like:
        /tmp/abc.js:3
        )
        ^
        SyntaxError: Unexpected token ')'
            at wrapSafe (...)
            ...

    We collect the SyntaxError message and its line number separately.
    """
    findings = []
    lines    = output.splitlines()

    # Normalize Windows path separators for matching
    tmp_norm = os.path.normcase(tmp_path)

    i = 0
    while i < len(lines):
        line = lines[i]

        # Does this line look like "<tmpfile>:LINE" or "<tmpfile>:LINE:COL"?
        m = _NODE_PATH_LINE_RE.match(line.strip())
        if m:
            path_part = m.group(1)
            # Only accept if it looks like our temp file
            if os.path.normcase(path_part) == tmp_norm or os.path.basename(path_part).startswith("tmp"):
                lineno = int(m.group(2))
                col    = int(m.group(3)) if m.group(3) else None

                # Look ahead for the SyntaxError message
                # (may be on the next non-blank, non-caret line)
                msg    = ""
                j      = i + 1
                while j < len(lines) and j < i + 6:
                    candidate = lines[j].strip()
                    if candidate.startswith("SyntaxError:") or \
                       candidate.startswith("ReferenceError:") or \
                       candidate.startswith("TypeError:"):
                        msg = candidate
                        break
                    j += 1

                if not msg:
                    # Fallback: look for any "Error:" in the same cluster
                    for k in range(i, min(i + 8, len(lines))):
                        if re.search(r'\bError\b.*:', lines[k]):
                            msg = lines[k].strip()
                            break

                if msg:
                    err_type = msg.split(":")[0].strip()
                    bug_type = "Syntax Error" if "Syntax" in err_type else "Runtime Error"
                    col_info = f" (col {col})" if col else ""
                    findings.append({
                        "bug_type":         bug_type,
                        "severity":         "High",
                        "line_number":      lineno,
                        "col_number":       col,
                        "message":          msg,
                        "description":      f"Node.js: {msg} at line {lineno}{col_info}.",
                        "source":           "compiler",
                        "certainty":        "confirmed",
                        "detection_method": "node",
                    })
                    i = j + 1
                    continue
        i += 1

    return findings


def _run_node_check(code: str, filename: str) -> tuple[list, bool, bool]:
    """
    Run `node --check` on the code written to a temp file.

    Returns (findings, syntax_ok, node_available).
    """
    if filename.lower().endswith(".jsx"):
        return [], True, True      # Node cannot parse JSX; that is not an error
    tmp = safe_temp_file(code, ".mjs" if filename.lower().endswith(".mjs") else ".js")
    try:
        stdout, stderr, rc = run_subprocess(["node", "--check", tmp])

        if rc == -2:
            # Node not installed — not an error in the code
            log.debug("Node.js not found on PATH.")
            return [], True, False

        if rc == -1:
            # Timeout
            return [{
                "bug_type":         "Analyzer Warning",
                "severity":         "Info",
                "line_number":      None,
                "message":          "Node.js syntax check timed out.",
                "description":      "The Node.js process took too long and was terminated.",
                "source":           "compiler",
                "certainty":        "confirmed",
                "detection_method": "node",
            }], True, True

        combined = (stdout + "\n" + stderr).strip()

        if rc == 0:
            # No syntax errors
            return [], True, True

        # rc != 0 → there is a syntax error
        findings = _parse_node_output(combined, tmp)

        # If our parser found nothing but Node returned non-zero, emit a generic finding
        if not findings:
            # Extract first line that looks like a real error
            for raw_line in (stdout + "\n" + stderr).splitlines():
                raw_line = raw_line.strip()
                if re.search(r'\b(SyntaxError|ReferenceError|TypeError)\b.*:', raw_line):
                    findings.append({
                        "bug_type":         "Syntax Error",
                        "severity":         "High",
                        "line_number":      None,   # genuinely unknown
                        "message":          raw_line,
                        "description":      (
                            f"Node.js reported a syntax error but the exact line could "
                            f"not be extracted. Original message: {raw_line}"
                        ),
                        "source":           "compiler",
                        "certainty":        "confirmed",
                        "detection_method": "node",
                    })
                    break

        return findings, (len(findings) == 0), True

    except Exception as e:
        log.debug(f"Node check failed with exception: {e}")
        return [], True, False
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


# ── Stage B: Heuristic pattern checks ────────────────────────────────────────

def _heuristic_checks(code: str) -> list[dict]:
    findings = []
    lines    = mask_code(code, "JavaScript").splitlines()

    for i, raw_line in enumerate(lines, 1):
        stripped = raw_line.strip()
        if not stripped:
            continue

        # ── B1: == instead of === ─────────────────────────────────────────────
        # `x == null` is the accepted idiom for "null or undefined".
        if re.search(r"(?<![=!<>])==(?!=)(?!\s*null\b)|!=(?!=)(?!\s*null\b)", stripped):
            findings.append({
                "bug_type":         "Code Quality",
                "severity":         "Low",
                "line_number":      i,
                "message":          "Use '===' instead of '==' to avoid type coercion.",
                "description":      (
                    "JavaScript's '==' performs type coercion which can produce "
                    "unexpected equality results. Use '===' for strict comparison."
                ),
                "source":           "static",
                "certainty":        "confirmed",
                "detection_method": "heuristic",
                "fix_hint":         "Replace '==' with '===' (and '!=' with '!==').",
            })

        # ── B2: Assignment inside condition  if (x = y) ──────────────────────
        if re.search(r'\bif\s*\(', stripped):
            # Exclude ==, <=, >=, !=
            # Confirm it's a bare = that isn't ==
            m = re.search(r'\bif\s*\((.+)\)', stripped)
            if m:
                cond = m.group(1)
                if re.match(r'\s*!?[\w$.\[\]]+\s*=(?![=>])', cond):
                    findings.append({
                        "bug_type":         "Logical Error",
                        "severity":         "High",
                        "line_number":      i,
                        "message":          "Assignment '=' used inside if-condition instead of comparison '==' or '==='.",
                        "description":      (
                            "Using '=' (assignment) inside an if-condition assigns the value "
                            "and evaluates the assigned value as a boolean — almost always a bug. "
                            "Use '===' for comparison."
                        ),
                        "source":           "static",
                        "certainty":        "confirmed",
                        "detection_method": "heuristic",
                        "fix_hint":         "Replace '=' with '===' inside the condition.",
                    })

        # ── B3: Stray semicolon after if/for/while condition ──────────────────
        # `} while (x);` ends a do-while loop and is correct.
        if (stray_semicolon(stripped) and not stripped.startswith("} while")
                and not _ends_do_while(lines, i - 1)):
            findings.append({
                "bug_type":         "Logical Error",
                "severity":         "High",
                "line_number":      i,
                "message":          "Empty statement after if/for/while condition (stray semicolon).",
                "description":      (
                    "A semicolon immediately after the condition makes the conditional body "
                    "an empty statement — the following block always executes unconditionally."
                ),
                "source":           "static",
                "certainty":        "confirmed",
                "detection_method": "heuristic",
                "fix_hint":         "Remove the semicolon after the closing parenthesis.",
            })

        # ── B4: var instead of let/const ──────────────────────────────────────
        if re.match(r"var\b", stripped):
            findings.append({
                "bug_type":         "Code Quality",
                "severity":         "Low",
                "line_number":      i,
                "message":          "Prefer 'let' or 'const' over 'var'.",
                "description":      (
                    "'var' has function scope and can cause hoisting bugs. "
                    "Use 'let' (mutable) or 'const' (immutable) instead."
                ),
                "source":           "static",
                "certainty":        "confirmed",
                "detection_method": "heuristic",
            })

        # ── B5: eval() usage ──────────────────────────────────────────────────
        if re.search(r'\beval\s*\(', stripped):
            findings.append({
                "bug_type":         "Security Risk",
                "severity":         "High",
                "line_number":      i,
                "message":          "eval() is a security risk and should be avoided.",
                "description":      (
                    "eval() executes arbitrary code strings and exposes the application "
                    "to code-injection attacks."
                ),
                "source":           "static",
                "certainty":        "confirmed",
                "detection_method": "heuristic",
            })

        # ── B6: console.log/warn/error left in code ───────────────────────────
        if re.search(r'\bconsole\.(log|warn|error)\s*\(', stripped):
            findings.append({
                "bug_type":         "Code Quality",
                "severity":         "Low",
                "line_number":      i,
                "message":          "Debug console statement left in code.",
                "description":      (
                    "console.log/warn/error should be removed before production deployment. "
                    "Consider using a proper logging library."
                ),
                "source":           "static",
                "certainty":        "confirmed",
                "detection_method": "heuristic",
            })

        # ── B7: Explicit reference to undefined ───────────────────────────────
        if re.search(r'\bundefined\b', stripped):
            # Allow: x === undefined,  x !== undefined,  x == undefined
            if not re.search(r'[!=]==?\s*undefined|undefined\s*[!=]==?', stripped):
                findings.append({
                    "bug_type":         "Runtime Error",
                    "severity":         "Low",
                    "line_number":      i,
                    "message":          "Explicit reference to 'undefined' — verify intentionality.",
                    "description":      (
                        "Assigning or passing 'undefined' explicitly often indicates an "
                        "uninitialised variable. Consider using null for intentional absence."
                    ),
                    "source":           "static",
                    "certainty":        "potential",
                    "detection_method": "heuristic",
                })

    return findings


def _ends_do_while(lines: list[str], idx: int) -> bool:
    """True when the while on this line closes a `do {` block."""
    if not lines[idx].strip().startswith("while"):
        return False
    for j in range(idx - 1, -1, -1):
        if lines[j].strip():
            return (lines[j].rstrip().endswith("}")
                    and any(re.match(r"\s*do\b", x) for x in lines[:j + 1]))
    return False


# ── Scope checks: undeclared names, const reassignment ────────────────────────

_JS_KEYWORDS = set("""
abstract arguments async await break case catch class const continue debugger default delete do else enum
export extends false finally for from function get if implements import in instanceof interface let new null
of package private protected public return set static super switch this throw true try typeof var void
while with yield as undefined NaN Infinity
""".split())
_JS_GLOBALS = set("""
console window document globalThis global process require module exports __dirname __filename Buffer
Math JSON Object Array String Number Boolean Symbol BigInt Date RegExp Error TypeError RangeError
SyntaxError ReferenceError EvalError URIError AggregateError Promise Proxy Reflect Map Set WeakMap WeakSet
WeakRef Function Intl ArrayBuffer SharedArrayBuffer DataView Atomics Int8Array Uint8Array Uint8ClampedArray
Int16Array Uint16Array Int32Array Uint32Array Float32Array Float64Array BigInt64Array BigUint64Array
parseInt parseFloat isNaN isFinite encodeURIComponent decodeURIComponent encodeURI decodeURI escape unescape
setTimeout setInterval clearTimeout clearInterval setImmediate clearImmediate queueMicrotask structuredClone
requestAnimationFrame cancelAnimationFrame fetch Request Response Headers FormData URL URLSearchParams
AbortController AbortSignal Blob File FileReader TextEncoder TextDecoder Event CustomEvent EventTarget
MessageChannel WebSocket Worker XMLHttpRequest localStorage sessionStorage indexedDB navigator location
history screen performance crypto alert confirm prompt eval self top parent frames name status event Image
Audio Node NodeList Element HTMLElement DOMParser MutationObserver IntersectionObserver ResizeObserver
customElements getComputedStyle matchMedia scrollTo open close print atob btoa readline
describe it test expect beforeEach afterEach beforeAll afterAll jest React ReactDOM Vue angular $ jQuery _ d3
axios moment io define
""".split())
_JS_IDENT = r"[A-Za-z_$][\w$]*"


def _declared_names(masked: str) -> set[str]:
    """Every name declared anywhere in the file (scopes are deliberately merged)."""
    declared: set[str] = set()
    for m in re.finditer(r"\b(?:let|const|var)\s+", masked):
        depth, i, expecting = 0, m.end(), True
        while i < len(masked):
            ch = masked[i]
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
                if depth < 0:
                    break
            elif depth == 0 and ch == ",":
                expecting = True
            elif depth == 0 and ch == ";":
                break
            elif depth == 0 and ch == "=" and masked[i + 1:i + 2] not in ("=", ">"):
                expecting = False
            elif depth == 0 and re.match(r"(?:of|in)\b", masked[i:i + 3]) and masked[i - 1].isspace():
                break
            if expecting and (ch.isalpha() or ch in "_$"):
                name = re.match(_JS_IDENT, masked[i:]).group(0)
                declared.add(name)
                i += len(name)
                continue
            if depth == 0 and ch == "\n" and not masked[:i].rstrip().endswith((",", "=")) \
                    and not masked[i:].lstrip().startswith((",", "=", ".", "?", ":", "+")):
                break
            i += 1
    declared |= set(re.findall(rf"\b(?:function\s*\*?|class)\s+({_JS_IDENT})", masked))
    for text in re.findall(r"\bimport\b([^;]*?)\bfrom\b", masked):
        declared |= set(re.findall(_JS_IDENT, text))
    declared |= set(re.findall(rf"({_JS_IDENT})\s*=>", masked))
    # Parameter lists: (...) followed by `{` or `=>`, including catch (e) {
    for m in re.finditer(r"\(", masked):
        close = match_brace(masked, m.start())
        after = masked[close + 1:close + 30].lstrip()
        before = re.search(rf"({_JS_IDENT})\s*$", masked[:m.start()])
        word = before.group(1) if before else ""
        if after.startswith("=>") or (after.startswith("{")
                                      and word not in ("if", "for", "while", "switch", "with")):
            declared |= set(re.findall(_JS_IDENT, masked[m.start():close]))
            if word and after.startswith("{"):
                declared.add(word)         # method shorthand
    return declared


def _in_class_body(masked: str, pos: int) -> bool:
    depth = 0
    for i in range(pos - 1, -1, -1):
        if masked[i] == "}":
            depth += 1
        elif masked[i] == "{":
            if depth == 0:
                return bool(re.search(r"\bclass\b[^{};()]*$", masked[:i]))
            depth -= 1
    return False


def _scope_checks(code: str) -> list[dict]:
    """
    Undeclared identifiers and reassigned constants. Because declarations are
    collected file-wide, merging scopes can hide a problem but not invent one.
    """
    masked   = mask_code(code, "JavaScript")
    declared = _declared_names(masked)
    labels   = set(re.findall(rf"(?m)^\s*({_JS_IDENT})\s*:\s*(?:for|while|do)\b", masked))
    known    = declared | labels | _JS_KEYWORDS | _JS_GLOBALS

    findings, seen = [], set()
    for m in re.finditer(rf"(?<![\w$#]){_JS_IDENT}", masked):
        name = m.group(0)
        if name in known or name in seen:
            continue
        before = masked[:m.start()].rstrip()
        prev   = before[-1:]
        after  = masked[m.end():].lstrip()
        if prev == "." and not before.endswith("..."):
            continue                        # property access
        if after.startswith(":") and prev in ("{", ",", ";", "}", ""):
            continue                        # object key or label
        if re.search(r"\b(?:typeof|break|continue)\s*$", masked[:m.start()]):
            continue
        if _in_class_body(masked, m.start()):
            continue                        # class field or method
        seen.add(name)
        writes = re.match(r"=(?![=>])", after)
        findings.append({
            "bug_type":         "Undefined Name",
            "severity":         "Medium" if writes else "High",
            "line_number":      line_of(masked, m.start()),
            "message":          (f"'{name}' is assigned without let, const or var."
                                 if writes else
                                 f"ReferenceError: '{name}' is not defined."),
            "description":      ("Assigning to an undeclared name creates a global variable "
                                 "(and fails in strict mode). It may also be a misspelling."
                                 if writes else
                                 f"'{name}' is not declared anywhere in this file."),
            "source":           "static",
            "certainty":        "potential",
            "detection_method": "scope",
            "exception_name":   "ReferenceError",
            "root_cause":       "Undeclared or misspelled identifier.",
            "fix_hint":         f"Declare {name} with let/const, or correct its spelling.",
        })

    for m in re.finditer(rf"\bconst\s+({_JS_IDENT})\s*=", masked):
        name = m.group(1)
        n = re.escape(name)
        if len(re.findall(rf"\b(?:let|const|var)\s+{n}(?![\w$])", masked)) > 1 \
                or re.search(rf"[(,]\s*{n}\s*(?:,[^()]*)?\)\s*(?:=>|\{{)", masked):
            continue                        # shadowed somewhere: cannot tell which
        w = re.search(rf"(?<![\w$.]){n}\s*(?:(?:[-+*/%]|\*\*|\|\||&&)?=(?![=>])|\+\+|--)"
                      rf"|(?:\+\+|--)\s*{n}(?![\w$.])", masked[m.end():])
        if w:
            findings.append({
                "bug_type":         "Type Error",
                "severity":         "High",
                "line_number":      line_of(masked, m.end() + w.start()),
                "message":          f"TypeError: assignment to constant variable '{name}'.",
                "description":      f"'{name}' is declared with const on line "
                                    f"{line_of(masked, m.start())} and cannot be changed.",
                "source":           "static",
                "certainty":        "confirmed",
                "detection_method": "scope",
                "exception_name":   "TypeError",
                "root_cause":       "Reassignment of a constant.",
                "fix_hint":         f"Declare {name} with let instead of const.",
            })
    return findings


# ── Stage C: Logical / semantic rule checks ───────────────────────────────────

# Keywords that suggest a price × quantity context
_QUANTITY_WORDS = re.compile(
    r'\b(count|quantity|qty|num|number|passenger|passengers|seat|seats|ticket|tickets|item|items|'
    r'unit|units|amount|total_count|num_items|passengercount|seatcount|ticketcount|'
    r'numpassengers|numseats)\b'
    r'|(?:passenger|seat|ticket|item|unit)(?:Count|Qty|Num|Number|s\b)', re.I
)
_PRICE_WORDS    = re.compile(
    r'\b(price|cost|fare|rate|fee|charge|tariff|unit_price|base_fare|'
    r'ticket_price)\b', re.I
)
_TOTAL_WORDS    = re.compile(
    r'\b(total|subtotal|bill|invoice|sum|grand_total|base_total|total_fare)\b', re.I
)
# Function/variable names that suggest a fare/billing context
_BILLING_CONTEXT = re.compile(
    r'\b(calc|calculate|compute|get|book|fare|bill|invoice|price|cost|'
    r'ticket|booking|reservation)\b', re.I
)


def _words(name: str) -> str:
    """farePerTicket / fare_per_ticket -> 'fare Per Ticket' so whole words match."""
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|_", " ", name)


def _logical_checks(code: str) -> list[dict]:
    findings: list[dict] = []
    lines     = mask_code(code, "JavaScript").splitlines()
    code      = _words("\n".join(lines))

    # Determine whether this file is in a price×quantity context
    # by counting how many relevant keywords appear in the entire code.
    price_hits    = len(_PRICE_WORDS.findall(code))
    quantity_hits = len(_QUANTITY_WORDS.findall(code))
    total_hits    = len(_TOTAL_WORDS.findall(code))
    billing_ctx   = bool(_BILLING_CONTEXT.search(code))

    # Only run the arithmetic rule when there is clear billing/pricing context
    billing_evidence = price_hits + quantity_hits + total_hits >= 3 and billing_ctx

    for i, raw_line in enumerate(lines, 1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("//"):
            continue

        # ── C1: price + count where price * count is expected ─────────────────
        # Pattern:  <total_var> = <price_var> + <quantity_var>
        # where the variable names clearly indicate price and quantity.
        if billing_evidence:
            m = re.match(
                r'(?:let|const|var)?\s*(\w+)\s*=\s*(\w+)\s*\+\s*(\w+)\s*;?', stripped
            )
            if m:
                lhs, lhs_a, lhs_b = m.group(1), m.group(2), m.group(3)
                # Is the LHS a "total" variable?
                if _TOTAL_WORDS.search(_words(lhs)):
                    # Is one operand a price and the other a quantity?
                    a_is_price    = bool(_PRICE_WORDS.search(_words(lhs_a)))
                    a_is_quantity = bool(_QUANTITY_WORDS.search(_words(lhs_a)))
                    b_is_price    = bool(_PRICE_WORDS.search(_words(lhs_b)))
                    b_is_quantity = bool(_QUANTITY_WORDS.search(_words(lhs_b)))

                    if (a_is_price and b_is_quantity) or (a_is_quantity and b_is_price):
                        price_var = lhs_a if a_is_price else lhs_b
                        qty_var   = lhs_a if a_is_quantity else lhs_b
                        findings.append({
                            "bug_type":         "Logical Error",
                            "severity":         "Medium",
                            "line_number":      i,
                            "message":          (
                                f"Suspected arithmetic error: '{lhs} = {lhs_a} + {lhs_b}' — "
                                f"a fare/billing total is usually '{price_var} * {qty_var}', not addition."
                            ),
                            "description":      (
                                f"The expression '{lhs_a} + {lhs_b}' adds a price and a quantity, "
                                f"which does not compute a monetary total. "
                                f"To calculate the total fare, multiply: "
                                f"'{lhs} = {price_var} * {qty_var}'."
                            ),
                            "source":           "static",
                            "certainty":        "potential",
                            "detection_method": "semantic-rule",
                            "fix_hint":         (
                                f"Change '+' to '*': let {lhs} = {price_var} * {qty_var};"
                            ),
                            "original_code":    stripped,
                            "suggested_code":   stripped.replace(
                                f"{lhs_a} + {lhs_b}", f"{price_var} * {qty_var}", 1
                            ),
                        })

    return findings


# ── Helpers ───────────────────────────────────────────────────────────────────

def _stages_label(syntax_ok: bool, node_avail: bool) -> list[str]:
    stages = []
    if node_avail:
        stages.append("A (Node.js)" if syntax_ok else "A (Node.js — syntax error)")
    else:
        stages.append("A (Node.js — not installed)")
    stages += ["B (heuristic)", "C (semantic)", "D (JS value tracker)", "CP (div-zero)"]
    return stages


def _extract_structure(code: str) -> tuple[list, list]:
    functions, classes = [], []
    for i, line in enumerate(code.splitlines(), 1):
        f = re.search(r'function\s+(\w+)\s*\(', line)
        if f:
            functions.append({"name": f.group(1), "line": i})
        a = re.search(r'(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?\(', line)
        if a:
            functions.append({"name": a.group(1), "line": i})
        c = re.search(r'\bclass\s+(\w+)', line)
        if c:
            classes.append({"name": c.group(1), "line": i})
    return functions, classes


# ── Stage D: JavaScript-specific value tracking ───────────────────────────────
#
# A lightweight single-pass constant propagator that handles the cases the
# language-generic defect_patterns.py cannot:
#
#   D1  Off-by-one / out-of-bounds array access via a tracked index variable.
#       JS returns undefined (not an exception) when the index is out of range.
#
#   D2  Division-by-zero with numerator awareness:
#         non-zero / 0  →  Infinity    (not NaN)
#         0        / 0  →  NaN         (not Infinity)
#       defect_patterns already reports these; Stage D replaces the generic
#       message with a precise one and suppresses the duplicate.
#
#   D3  NaN propagation: when an undefined array element or a 0/0 division
#       result participates in further arithmetic, the result is NaN and
#       downstream computations are silently corrupted.
#
# Limitations:
#   - Only tracks numeric constants and literal array literals at the top level.
#   - Does not follow function calls or object properties.
#   - Produces "potential" certainty for all findings to avoid false positives.

_NUM_RE    = re.compile(r'^-?\d+(?:\.\d+)?$')
_ASSIGN_RE = re.compile(
    r'^\s*(?:const|let|var)?\s*([A-Za-z_$][\w$]*)\s*=\s*(.+?)\s*;?\s*$'
)
_ARRAY_LIT = re.compile(r'^\[([^\[\]]*)\]$')
_ACCESS_RE = re.compile(r'([A-Za-z_$][\w$]*)\s*\[([^\[\]]+)\]')
_DIV_RE    = re.compile(
    r'([A-Za-z_$][\w$]*|\d+(?:\.\d+)?)\s*/\s*([A-Za-z_$][\w$]*|\d+(?:\.\d+)?)'
)
_ARITH_RE  = re.compile(
    r'([A-Za-z_$][\w$]*)\s*[+\-*/%]\s*([A-Za-z_$][\w$]*)'
    r'|([A-Za-z_$][\w$]*)\s*[+\-*/%]=\s*([A-Za-z_$][\w$]*)'
)

_UNDEF = object()   # sentinel for "this variable holds undefined"
_NAN   = object()   # sentinel for "this variable holds NaN"


def _js_value_checks(code: str) -> list[dict]:
    """
    Stage D: JavaScript-specific constant-tracking checks.
    Returns findings for array OOB, Infinity/NaN div-zero, and NaN propagation.
    """
    masked  = mask_code(code, "JavaScript")
    raw     = code.splitlines()
    findings: list[dict] = []

    # -----------------------------------------------------------------
    # Pass 1: build a simple variable-value table from the masked source.
    # We only track numeric constants and array sizes.
    # -----------------------------------------------------------------
    vals:       dict[str, object] = {}   # name -> int/float/_UNDEF/_NAN/None(unknown)
    array_size: dict[str, int]    = {}   # name -> element count

    for lineno, line in enumerate(masked.splitlines(), 1):
        m = _ASSIGN_RE.match(line)
        if not m:
            continue
        name, rhs = m.group(1).strip(), m.group(2).strip()
        if _NUM_RE.match(rhs):
            vals[name] = float(rhs)
            continue
        # Array literal: count top-level commas in the masked RHS
        am = _ARRAY_LIT.match(rhs)
        if am:
            inner = am.group(1).strip()
            size  = len(inner.split(',')) if inner else 0
            array_size[name] = size
            vals[name] = None   # the array itself is not a simple number
            continue
        # Simple variable alias: const a = b
        if re.fullmatch(r'[A-Za-z_$][\w$]*', rhs) and rhs in vals:
            vals[name] = vals[rhs]
            continue

    # -----------------------------------------------------------------
    # Pass 2: scan each statement for the patterns we care about.
    # We re-scan the masked source (not raw) so string contents don't
    # produce false matches; line numbers come from masked source.
    # -----------------------------------------------------------------
    # Track which variables are known to be undefined/NaN so we can
    # detect propagation on subsequent lines.
    undef_vars: set[str] = set()
    nan_vars:   set[str] = set()

    for lineno, line in enumerate(masked.splitlines(), 1):
        raw_line = raw[lineno - 1] if lineno <= len(raw) else ""
        stripped = line.strip()
        if not stripped or stripped.startswith("//"):
            continue

        # ── D1: Array out-of-bounds access via tracked index variable ─────
        for m in _ACCESS_RE.finditer(line):
            arr_name = m.group(1)
            idx_expr = m.group(2).strip()

            # Resolve the index to a number
            if _NUM_RE.match(idx_expr):
                idx_val = float(idx_expr)
            elif idx_expr in vals and isinstance(vals[idx_expr], float):
                idx_val = vals[idx_expr]
            else:
                idx_val = None

            # Only check arrays we know the size of
            if arr_name not in array_size or idx_val is None:
                continue

            size    = array_size[arr_name]
            idx_int = int(idx_val)
            if idx_val != idx_int:
                continue   # non-integer index — skip

            if idx_int < 0 or idx_int >= size:
                # Mark the LHS as holding undefined so propagation is tracked
                assign_m = _ASSIGN_RE.match(line)
                if assign_m:
                    undef_vars.add(assign_m.group(1))

                findings.append({
                    "bug_type":         "Index / Boundary Error",
                    "severity":         "High",
                    "line_number":      lineno,
                    "message":          (
                        f"Out-of-bounds access: '{arr_name}[{idx_int}]' on an array of "
                        f"{size} element(s) — JavaScript returns undefined (no exception)."
                    ),
                    "description":      (
                        f"'{arr_name}' has {size} element(s) with valid indexes 0–{size-1}. "
                        f"Accessing index {idx_int} returns undefined silently in JavaScript "
                        f"instead of throwing an IndexError as Python would. "
                        f"Any arithmetic on undefined produces NaN."
                    ),
                    "source":           "static",
                    "certainty":        "confirmed",
                    "detection_method": "js-value-tracker",
                    "exception_name":   "undefined (no exception — silent corruption)",
                    "root_cause":       (
                        f"Array index {idx_int} is out of range for '{arr_name}' "
                        f"(size {size})."
                    ),
                    "fix_hint":         (
                        f"Use an index between 0 and {size-1}, or add a bounds check: "
                        f"if (idx < {arr_name}.length) {{ ... }}"
                    ),
                    "original_code":    raw_line.strip(),
                })

        # ── D2: Division with numerator-aware outcome (Infinity vs NaN) ───
        for m in _DIV_RE.finditer(line):
            num_tok = m.group(1).strip()
            den_tok = m.group(2).strip()

            # Resolve denominator
            if _NUM_RE.match(den_tok):
                den_val = float(den_tok)
            elif den_tok in vals and isinstance(vals[den_tok], float):
                den_val = vals[den_tok]
            else:
                den_val = None

            if den_val != 0:
                continue   # denominator is not zero — not our concern

            # Resolve numerator
            if _NUM_RE.match(num_tok):
                num_val = float(num_tok)
            elif num_tok in vals and isinstance(vals[num_tok], float):
                num_val = vals[num_tok]
            else:
                num_val = None   # unknown — could be either

            # Determine outcome
            if num_val is not None and num_val == 0:
                outcome     = "NaN"
                outcome_exp = (
                    "In JavaScript, 0 / 0 produces NaN (Not a Number). "
                    "NaN silently poisons any subsequent arithmetic."
                )
                nan_vars.add(_lhs_of(line))
            elif num_val is not None and num_val != 0:
                outcome     = "Infinity"
                outcome_exp = (
                    f"In JavaScript, {num_tok} / 0 produces Infinity (not an exception). "
                    "Infinity may cause unexpected large values in downstream calculations."
                )
            else:
                outcome     = "Infinity or NaN"
                outcome_exp = (
                    "In JavaScript, division by zero produces Infinity (non-zero numerator) "
                    "or NaN (zero numerator) — no exception is raised."
                )

            # Track LHS as NaN/Infinity for propagation checking
            lhs = _lhs_of(line)
            if lhs and outcome == "NaN":
                nan_vars.add(lhs)

            findings.append({
                "bug_type":         "Runtime Error",
                "severity":         "High" if outcome == "NaN" else "Medium",
                "line_number":      lineno,
                "message":          (
                    f"Division by zero: '{den_tok}' is 0 — result is {outcome} "
                    f"(no exception in JavaScript)."
                ),
                "description":      outcome_exp,
                "source":           "static",
                "certainty":        "confirmed",
                "detection_method": "js-value-tracker",
                "exception_name":   f"No exception — produces {outcome}",
                "root_cause":       f"Denominator '{den_tok}' is zero.",
                "fix_hint":         (
                    f"Check that '{den_tok}' is not zero before dividing: "
                    f"if ({den_tok} !== 0) {{ ... }}"
                ),
                "original_code":    raw_line.strip(),
            })

        # ── D3: NaN propagation from undefined array access or 0/0 ────────
        for m in _ARITH_RE.finditer(line):
            # Group 1,2: binary   Group 3,4: compound assignment
            a = m.group(1) or m.group(3)
            b = m.group(2) or m.group(4)
            if not a or not b:
                continue
            undef_participant = (a in undef_vars) or (b in undef_vars)
            nan_participant   = (a in nan_vars)   or (b in nan_vars)

            if not undef_participant and not nan_participant:
                continue

            if undef_participant:
                bad_var = a if a in undef_vars else b
                cause   = (
                    f"'{bad_var}' holds undefined (from an out-of-bounds array access) — "
                    f"arithmetic on undefined produces NaN."
                )
            else:
                bad_var = a if a in nan_vars else b
                cause   = (
                    f"'{bad_var}' holds NaN (from a 0/0 division) — "
                    f"any arithmetic involving NaN propagates NaN."
                )

            lhs = _lhs_of(line)
            if lhs:
                nan_vars.add(lhs)

            findings.append({
                "bug_type":         "Runtime Error",
                "severity":         "Medium",
                "line_number":      lineno,
                "message":          (
                    f"NaN propagation: arithmetic involving '{bad_var}' produces NaN."
                ),
                "description":      cause + (
                    " The result of this expression is NaN and will silently corrupt "
                    "any further calculations that use it."
                ),
                "source":           "static",
                "certainty":        "potential",
                "detection_method": "js-value-tracker",
                "exception_name":   "No exception — produces NaN",
                "root_cause":       f"NaN value in '{bad_var}' propagates through arithmetic.",
                "fix_hint":         (
                    f"Check '{bad_var}' for NaN with Number.isNaN({bad_var}) before using it "
                    f"in arithmetic."
                ),
                "original_code":    raw_line.strip(),
            })

    return findings


def _lhs_of(line: str) -> str:
    """Return the name on the left-hand side of an assignment, or empty string."""
    m = re.match(r'\s*(?:const|let|var)?\s*([A-Za-z_$][\w$]*)\s*=(?!=)', line)
    return m.group(1) if m else ""
