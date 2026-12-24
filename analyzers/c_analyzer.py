# analyzers/c_analyzer.py
# C static analysis — GCC/Clang full-warning pass + targeted heuristics.
#
# Design:
#  1. Run compiler with -Wall -Wextra -Wpedantic (not just -fsyntax-only) so
#     that warnings like "missing & in scanf" are captured.
#  2. Parse each diagnostic line carefully, grouping "note:" lines with their
#     parent error/warning so they don't inflate the bug count.
#  3. Classify each diagnostic into a meaningful bug_type.
#  4. Run heuristics only for patterns the compiler cannot detect (buffer-
#     overflow functions, format-string injection, etc.).
#  5. Deduplicate on (line_number, normalised_message).

import re
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from analyzers.common import brace_metrics, count_bugs, dedupe, line_of, mask_code
from analyzers.defect_patterns import shared_checks
from utils.security import remove_temp_dir, run_subprocess, safe_temp_dir
from utils.logger import get_logger

log = get_logger("analyzer.c")


# ── Public entry point ────────────────────────────────────────────────────────

def analyze(code: str, filename: str = "code.c") -> dict:
    # Step 1: compiler diagnostics
    findings, compiler_available = _run_compiler_check(code, filename)
    # Step 2: patterns the compiler does not flag
    findings += _heuristic_checks(code)
    # Step 3: value tracking (GCC does not warn about `int b = 0; a / b`)
    findings += shared_checks(code, "C")

    deduped = dedupe(findings)
    return {
        "language":           "C",
        "findings":           deduped,
        "bugs_found":         count_bugs(deduped),
        "total_findings":     len(deduped),
        "metrics":            brace_metrics(code, "C"),
        "functions":          _extract_structure(code),
        "classes":            [],
        "loc":                len(code.splitlines()),
        "primary_error_type": deduped[0]["bug_type"] if deduped else None,
        "compiler_available": compiler_available,
    }


# ── GCC / Clang diagnostic parsing ───────────────────────────────────────────

# GCC diagnostic line format:
#   <file>:<line>:<col>: <kind>: <message>
#   <file>:<line>:<col>: note: <extra context>
_GCC_DIAG_RE = re.compile(
    r'[^:]+:(\d+):(\d+):\s+(error|warning|note|fatal error):\s+(.+)'
)

# Warnings about style or portability rather than defects.
_STYLE_FLAGS = ("-wpedantic", "-wsign-compare", "-wmissing-field-initializers",
                "-wunused", "-wcomment", "-wold-style", "-wunknown-pragmas",
                "-wstrict-prototypes", "-wimplicit-int")


# Classify a compiler message into a human-readable bug_type
def _classify_compiler_message(message: str, kind: str) -> tuple[str, str]:
    """Return (bug_type, description_detail)."""
    msg = message.lower()

    if "expected" in msg and "before" in msg:
        return "Syntax Error", "Missing token or unexpected token before this point."
    if "expected ';'" in msg or "expected ';' before" in msg:
        return "Syntax Error", "Missing semicolon."
    if "expected ')'" in msg or "expected '('" in msg:
        return "Syntax Error", "Unmatched parenthesis."
    if "expected '{'" in msg or "expected '}'" in msg:
        return "Syntax Error", "Unmatched brace."
    if "else without a previous if" in msg or "expected primary" in msg:
        return "Syntax Error", (
            "Dangling 'else' — there is no matching 'if'. "
            "A stray semicolon after 'if (cond);' is a common cause."
        )
    if "format" in msg and ("expects" in msg or "argument" in msg):
        return "Type / Pointer Error", (
            "scanf/printf format-argument type mismatch. "
            "Common cause: passing an int instead of int* to scanf (missing '&')."
        )
    if "assignment used as truth value" in msg:
        return "Logical Error", (
            "Assignment '=' used in a condition; '==' was probably intended."
        )
    if "division by zero" in msg:
        return "Runtime Error", "The divisor is 0. Integer division by zero is undefined in C."
    if "uninitialized" in msg:
        return "Uninitialized Variable", "The variable is read before it is given a value."
    if "above array bounds" in msg or "below array bounds" in msg or "outside array bounds" in msg:
        return "Index / Boundary Error", "The index is outside the array."
    if "misleading" in msg or "does not guard" in msg:
        return "Logical Error", "Indentation suggests a block, but braces are missing."
    if "address of local variable" in msg:
        return "Memory Error", "The local variable no longer exists after the function returns."
    if "suggest parentheses" in msg:
        return "Code Quality", "Ambiguous operator precedence — add parentheses."
    if "statement with no effect" in msg or "computed is not used" in msg:
        return "Logical Error", "This expression does nothing with its result."
    if "empty body" in msg or "has no effect" in msg:
        return "Logical Error", (
            "Empty statement after 'if'/'while'. "
            "A stray semicolon makes the conditional body a null statement."
        )
    if "unused" in msg or "set but not used" in msg:
        return "Code Quality", "Unused variable or parameter."
    if "implicit declaration" in msg:
        return "Undefined Symbol", "Function called before declaration or without include."
    if "undeclared" in msg or "not declared" in msg:
        return "Undefined Symbol", "Variable or function used before declaration."
    if "incompatible" in msg or "integer from pointer" in msg or "pointer from integer" in msg:
        return "Type Error", "Incompatible pointer/integer types."
    if "control reaches end of non-void" in msg:
        return "Logical Error", "Function declared non-void but has no return statement."
    if "deprecated" in msg:
        return "Security Risk", "Deprecated or unsafe function."
    if kind in ("error", "fatal error"):
        return "Compile Error", message
    if kind == "warning":
        if any(flag in msg for flag in _STYLE_FLAGS):
            return "Code Quality", message
        return "Warning", message
    return "Info", message


