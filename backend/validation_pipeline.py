# backend/validation_pipeline.py
#
# Mandatory source-code validation pipeline.
# Runs BEFORE any ML prediction or static analysis.
#
# Pipeline stages:
#   1. Input validation         – non-empty, within size limits, printable text
#   2. Language identification  – three-way comparison:
#                                  user selection  ×  filename extension  ×  content heuristic
#   3. Extension verification   – filename extension vs resolved language
#   4. Source-code inspection   – content signals confirm or challenge resolved language
#   5. Diagnostic correlation   – error logs and coverage reference the right file
#
# Returns a ValidationResult with:
#   validated_language   – language the ANALYZER will use
#   content_language     – language detected purely from content
#   extension_language   – language detected purely from filename extension
#   user_language        – language the user selected (may be None / Auto Detect)
#   extension_status     – "ok" | "mismatch" | "unknown" | "no_filename"
#   three_way_mismatch   – True when user, extension, and content disagree
#   validation_errors    – hard-blocking problems
#   validation_warnings  – informational; do not block analysis
#   may_proceed          – False only on hard blocking errors
#   blocked_reason       – human-readable reason when may_proceed is False

import os
import re
import sys
import json
from dataclasses import dataclass, field

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from config import LANGUAGE_EXTENSIONS, MAX_CODE_CHARS, SUPPORTED_LANGUAGES
from backend.language_detector import detect_from_filename, detect_with_margin
from utils.logger import get_logger

log = get_logger("backend.validation")


# ── Result container ──────────────────────────────────────────────────────────

@dataclass
class ValidationResult:
    # What to actually use for the analyzer
    validated_language:   str | None = None
    # Raw signals
    user_language:        str | None = None   # None when "Auto Detect"
    extension_language:   str | None = None   # from filename extension
    content_language:     str | None = None   # from code heuristics
    # Status fields
    extension_status:     str        = "unknown"   # ok | mismatch | unknown | no_filename
    three_way_mismatch:   bool       = False
    content_confidence:   str        = "none"      # user_selected | high | medium | low | none
    # Problems
    validation_errors:    list = field(default_factory=list)
    validation_warnings:  list = field(default_factory=list)
    may_proceed:          bool = True
    blocked_reason:       str | None = None


def _make_error(code: str, message: str, detail: str = "") -> dict:
    return {"code": code, "message": message, "detail": detail,
            "category": "validation_error"}


def _make_warning(code: str, message: str, detail: str = "") -> dict:
    return {"code": code, "message": message, "detail": detail,
            "category": "validation_warning"}


# ── Stage 1: Input validation ─────────────────────────────────────────────────

def _validate_input(code: str, result: ValidationResult) -> bool:
    """Hard-block on empty, oversized, or binary input."""
    if not code or not code.strip():
        result.validation_errors.append(_make_error(
            "EMPTY_INPUT",
            "No source code provided.",
            "Paste or upload a program before running analysis.",
        ))
        result.may_proceed    = False
        result.blocked_reason = "Empty input."
        return False

    if len(code) > MAX_CODE_CHARS:
        result.validation_errors.append(_make_error(
            "INPUT_TOO_LARGE",
            f"Code exceeds the {MAX_CODE_CHARS:,}-character limit.",
            f"Received {len(code):,} characters. Submit a smaller extract.",
        ))
        result.may_proceed    = False
        result.blocked_reason = "Input too large."
        return False

    # Binary guard: > 5 % non-printable bytes
    non_printable = sum(1 for c in code if ord(c) < 9 or (13 < ord(c) < 32))
    if len(code) > 0 and non_printable / len(code) > 0.05:
        result.validation_errors.append(_make_error(
            "BINARY_CONTENT",
            "The uploaded content appears to be a binary file, not source code.",
            "Only plain-text source files are supported.",
        ))
        result.may_proceed    = False
        result.blocked_reason = "Binary content detected."
        return False

    return True


# ── Stage 2: Three-way language identification ────────────────────────────────

_CANONICAL_EXT = {
    "Python":     ".py",
    "Java":       ".java",
    "JavaScript": ".js",
    "C":          ".c",
}


