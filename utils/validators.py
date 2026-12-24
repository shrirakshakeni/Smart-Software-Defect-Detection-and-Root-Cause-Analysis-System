# utils/validators.py - Input validation helpers

import os
import re
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from config import MAX_FILE_SIZE_MB, MAX_CODE_CHARS, LANGUAGE_EXTENSIONS


# ── Line-number prefix detection & stripping ──────────────────────────────────

# Supported separators between the line number and the code:
#   "1. "   "1: "   "1) "   "1 | "   "1\t"
# The regex captures (number)(separator)(rest-of-line).
# The separator group is non-greedy so "1 | code" and "1 code" both work.
_LINE_NUM_RE = re.compile(
    r'^(\d+)'           # leading integer
    r'(\.|\:|\)|\s+\|'  # separator:  .  :  )  <spaces>|
    r'|\t'              # …or a tab
    r'|\s+)'            # …or one-or-more spaces (bare "N code")
    r'(.*)'             # rest of line (may be empty → blank code line)
    , re.DOTALL
)

# How many numbered lines we require to confirm the pattern before stripping.
# Using at least 2 avoids misidentifying code like "1. First step:" (prose).
_MIN_NUMBERED_LINES = 2

# Never strip if the leading number is larger than this — avoids stripping code
# that genuinely starts with a large literal like "100 * x".
_MAX_FIRST_LINE_NUM = 5


def strip_line_number_prefix(code: str) -> tuple[str, bool]:
    """
    Detect and strip leading line-number prefixes from copy-pasted code.

    Supported formats (N = integer, C = code text):
        N. C        e.g.  1. int main() {
        N: C        e.g.  1: int main() {
        N) C        e.g.  1) int main() {
        N | C       e.g.  1 | int main() {
        N   C       e.g.  1   int main() {   (bare number+space)

    Rules:
      1. Skip purely blank lines when checking sequential order.
      2. The detected numbers must start at 1 (or any small value ≤ 5) and
         increment by exactly 1 for each numbered line.
      3. At least _MIN_NUMBERED_LINES lines must match.
      4. If any numbered line breaks the sequence, return the original code.
      5. The separator style must be consistent across all numbered lines.

    Returns:
        (cleaned_code, was_stripped)
        was_stripped is True when prefixes were removed so the UI can notify
        the user.
    """
    if not code:
        return code, False

    lines = code.splitlines(keepends=True)

    # ── Pass 1: Identify separator style and collect matches ──────────────────
    # Only look at the first non-blank line to detect the separator character.
    # Then verify every subsequent non-blank line follows the same pattern and
    # increments by 1.

    matches: list[tuple[int, str, str, str]] = []
    # (original_index, raw_line, stripped_code_text, separator_char)

    separator_style: str | None = None   # first separator seen
    expected_num: int | None    = None   # next expected line number

    for idx, raw_line in enumerate(lines):
        line = raw_line.rstrip("\n\r")

        if not line.strip():
            # Blank line — accept as a code-only line with no number required
            matches.append((idx, raw_line, "\n" if raw_line.endswith("\n") else "", ""))
            continue

        m = _LINE_NUM_RE.match(line)
        if m is None:
            # This non-blank line has no leading number.
            # Only abort if we have already seen numbered lines — an unnumbered
            # non-blank line is fine BEFORE we have confirmed the pattern yet.
            # Once the pattern is confirmed (we've seen ≥ _MIN_NUMBERED_LINES),
            # an unnumbered line also aborts (the snippet is mixed).
            numbered_so_far = sum(1 for _, _, _, sep in matches if sep != "")
            if numbered_so_far >= _MIN_NUMBERED_LINES:
                return code, False
            # Pattern not yet confirmed — keep going; don't strip this snippet
            # (the entire scan will return False at Pass 2 anyway)
            return code, False

        num_str, sep, rest = m.group(1), m.group(2), m.group(3)

        try:
            num = int(num_str)
        except ValueError:
            return code, False

        # Reject suspiciously large starting numbers (avoid "100 * x" etc.)
        if expected_num is None and num > _MAX_FIRST_LINE_NUM:
            return code, False

        # Normalise separator to one of: "." ":" ")" "|" " "
        if sep.strip() == "|":
            sep_key = "|"
        elif sep in (".", ":", ")"):
            sep_key = sep
        else:
            sep_key = " "   # tab or space(s)

        # First numbered line sets the separator style and starting number
        if separator_style is None:
            separator_style = sep_key
            expected_num    = num
        else:
            # Separator must be consistent
            if sep_key != separator_style:
                return code, False

        # Numbers must be strictly sequential
        if num != expected_num:
            return code, False

        expected_num += 1

        # For ".", ":", ")" separators the convention is "N. code" — the separator
        # character is followed by one space that is NOT part of the code's own
        # indentation.  Strip that one padding space so "1.     int x;" yields
        # "    int x;" (four spaces indent) not "     int x;" (five spaces).
        # The "|" separator ("1 | code") likewise has a trailing space after "|".
        if sep_key in (".", ":", ")", "|") and rest.startswith(" "):
            rest = rest[1:]

        # Preserve the original line ending (\n or \r\n or nothing)
        ending = raw_line[len(line):]
        matches.append((idx, raw_line, rest + ending, sep_key))

    # ── Pass 2: Require minimum number of confirmed numbered lines ─────────────
    numbered_count = sum(1 for _, _, _, sep in matches if sep != "")
    if numbered_count < _MIN_NUMBERED_LINES:
        return code, False

    # ── Pass 3: Rebuild the code without the leading numbers ──────────────────
    cleaned_lines = [code_text for _, _, code_text, _ in matches]
    cleaned       = "".join(cleaned_lines)

    # Preserve trailing newline behaviour of original
    if code.endswith("\n") and not cleaned.endswith("\n"):
        cleaned += "\n"

    return cleaned, True