def _run_compiler_check(code: str, filename: str) -> tuple[list, bool]:
    """
    Run GCC (or Clang) with full warning flags.
    Returns (findings, compiler_was_available).

    Parsing strategy:
    - Each 'error' or 'warning' line starts a new finding.
    - Subsequent 'note' lines are appended to the previous finding's description
      rather than creating separate findings. This prevents note-inflation.
    """
    findings: list[dict] = []
    directory, tmp = safe_temp_dir("program.c", code)
    obj = os.path.join(directory, "program.o")

    compiler_found = False
    try:
        for compiler in ["gcc", "clang"]:
            stdout, stderr, rc = run_subprocess(
                # -c compiles without linking or running. -O1 enables the flow
                # analysis behind uninitialised-variable and bounds warnings.
                [compiler, "-c", "-O1", "-Wall", "-Wextra", "-Wpedantic",
                 "-Wuninitialized", "-fno-diagnostics-show-caret", "-o", obj, tmp]
            )
            if rc == -2:          # FileNotFoundError — try next
                continue
            if rc in (-1, -3):    # timeout / launch failure
                log.warning(f"{compiler} did not finish: {stderr.strip()}")
                continue
            compiler_found = True

            current: dict | None = None   # finding being built

            for raw_line in (stdout + stderr).splitlines():
                m = _GCC_DIAG_RE.search(raw_line)
                if not m:
                    continue

                lineno  = int(m.group(1))
                kind    = m.group(3).lower()   # error/warning/note/fatal error
                message = m.group(4).strip()

                if kind in ("error", "fatal error", "warning"):
                    # Flush previous finding
                    if current is not None:
                        findings.append(current)

                    bug_type, detail = _classify_compiler_message(message, kind)
                    if kind != "warning" or bug_type in (
                            "Uninitialized Variable", "Index / Boundary Error",
                            "Runtime Error", "Memory Error"):
                        severity = "High"
                    else:
                        severity = "Low" if bug_type == "Code Quality" else "Medium"

                    current = {
                        "bug_type":    bug_type,
                        "severity":    severity,
                        "line_number": lineno,
                        "message":     message,
                        "description": f"[{compiler} {kind}] {detail}",
                        "source":      "compiler",
                        "certainty":   "confirmed",
                        "detection_method": compiler,
                        "compiler":    compiler,
                        "raw_diag":    message,
                    }

                elif kind == "note" and current is not None:
                    # Attach note to the current finding — don't create new finding
                    current["description"] += f"\n  Note (line {lineno}): {message}"

            # Flush last finding
            if current is not None:
                findings.append(current)

            break   # used this compiler; don't try the next one

    except Exception as e:
        log.debug(f"Compiler check failed: {e}")
    finally:
        remove_temp_dir(directory)

    return findings, compiler_found


# ── Heuristic checks ──────────────────────────────────────────────────────────
# These cover security / correctness patterns the compiler doesn't flag even
# with -Wall (or that are worth flagging regardless of compiler availability).