def _identify_language(
    code: str,
    filename: str,
    user_lang: str | None,
    result: ValidationResult,
) -> str | None:
    """
    Collect three independent language signals, compare them, and resolve
    the language the analyzer will actually use.

    Signal priority for the final decision:
        clear content evidence  >  filename extension  >  user selection
    When content clearly contradicts the selection or the extension, the content
    wins and a warning is issued. Weak content evidence never overrules them.

    Hard-blocks only when no signal can determine any language at all.
    """

    # ── Collect the three signals ──────────────────────────────────────────────
    # 1. User selection
    u_lang: str | None = None
    if user_lang and user_lang not in ("Auto Detect", "auto", ""):
        if user_lang not in SUPPORTED_LANGUAGES:
            result.validation_errors.append(_make_error(
                "UNSUPPORTED_LANGUAGE",
                f"'{user_lang}' is not a supported language.",
                f"Supported: {', '.join(SUPPORTED_LANGUAGES)}.",
            ))
            result.may_proceed    = False
            result.blocked_reason = f"Unsupported language: {user_lang}."
            return None
        u_lang = user_lang

    # 2. Filename extension
    ext_lang: str | None = detect_from_filename(filename) if filename else None

    # 3. Content heuristic
    content_lang, content_clear = detect_with_margin(code)

    # Weak content evidence must not overrule what the user and the file say.
    if not content_clear and (u_lang or ext_lang) and content_lang not in (u_lang, ext_lang):
        content_lang = None

    # Store raw signals in result for UI display
    result.user_language      = u_lang
    result.extension_language = ext_lang
    result.content_language   = content_lang

    # ── Determine three-way agreement ─────────────────────────────────────────
    signals = {s for s in (u_lang, ext_lang, content_lang) if s is not None}

    if len(signals) == 0:
        # No signal from any source
        result.validation_errors.append(_make_error(
            "LANGUAGE_UNKNOWN",
            "Could not determine the programming language from selection, filename, or content.",
            "Select a language using the language buttons, or upload a file with a recognised extension (.py, .java, .js, .c).",
        ))
        result.may_proceed    = False
        result.blocked_reason = "Language unknown."
        return None

    if len(signals) == 1:
        # All available signals agree (or only one existed)
        lang = signals.pop()
        result.validated_language = lang
        result.three_way_mismatch = False
        # Set confidence
        if content_lang == lang:
            result.content_confidence = "high" if ext_lang == lang else "medium"
        elif u_lang == lang:
            result.content_confidence = "user_selected"
        else:
            result.content_confidence = "low"
        return lang

    # len(signals) >= 2 → at least two signals disagree
    result.three_way_mismatch = True

    # ── Resolve the correct analyzer language ──────────────────────────────────
    # Content is the strongest independent evidence of what the code actually IS.
    # The user selection and filename are metadata that can be wrong.
    #
    # Resolution rules:
    #   a) If content and extension agree → use that language (most reliable)
    #   b) If content alone identifies a language → trust it (content beats metadata)
    #   c) If only user + extension (no content signal) → use extension
    #   d) If only user selection is available → use it with a warning

    if content_lang and ext_lang and content_lang == ext_lang:
        # (a) content + extension agree
        resolved = content_lang
    elif content_lang:
        # (b) content has a signal, overrides everything else
        resolved = content_lang
    elif ext_lang:
        # (c) no content signal, use extension
        resolved = ext_lang
    else:
        # (d) only user selection, no independent verification
        resolved = u_lang

    result.validated_language = resolved
    result.content_confidence = (
        "high"   if content_lang == resolved and ext_lang == resolved else
        "medium" if content_lang == resolved else
        "low"
    )

    # ── Build a precise mismatch warning ──────────────────────────────────────
    # Enumerate exactly what mismatched so the UI can be specific.
    mismatches = []
    if u_lang and u_lang != resolved:
        mismatches.append(
            f"selected language is {u_lang} (expected {_CANONICAL_EXT.get(u_lang,'')} extension)"
        )
    if ext_lang and ext_lang != resolved:
        ext = os.path.splitext(filename)[1] if filename else "unknown"
        mismatches.append(
            f"file extension '{ext}' suggests {ext_lang}"
        )
    if content_lang and content_lang != resolved:
        mismatches.append(
            f"code content looks like {content_lang}"
        )

    # Only emit the mismatch warning when at least two signals actually conflict
    conflicting = {s for s in (u_lang, ext_lang, content_lang) if s is not None and s != resolved}
    if conflicting:
        canonical_ext = _CANONICAL_EXT.get(resolved, "")
        result.validation_warnings.append(_make_warning(
            "LANGUAGE_EXT_MISMATCH",
            f"Language / file-extension mismatch detected. "
            f"Code content identified as {resolved}; "
            + (f"expected extension: {canonical_ext}." if canonical_ext else ""),
            "Details: " + "; ".join(mismatches) + ". "
            f"Analysis will use the {resolved} analyzer. "
            "This warning is NOT a defect in your source code. "
            "If the detected language is wrong, correct it using the language selector.",
        ))

    # Explicit guidance on what extension to use
    if filename and ext_lang != resolved:
        canonical_ext = _CANONICAL_EXT.get(resolved, "")
        result.validation_warnings.append(_make_warning(
            "EXPECTED_EXTENSION",
            f"For {resolved} source code, the expected file extension is {canonical_ext}.",
            f"Rename your file to use {canonical_ext} to avoid this warning in future runs.",
        ))

    return resolved