def validate_code_input(code: str) -> tuple:
    """Return (ok: bool, error_message: str)."""
    if not code or not code.strip():
        return False, "Code input is empty."
    if len(code) > MAX_CODE_CHARS:
        return False, f"Code exceeds {MAX_CODE_CHARS:,} characters. Please submit a smaller snippet."
    return True, ""


def validate_file_upload(file_obj) -> tuple:
    """
    Validate a Streamlit UploadedFile.
    Returns (ok: bool, error_message: str, detected_language or None).
    """
    if file_obj is None:
        return False, "No file uploaded.", None

    name = file_obj.name
    ext  = os.path.splitext(name)[1].lower()

    # Size check
    size_bytes = len(file_obj.getvalue())
    if size_bytes > MAX_FILE_SIZE_MB * 1024 * 1024:
        return False, f"File exceeds {MAX_FILE_SIZE_MB} MB limit.", None

    # Extension check
    detected = None
    for lang, exts in LANGUAGE_EXTENSIONS.items():
        if ext in exts:
            detected = lang
            break

    if detected is None:
        allowed = ", ".join(e for exts in LANGUAGE_EXTENSIONS.values() for e in exts)
        return False, f"Unsupported file type '{ext}'. Allowed: {allowed}", None

    return True, "", detected


def sanitize_log_input(text: str) -> str:
    """Remove any potential secrets (tokens, passwords) from log text."""
    if not text:
        return ""
    # Mask Bearer tokens
    text = re.sub(r"Bearer\s+\S+", "Bearer [REDACTED]", text, flags=re.IGNORECASE)
    # Mask password= patterns
    text = re.sub(
        r"(password|passwd|pwd|secret|token|api[_-]?key)\s*[=:]\s*\S+",
        r"\1=[REDACTED]", text, flags=re.IGNORECASE
    )
    return text


def validate_coverage_input(text: str) -> tuple:
    """Check that coverage text is usable. Returns (ok, error_message)."""
    if not text or not text.strip():
        return False, "Coverage input is empty."
    from backend.fault_localization import localize_faults
    result = localize_faults(text)
    return (True, "") if result.get("available") else (False, result.get("reason", "Invalid coverage data."))