def _heuristic_checks(code: str) -> list:
    findings = []
    masked   = mask_code(code, "C")
    lines    = masked.splitlines()

    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        if not stripped:
            continue

        # gets() — unsafe regardless of compiler
        if re.search(r'\bgets\s*\(', stripped):
            findings.append({
                "bug_type":    "Security Risk",
                "severity":    "Critical",
                "line_number": i,
                "message":     "gets() is unsafe — use fgets() instead.",
                "description": (
                    "gets() does not check buffer bounds and is a classic "
                    "stack-buffer-overflow vulnerability. Use fgets(buf, size, stdin)."
                ),
                "source":      "static",
            })

        # strcpy — always flag
        if re.search(r'\bstrcpy\s*\(', stripped):
            findings.append({
                "bug_type":    "Security Risk",
                "severity":    "High",
                "line_number": i,
                "message":     "strcpy() may overflow buffer — use strncpy() or strlcpy().",
                "description": (
                    "strcpy() does not validate the destination buffer size. "
                    "Use strncpy(dst, src, sizeof(dst) - 1) instead."
                ),
                "source":      "static",
            })

        # malloc without NULL check
        if re.search(r'\bmalloc\s*\(', stripped):
            lookahead = lines[i:min(i + 3, len(lines))]
            has_null_check = any(
                "null" in ln.lower() or "!=" in ln or "==" in ln
                for ln in lookahead
            )
            if not has_null_check:
                findings.append({
                    "bug_type":    "Null Reference",
                    "severity":    "Medium",
                    "line_number": i,
                    "message":     "malloc() return value not checked for NULL.",
                    "description": (
                        "malloc() returns NULL on allocation failure. "
                        "Always test: if (ptr == NULL) { ... }."
                    ),
                    "source":      "static",
                })

        # printf without format-string literal (format-string injection)
        if (re.search(r'\bprintf\s*\(\s*\w+\s*\)', stripped)
                and not re.search(r'\bprintf\s*\(\s*"', stripped)):
            findings.append({
                "bug_type":    "Security Risk",
                "severity":    "High",
                "line_number": i,
                "message":     "printf() called without a format-string literal.",
                "description": (
                    "Passing a variable directly as the format argument allows "
                    "format-string injection. Use printf(\"%s\", var) instead."
                ),
                "source":      "static",
            })

    return findings + _memory_checks(masked)


def _memory_checks(masked: str) -> list:
    """malloc without free, and use after free, for plain local pointers."""
    findings = []
    for m in re.finditer(r"\b(\w+)\s*=\s*(?:\([^()]*\)\s*)?(?:malloc|calloc)\s*\(", masked):
        name = re.escape(m.group(1))
        rest = masked[m.end():]
        if re.search(rf"\bfree\s*\([^)]*\b{name}\b", rest) \
                or re.search(rf"\breturn\b[^;]*\b{name}\b", rest):
            continue
        if re.search(r"(?:->|\.)\s*$", masked[:m.start()]) or re.search(rf"=\s*{name}\s*;", rest):
            continue          # stored elsewhere: ownership is unknown
        findings.append({
            "bug_type": "Memory Error", "severity": "Medium",
            "line_number": line_of(masked, m.start()),
            "message": f"Memory leak: '{m.group(1)}' is allocated but never freed.",
            "description": "Memory obtained from malloc()/calloc() must be released with free().",
            "source": "static", "certainty": "potential", "detection_method": "heuristic",
            "root_cause": "Allocated memory is not released.",
            "fix_hint": f"Call free({m.group(1)}); when it is no longer needed.",
        })
    for m in re.finditer(r"\bfree\s*\(\s*(\w+)\s*\)\s*;", masked):
        name = re.escape(m.group(1))
        end = masked.find("}", m.end())
        region = masked[m.end():end if end > 0 else len(masked)]
        use = re.search(rf"(?<![\w.>]){name}\s*(?:->|\[)|(?<![\w)\]])\*\s*{name}\b"
                        rf"|\bfree\s*\(\s*{name}\s*\)", region)
        if use and not re.search(rf"\b{name}\s*=(?!=)|\breturn\b", region[:use.start()]):
            findings.append({
                "bug_type": "Memory Error", "severity": "High",
                "line_number": line_of(masked, m.end() + use.start()),
                "message": f"Use after free: '{m.group(1)}' is used after free().",
                "description": "Using or freeing memory again after free() is undefined behaviour.",
                "source": "static", "certainty": "confirmed", "detection_method": "heuristic",
                "root_cause": "Pointer used after its memory was released.",
                "fix_hint": f"Remove the later use, or set {m.group(1)} = NULL after free().",
            })
    return findings


# ── Structure ─────────────────────────────────────────────────────────────────

def _extract_structure(code: str) -> list:
    functions = []
    for i, line in enumerate(code.splitlines(), 1):
        m = re.match(r'^[\w\s\*]+\s+(\w+)\s*\(', line)
        if m and '{' in line:
            name = m.group(1)
            if name not in ('if', 'while', 'for', 'switch', 'return'):
                functions.append({"name": name, "line": i})
    return functions