# ── Stage 3: Extension status ─────────────────────────────────────────────────

def _set_extension_status(filename: str, language: str, result: ValidationResult):
    """Record the extension status after language resolution (informational only)."""
    if not filename:
        result.extension_status = "no_filename"
        return
    ext = os.path.splitext(filename)[1].lower()
    if not ext:
        result.extension_status = "unknown"
        return
    allowed = LANGUAGE_EXTENSIONS.get(language, [])
    result.extension_status = "ok" if ext in allowed else "mismatch"


# ── Stage 4: Source-code content inspection ───────────────────────────────────

_LANG_SIGNALS: dict[str, list[str]] = {
    "Python": [
        r'\bdef\s+\w+\s*\(',
        r'\bclass\s+\w+',
        r'\bimport\s+\w+',
        r'\bfrom\s+\w+\s+import\b',
        r'\bif\s+.+:',
        r'\bfor\s+.+\s+in\s+',
        r'\bwhile\s+.+:',
        r'\bprint\s*\(',
        r'\breturn\b',
        r'\b=\s*[^=]',
    ],
    "Java": [
        r'\bclass\s+\w+',
        r'\bpublic\s+',
        r'\bprivate\s+',
        r'\bvoid\s+\w+\s*\(',
        r'\bSystem\.out\.',
        r'\bnew\s+\w+\s*\(',
        r'\bimport\s+\w+',
        r';\s*$',
    ],
    "JavaScript": [
        r'\bfunction\s+\w+',
        r'\bconst\s+\w+',
        r'\blet\s+\w+',
        r'\bvar\s+\w+',
        r'\bconsole\.\w+\s*\(',
        r'\bdocument\.\w+',
        r'\breturn\b',
        r'\bif\s*\(',
        r'=>',
    ],
    "C": [
        r'#include\s*[<"]',
        r'\bint\s+main\s*\(',
        r'\bprintf\s*\(',
        r'\bscanf\s*\(',
        r'\bvoid\s+\w+\s*\(',
        r'\bint\s+\w+\s*[=;]',
        r';\s*$',
        r'\{\s*$',
    ],
}


