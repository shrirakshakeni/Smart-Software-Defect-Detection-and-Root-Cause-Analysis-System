# backend/language_detector.py - Detect programming language from extension and code content

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from config import LANGUAGE_EXTENSIONS


def detect_from_filename(filename: str) -> str | None:
    ext = os.path.splitext(filename)[1].lower()
    for lang, exts in LANGUAGE_EXTENSIONS.items():
        if ext in exts:
            return lang
    return None


# (pattern, weight). Comments and string contents are removed before matching,
# so only real code structure contributes.
_SIGNALS = {
    "Python": [
        (r"(?m)^\s*(?:async\s+)?def\s+\w+\s*\([^)]*\)\s*(?:->[^:\n]+)?:", 6),
        (r"(?m)^\s*class\s+\w+\s*(?:\([^)]*\))?:\s*$", 5),
        (r"(?m)^\s*(?:if|elif|while|for|with|except)\b[^{};\n]*:\s*$", 4),
        (r"(?m)^\s*(?:else|try|finally|except)\s*:\s*$", 4),
        (r"(?m)^\s*(?:if|elif|while|for\s+\w+\s+in)\b[^{};:\n(]*$", 2),   # missing colon
        (r"(?m)^\s*def\s+\w+\s*\([^)]*\)\s*$", 3),                        # missing colon
        (r"(?m)^\s*from\s+[\w.]+\s+import\b", 5),
        (r"(?m)^\s*import\s+[\w.]+(?:\s+as\s+\w+)?(?:\s*,\s*[\w.]+)*\s*$", 4),
        (r"(?m)(?<![\w.])print\s*\([^;\n]*\)\s*$", 2),
        (r"\b(?:elif|None|True|False|lambda|self|not\s+in)\b", 2),
        (r"\bfor\s+\w+\s+in\s+range\s*\(", 4),
        (r"(?m)^[A-Za-z_]\w*\s*=\s*[^;{}\n]+$", 1),
        (r"\b(?:and|or)\b", 1),
        (r"\bint\s*\(\s*input\s*\(", 4),
    ],
    "Java": [
        (r"\bpublic\s+(?:static|class|void|final|abstract|interface|enum)\b", 5),
        (r"\b(?:private|protected)\s+[\w<>\[\]]+\s+\w+", 4),
        (r"\bSystem\.(?:out|err|in)\b", 6),
        (r"\bString\s*(?:\[\s*\])?\s+\w+", 4),
        (r"(?m)^\s*import\s+(?:static\s+)?[\w.]+(?:\.\*)?\s*;", 5),
        (r"(?m)^\s*package\s+[\w.]+\s*;", 6),
        (r"\bnew\s+(?:Scanner|ArrayList|HashMap|int|String|double)\b", 4),
        (r"\b(?:int|double|boolean|long|char)\s*\[\s*\]\s*\w+", 4),
        (r"\bboolean\b|\bthrows\b|@Override\b", 3),
        (r"\b(?:int|double|float|long|char)\s+\w+\s*[=;,]", 1),
    ],
    "JavaScript": [
        (r"\b(?:const|let)\s+[\w${\[]", 4),
        (r"\bvar\s+\w+\s*(?:=|;)", 3),
        (r"=>", 3),
        (r"\bconsole\.(?:log|error|warn)\b", 5),
        (r"\b(?:document|window)\.\w+", 4),
        (r"\bfunction\s*\*?\s*\w*\s*\(", 4),
        (r"===|!==", 4),
        (r"\b(?:require\s*\(|module\.exports|export\s+(?:default|const|function))", 5),
        (r"\b(?:undefined|async\s+function|typeof)\b", 2),
        (r"(?m)^\s*import\b[^;\n]*\bfrom\s*[\"']", 5),
    ],
    "C": [
        (r"(?m)^\s*#\s*include\s*[<\"]", 7),
        (r"(?m)^\s*#\s*(?:define|ifdef|ifndef|endif|pragma)\b", 4),
        (r"\b(?:int|void)\s+main\s*\(", 5),
        (r"(?<![\w.])(?:printf|scanf|malloc|free|gets|puts|strcpy|strlen|fprintf|fgets)\s*\(", 4),
        (r"\b(?:struct|typedef|unsigned|sizeof)\b", 3),
        (r"\b(?:int|char|float|double|void)\s*\*+\s*\w+", 4),
        (r"\b(?:int|char|float|double)\s+\w+\s*\[\s*\w*\s*\]", 3),
        (r"\b\w+->\w+", 2),
        (r"\b(?:int|double|float|long|char)\s+\w+\s*[=;,]", 1),
    ],
}
_COMPILED = {lang: [(re.compile(p), w) for p, w in sigs] for lang, sigs in _SIGNALS.items()}
_MAX_HITS = 3     # cap per signal so one repeated token cannot dominate


def _strip_text(code: str) -> str:
    """Remove string contents and comments without knowing the language."""
    code = re.sub(r"/\*.*?\*/", " ", code, flags=re.S)
    code = re.sub(r'("""|\'\'\').*?\1', " ", code, flags=re.S)
    # Keep import/include targets recognisable: only the contents are blanked.
    code = re.sub(r'"(?:\\.|[^"\\\n])*"', '""', code)
    code = re.sub(r"'(?:\\.|[^'\\\n])*'", "''", code)
    code = re.sub(r"(?<!:)//[^\n]*", " ", code)
    return re.sub(r"(?m)#(?!\s*(?:include|define|ifdef|ifndef|endif|pragma|if|else)\b)[^\n]*", " ", code)


def score_languages(code: str) -> dict[str, int]:
    """Weighted evidence per language."""
    text = _strip_text(code or "")
    scores = {}
    for lang, sigs in _COMPILED.items():
        scores[lang] = sum(min(len(p.findall(text)), _MAX_HITS) * w for p, w in sigs)
    # Statement terminators: ';' line endings rule Python out, and vice versa.
    lines = [l for l in text.splitlines() if l.strip()]
    if lines:
        semis = sum(1 for l in lines if l.rstrip().endswith((";", "{", "}"))) / len(lines)
        if semis >= 0.3:
            scores["Python"] = scores["Python"] // 4
    return scores


def detect_with_margin(code: str) -> tuple[str | None, bool]:
    """Return (language, is_clear). is_clear means strong, unambiguous evidence."""
    if not code or not code.strip():
        return None, False
    ranked = sorted(score_languages(code).items(), key=lambda kv: -kv[1])
    (best, top), (_, second) = ranked[0], ranked[1]
    if top == 0 or top == second:
        return None, False
    return best, top >= 5 and top >= 1.5 * second


def detect_from_code(code: str) -> str | None:
    """Heuristic detection from code content when filename is unavailable."""
    return detect_with_margin(code)[0]


def detect_language(code: str = "", filename: str = "") -> dict:
    """
    Detect language using filename first, then code heuristics.
    Returns {"language": str, "confidence": "high"/"medium"/"low", "source": "filename"/"heuristic"}.
    """
    if filename:
        lang = detect_from_filename(filename)
        if lang:
            return {"language": lang, "confidence": "high", "source": "filename"}

    if code:
        lang = detect_from_code(code)
        if lang:
            return {"language": lang, "confidence": "medium", "source": "heuristic"}

    return {"language": None, "confidence": "none", "source": "none"}
