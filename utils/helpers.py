# utils/helpers.py - General utility functions

import hashlib
import datetime
import uuid


def generate_analysis_id(filename: str, timestamp: str) -> str:
    """Generate a short unique ID for an analysis record."""
    # The random part keeps two runs in the same second from overwriting each other.
    raw = f"{filename}-{timestamp}-{uuid.uuid4()}"
    return hashlib.sha1(raw.encode()).hexdigest()[:12].upper()


def format_datetime(dt_str: str) -> str:
    """Format ISO datetime string to human-readable form."""
    try:
        dt = datetime.datetime.fromisoformat(dt_str)
        return dt.strftime("%b %d, %Y  %I:%M %p")
    except Exception:
        return dt_str


def now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def truncate(text: str, max_len: int = 60) -> str:
    if len(text) <= max_len:
        return text
    return text[: max_len - 3] + "..."


def safe_divide(numerator: float, denominator: float, fallback: float = 0.0) -> float:
    if denominator == 0:
        return fallback
    return numerator / denominator


def language_icon(lang: str) -> str:
    icons = {
        "Python":     "🐍",
        "Java":       "☕",
        "JavaScript": "🟨",
        "C":          "🔵",
    }
    return icons.get(lang, "📄")


def severity_color(severity: str) -> str:
    colors = {
        "Critical": "#FF4444",
        "High":     "#FF8C00",
        "Medium":   "#FFB000",
        "Low":      "#00E5A0",
        "Info":     "#00D9FF",
    }
    return colors.get(severity, "#AAB4D0")


def clean_code_for_display(code: str, max_lines: int = 200) -> str:
    lines = code.splitlines()
    if len(lines) > max_lines:
        lines = lines[:max_lines] + [f"... ({len(lines) - max_lines} more lines)"]
    return "\n".join(lines)


def extract_line_snippet(code: str, line_no: int, context: int = 2) -> str:
    """Return a small snippet around the given 1-based line number."""
    lines = code.splitlines()
    start = max(0, line_no - 1 - context)
    end   = min(len(lines), line_no + context)
    snippet_lines = []
    for i in range(start, end):
        marker = ">>>" if i == line_no - 1 else "   "
        snippet_lines.append(f"{marker} {i+1:4d}  {lines[i]}")
    return "\n".join(snippet_lines)