def _inspect_source_content(code: str, language: str, result: ValidationResult):
    """
    Verify content signals match the resolved language.
    After Stage 2 has already resolved the correct language, this stage
    adds low-confidence warnings for unreliable results.
    Never hard-blocks.
    """
    non_empty = [l for l in code.splitlines() if l.strip()]
    if len(non_empty) < 3:
        result.validation_warnings.append(_make_warning(
            "SHORT_SNIPPET",
            "The code is very short (fewer than 3 non-empty lines).",
            "Analysis results may be limited.",
        ))
        return

    own_signals  = _LANG_SIGNALS.get(language, [])
    matched_own  = sum(1 for p in own_signals if re.search(p, code, re.MULTILINE))
    required_min = max(1, len(own_signals) // 5)

    if matched_own < required_min and result.content_language not in (language, None):
        # Content signals already flagged in Stage 2; avoid duplicate warning
        pass
    elif matched_own == 0 and result.content_language is None:
        result.validation_warnings.append(_make_warning(
            "LOW_CONTENT_CONFIDENCE",
            f"No structural signals for {language} found in the submitted code.",
            "Analysis will proceed but results may be unreliable.",
        ))


# ── Stage 5: Diagnostic correlation ──────────────────────────────────────────

def _correlate_diagnostics(
    code: str,
    filename: str,
    language: str,
    error_logs: str,
    stack_trace: str,
    coverage_data: str,
    result: ValidationResult,
):
    code_lines = len(code.splitlines())

    if error_logs or stack_trace:
        combined   = (error_logs or "") + "\n" + (stack_trace or "")
        fname_base = os.path.splitext(os.path.basename(filename))[0].lower() if filename else ""
        if fname_base and fname_base not in combined.lower():
            result.validation_warnings.append(_make_warning(
                "LOG_FILENAME_NOT_FOUND",
                f"The filename '{filename}' was not found in the provided error logs.",
                "The logs may belong to a different run or file. "
                "Root-cause classification will still be attempted.",
            ))

    if coverage_data and coverage_data.strip():
        try:
            cov_obj  = json.loads(coverage_data)
            stmts    = cov_obj.get("statements", [])
            if stmts:
                max_line = max((int(s.get("line", 0)) for s in stmts), default=0)
                if max_line > code_lines:
                    result.validation_warnings.append(_make_warning(
                        "COVERAGE_LINE_OVERFLOW",
                        f"Coverage data references line {max_line} but the code has only {code_lines} lines.",
                        "Coverage data may belong to a different file version.",
                    ))
                cov_file   = cov_obj.get("filename", "")
                fname_base = os.path.splitext(os.path.basename(filename))[0] if filename else ""
                cov_base   = os.path.splitext(os.path.basename(cov_file))[0]  if cov_file  else ""
                if fname_base and cov_base and fname_base.lower() != cov_base.lower():
                    result.validation_warnings.append(_make_warning(
                        "COVERAGE_FILE_MISMATCH",
                        f"Coverage data is for '{cov_file}', but the submitted file is '{filename}'.",
                        "Fault localisation scores may not correspond to this source file.",
                    ))
        except (ValueError, TypeError, AttributeError):
            pass


# ── Public entry point ────────────────────────────────────────────────────────

def validate_pipeline(
    code: str,
    filename: str,
    user_lang: str | None,
    error_logs: str = "",
    stack_trace: str = "",
    coverage_data: str = "",
) -> ValidationResult:
    """
    Run all five validation stages in order.

    After this call:
    - result.validated_language  is the language the analyzer MUST use
    - result.may_proceed         is False only on hard blocking errors
    - result.validation_errors   lists hard problems (not code defects)
    - result.validation_warnings lists soft problems (not code defects)
    - result.three_way_mismatch  is True when user/ext/content disagree
    """
    result = ValidationResult()

    # Stage 1 — hard-block on bad input
    if not _validate_input(code, result):
        return result

    # Stage 2 — three-way identification and resolution
    language = _identify_language(code, filename, user_lang, result)
    if language is None:
        return result

    # Stage 3 — extension status (informational)
    _set_extension_status(filename, language, result)

    # Stage 4 — content inspection (never hard-blocks)
    _inspect_source_content(code, language, result)

    # Stage 5 — diagnostic correlation (never hard-blocks)
    _correlate_diagnostics(
        code, filename, language, error_logs, stack_trace, coverage_data, result,
    )

    log.debug(
        f"Validation: lang={language} ext={result.extension_status} "
        f"3way={result.three_way_mismatch} "
        f"errors={len(result.validation_errors)} "
        f"warnings={len(result.validation_warnings)} "
        f"proceed={result.may_proceed}"
    )
    return result
