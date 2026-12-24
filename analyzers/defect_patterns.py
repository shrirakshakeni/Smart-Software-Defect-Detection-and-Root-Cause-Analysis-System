# analyzers/defect_patterns.py
#
# Defect detection shared by the Java, C and JavaScript analyzers (plus a
# text-only division check for Python code that does not parse).
#
#   find_division_by_zero()  - value tracking through blocks, branches and calls
#   find_null_dereference()  - use of a variable that still holds null / NULL
#   find_array_bounds()      - constant index outside a known array, i <= length
#   find_infinite_loops()    - while(true) / for(;;) without an exit
#
# Principles:
#   - comments and strings are masked first, so text inside them never matches
#   - a value is reported only when the code shows it ("confirmed") or when it
#     holds on one of the visible paths ("potential"); unknown is never reported
#   - checks such as `if (b != 0)` suppress the finding

import re

from analyzers.common import line_of, mask_code, match_brace, split_args

UNK, NULL = "?", "null"

_C_TYPES = (r"(?:int|long|short|byte|char|float|double|boolean|bool|size_t|unsigned|signed|var|auto|"
            r"String|Integer|Long|Double|Float|Object|void|struct\s+\w+|"
            r"[A-Z]\w*(?:<[^;=(){}]*>)?)")
_DECL_PREFIX = {
    "Java": re.compile(r"^\s*(?:for\s*\(\s*|try\s*\(\s*)?(?:(?:final|static|public|private|protected|volatile)\s+)*"
                       + _C_TYPES + r"(?:\s*\[\s*\])*\s+(?:[\w\s,=.\[\]*+-]*[,\s])?\**\s*$"),
    "C": re.compile(r"^\s*(?:for\s*\(\s*)?(?:(?:const|static|extern|register|volatile|unsigned|signed|long)\s+)*"
                    + _C_TYPES + r"[\s*]+(?:[\w\s,=.\[\]*+\-]*[,\s*])?$"),
    "JavaScript": re.compile(r"^\s*(?:export\s+)?(?:for\s*\(\s*)?(?:let|const|var)\s+(?:[\w$\s,=.+\-]*[,\s])?$"),
}
_FLOAT_DECL = re.compile(r"\b(?:float|double|Double|Float)\b")
_CONTROL = {"if", "for", "while", "switch", "catch", "return", "else", "do", "try",
            "sizeof", "new", "synchronized", "function", "throw", "case"}

_EVENT = re.compile(
    r"(?P<open>\{)|(?P<close>\})"
    r"|(?:\+\+|--)\s*(?P<inc1>[A-Za-z_$][\w$]*)"
    r"|(?P<inc2>[A-Za-z_$][\w$]*)\s*(?:\+\+|--)"
    r"|(?P<call>[A-Za-z_$][\w$]*)\s*\((?=(?P<args>[^;{}]*))"
    r"|(?<![\w$.])(?P<name>[A-Za-z_$][\w$]*)\s*(?P<op>[-+*/%&|^]|<<|>>)?=(?![=>])(?=(?P<val>[^;{}]*))"
    r"|(?<!&)&\s*(?P<addr>[A-Za-z_]\w*)"
    r"|(?<![/*<])[/%](?![/*=])\s*(?:\(\s*(?P<dpar>[A-Za-z_$][\w$]*|\d[\w.]*)\s*\)|(?P<div>[A-Za-z_$][\w$]*|\d[\w.]*))"
    r"(?!\s*[\w(\[.]|\s*->)"
)

_EXCEPTION = {
    "Java":       "ArithmeticException (/ by zero)",
    "Python":     "ZeroDivisionError",
    "JavaScript": "Infinity / NaN result",
    "C":          "Undefined behaviour (usually a crash)",
}


def _number(token: str):
    t = token.strip().replace("_", "").rstrip("lLfFdDuU") if not token.lower().startswith("0x") else token
    for conv in (lambda s: int(s, 0), float):
        try:
            return conv(t)
        except (ValueError, TypeError):
            continue
    return None


# ── Functions ─────────────────────────────────────────────────────────────────

_FUNC_RE = re.compile(
    r"(?:\bfunction\s+)?(?P<name>[A-Za-z_$][\w$]*)\s*\((?P<params>[^(){};]*)\)\s*"
    r"(?:throws\s+[\w.,\s]+)?(?P<body>\{)")
_ARROW_RE = re.compile(
    r"\b(?:const|let|var)\s+(?P<name>[\w$]+)\s*=\s*(?:async\s*)?"
    r"(?:function\s*\((?P<p1>[^(){};]*)\)|\((?P<p2>[^(){};]*)\)\s*=>)\s*(?P<body>\{)")


def _param_names(text: str, language: str) -> list[str]:
    out = []
    for p in split_args(text):
        p = p.split("=")[0].strip()
        names = re.findall(r"[A-Za-z_$][\w$]*", p)
        if names:
            out.append(names[0] if language == "JavaScript" else names[-1])
    return out


def functions(masked: str, language: str) -> list[dict]:
    """[{name, params, start, end}] for every function with a body."""
    out, seen = [], set()
    patterns = [_FUNC_RE] + ([_ARROW_RE] if language == "JavaScript" else [])
    for pat in patterns:
        for m in pat.finditer(masked):
            name = m.group("name")
            if name in _CONTROL or m.start("body") in seen:
                continue
            seen.add(m.start("body"))
            params = (m.group("params") if pat is _FUNC_RE
                      else (m.group("p1") or m.group("p2") or ""))
            out.append({"name": name, "params": _param_names(params, language),
                        "start": m.start("body"),
                        "end": match_brace(masked, m.start("body")), "decl": m.start()})
    return out


def _enclosing(funcs: list[dict], pos: int) -> dict | None:
    inner = [f for f in funcs if f["start"] <= pos <= f["end"]]
    return max(inner, key=lambda f: f["start"]) if inner else None


def _statement_prefix(masked: str, pos: int) -> str:
    """Text between the start of the statement and pos."""
    start = max(masked.rfind(c, 0, pos) for c in ";{}")
    return masked[start + 1:pos]


def _guarded(masked: str, name: str, start: int, pos: int) -> bool:
    """True when `name` is tested in a condition between start and pos."""
    n = re.escape(name)
    text = masked[start:pos]
    if re.search(rf"(?<![\w$.]){n}\s*(?:[!=]==?|[<>]=?)(?!>)", text):
        return True
    if re.search(rf"(?:[!=]==?|[<>]=?)\s*{n}(?![\w$])", text):
        return True
    return bool(re.search(rf"(?:\b(?:if|while)\s*\(|&&|\|\||!)\s*!?\s*{n}\s*(?:\)|&&|\|\||\?)", text)
                or re.search(rf"(?<![\w$.]){n}\s*(?:\?(?!\.)|&&|\|\|)", text))


def _in_try(masked: str, pos: int, caught: str) -> bool:
    for m in re.finditer(r"\btry\b[^{;]*\{", masked[:pos]):
        end = match_brace(masked, m.end() - 1)
        if m.end() <= pos < end:
            handlers = re.findall(r"\s*catch\s*(?:\(([^)]*)\))?\s*\{", masked[end + 1:end + 200])
            if any(re.search(caught, h) or not h for h in handlers):
                return True
    return False


# ── Value tracker ─────────────────────────────────────────────────────────────

class _Tracker:
    """Linear walk over masked code keeping the possible values of variables."""

    def __init__(self, masked: str, language: str):
        self.m = masked
        self.lang = language
        self.funcs = functions(masked, language)
        self.params_at = {f["start"]: f["params"] for f in self.funcs}
        self.by_name: dict[str, list[dict]] = {}
        for f in self.funcs:
            self.by_name.setdefault(f["name"], []).append(f)
        self.vals: dict[str, frozenset] = {}
        self.floats: set[str] = set()
        self.divisions: list[tuple] = []   # (pos, divisor, values, is_float)
        self.calls: list[tuple] = []       # (pos, name, [arg value sets])
        self.history: list[tuple] = []     # (pos, snapshot) for null checks

    def value(self, text: str) -> frozenset:
        t = text.strip()
        # Cut at the first top-level comma or an unmatched ')'.
        depth, end = 0, len(t)
        for i, ch in enumerate(t):
            if ch in "([":
                depth += 1
            elif ch in ")]":
                depth -= 1
                if depth < 0:
                    end = i
                    break
            elif ch == "," and depth == 0:
                end = i
                break
        t = t[:end].strip()
        m = re.fullmatch(r"(-?)\s*(\d[\w.]*)", t)
        if m:
            n = _number(m.group(2))
            return frozenset({-n if m.group(1) else n}) if n is not None else frozenset({UNK})
        if re.fullmatch(r"(?:\(\s*\w[\w\s*]*\)\s*)?(?:null|NULL|undefined|None)", t):
            return frozenset({NULL})
        if re.fullmatch(r"[A-Za-z_$][\w$]*", t):
            return self.vals.get(t, frozenset({UNK}))
        return frozenset({UNK})

    def _join(self, states: list[dict]) -> dict:
        out = {}
        for k in set().union(*states):
            out[k] = frozenset().union(*[s.get(k, frozenset({UNK})) for s in states])
        return out

    def run(self):
        stack: list[dict] = []
        carry: list[dict] | None = None
        for ev in _EVENT.finditer(self.m):
            pos = ev.start()
            if ev.group("open"):
                head = self._header(pos)
                frame = {"snap": dict(self.vals), "carry": carry or [], "head": head,
                         "func": pos in self.params_at,
                         "is_else": bool(re.search(r"\belse\s*$", head))}
                carry = None
                if frame["func"]:
                    for p in self.params_at[pos]:
                        self.vals[p] = frozenset({UNK})
                        self.floats.discard(p)
                elif re.search(r"\b(?:for|while|do)\b", head):
                    end = match_brace(self.m, pos)
                    for w in _EVENT.finditer(self.m, pos, end):
                        n = w.group("name") or w.group("inc1") or w.group("inc2") or w.group("addr")
                        if n:
                            self.vals[n] = frozenset({UNK})
                    for w in re.findall(r"[A-Za-z_$][\w$]*", head):
                        if w in self.vals and re.search(rf"{re.escape(w)}\s*(?:\+\+|--|[-+*/]?=(?!=))|(?:\+\+|--)\s*{re.escape(w)}", head):
                            self.vals[w] = frozenset({UNK})
                    # How often the loop ran is unknown, so values it writes
                    # are unknown afterwards as well.
                    frame["snap"] = dict(self.vals)
                stack.append(frame)
            elif ev.group("close"):
                if not stack:
                    continue
                f = stack.pop()
                body_end = self.m[:pos].rstrip()
                leaves = bool(re.search(r"(?:\b(?:return|throw|break|continue)\b|\bexit\s*\()[^;{}]*;$", body_end))
                done = f["carry"] + ([] if leaves else [dict(self.vals)])
                if f["func"]:
                    self.vals = f["snap"]
                elif re.match(r"\s*else\b", self.m[pos + 1:pos + 60]):
                    carry = done
                    self.vals = f["snap"]
                else:
                    cond = re.search(r"\b(?:if|for|while|switch|case|catch)\b", f["head"])
                    if not f["is_else"] and cond:
                        done.append(f["snap"])
                    joined = self._join(done) if done else dict(f["snap"])
                    # Names declared inside the block go out of scope.
                    self.vals = {k: v for k, v in joined.items() if k in f["snap"]}
            elif ev.group("inc1") or ev.group("inc2"):
                self.vals[ev.group("inc1") or ev.group("inc2")] = frozenset({UNK})
            elif ev.group("addr"):
                self.vals[ev.group("addr")] = frozenset({UNK})
            elif ev.group("call"):
                self._call(ev)
            elif ev.group("name"):
                self._assign(ev)
            elif ev.group("div") or ev.group("dpar"):
                self._division(pos, ev.group("div") or ev.group("dpar"))
        return self

    def _header(self, brace: int) -> str:
        start = max(self.m.rfind(c, 0, brace) for c in "{}")
        # `for (;;)` contains semicolons, so only cut at ';' outside parentheses.
        text = self.m[start + 1:brace]
        depth, cut = 0, 0
        for i, ch in enumerate(text):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            elif ch == ";" and depth == 0:
                cut = i + 1
        return text[cut:]

    def _assign(self, ev):
        name, pos = ev.group("name"), ev.start()
        prefix = _statement_prefix(self.m, pos)
        is_decl = bool(_DECL_PREFIX[self.lang].match(prefix)) if prefix.strip() else False
        stripped = prefix.rstrip()
        if not is_decl and stripped.endswith("*") and self.lang == "C":
            return                       # *p = ... writes through p
        new = self.value(ev.group("val"))
        op = ev.group("op")
        if op in ("/", "%"):
            m = re.match(r"\s*([A-Za-z_$][\w$]*|\d[\w.]*)\s*(?:[;),]|$)", ev.group("val"))
            if m:
                self._division(pos, m.group(1), dividend=name)
            new = frozenset({UNK})
        elif op:
            new = frozenset({UNK})
        if is_decl:
            if _FLOAT_DECL.search(prefix):
                self.floats.add(name)
            else:
                self.floats.discard(name)
            self.vals[name] = new
        elif re.search(r"\b(?:if|else|for|while|case)\b", prefix):
            self.vals[name] = self.vals.get(name, frozenset({UNK})) | new
        else:
            self.vals[name] = new

    def _call(self, ev):
        name = ev.group("call")
        if name in _CONTROL:
            return
        open_pos = self.m.index("(", ev.end("call"))
        close = match_brace(self.m, open_pos)
        args = split_args(self.m[open_pos + 1:close])
        prev = self.m[:ev.start()].rstrip()
        is_def = any(f["decl"] <= ev.start() <= f["start"] for f in self.by_name.get(name, []))
        if not is_def:
            self.calls.append((ev.start(), name, [self.value(a) for a in args], prev[-1:] == "."))

    def _division(self, pos, divisor, dividend=None):
        n = _number(divisor)
        vals = frozenset({n}) if n is not None else self.vals.get(divisor, frozenset({UNK}))
        if dividend is None:
            m = re.search(r"([A-Za-z_$][\w$]*|\d[\w.]*)\s*$", self.m[max(0, pos - 60):pos])
            dividend = m.group(1) if m else ""
        is_float = any(
            t in self.floats or re.fullmatch(r"\d+\.\d*[fFdD]?|\d+[fFdD]", t) is not None
            for t in (divisor, dividend))
        if re.search(r"\(\s*(?:double|float)\s*\)\s*[\w$]*\s*$", self.m[max(0, pos - 60):pos]):
            is_float = True
        self.divisions.append((pos, divisor, vals, is_float))


# ── Division by zero ──────────────────────────────────────────────────────────

def _div_finding(line: int, divisor: str, certainty: str, language: str,
                 is_float: bool = False, extra: str = "") -> dict:
    confirmed = certainty == "confirmed"
    no_exception = language == "JavaScript" or is_float
    outcome = "Infinity or NaN (no exception)" if no_exception else _EXCEPTION[language]
    return {
        "bug_type":         "Runtime Error",
        "severity":         "High" if confirmed and not no_exception else "Medium",
        "line_number":      line,
        "message":          (f"Division by zero: '{divisor}' is 0 — {outcome}."
                             if confirmed else
                             f"Potential division by zero: '{divisor}' may be 0 — {outcome}."),
        "description":      (extra or (f"'{divisor}' is 0 when this division runs."
                                       if confirmed else
                                       f"'{divisor}' is 0 on at least one path to this line."))
                            + f" Result: {outcome}.",
        "source":           "static",
        "certainty":        certainty,
        "exception_name":   outcome,
        "root_cause":       f"Unguarded division by '{divisor}', which can be zero.",
        "detection_method": "constant-propagation",
        "fix_hint":         f"Check that {divisor} is not 0 before dividing.",
    }


def find_division_by_zero(code: str, language: str) -> list[dict]:
    if language == "Python":
        return _python_text_division(code)
    masked = mask_code(code, language)
    tr = _Tracker(masked, language).run()
    caught = r"ArithmeticException|\bException\b|Throwable|^\s*\w*\s*$"
    out = []

    for pos, divisor, vals, is_float in tr.divisions:
        zero = [v for v in vals if v not in (UNK, NULL) and v == 0]
        if not zero:
            continue
        fn = _enclosing(tr.funcs, pos)
        start = fn["start"] if fn else 0
        is_literal = _number(divisor) is not None
        if not is_literal and _guarded(masked, divisor, start, pos):
            continue
        if language == "Java" and _in_try(masked, pos, caught):
            continue
        certainty = "confirmed" if len(zero) == len(vals) else "potential"
        out.append(_div_finding(line_of(masked, pos), divisor, certainty, language, is_float))

    # Zero passed to a function that divides by the parameter.
    for fn in tr.funcs:
        if len(tr.by_name[fn["name"]]) != 1:
            continue
        for pos, divisor, _, is_float in tr.divisions:
            if not (fn["start"] < pos < fn["end"]) or divisor not in fn["params"]:
                continue
            body = masked[fn["start"]:pos]
            if _guarded(masked, divisor, fn["start"], pos) \
                    or re.search(rf"(?<![\w$.]){re.escape(divisor)}\s*[-+*/]?=(?!=)", body) \
                    or (language == "Java" and _in_try(masked, pos, caught)):
                continue
            if language != "JavaScript":
                header = masked[fn["decl"]:fn["start"]]
                is_float = is_float or bool(re.search(
                    rf"\b(?:double|float)\s+{re.escape(divisor)}\b", header))
                m = re.search(r"([A-Za-z_]\w*)\s*$", masked[max(0, pos - 60):pos])
                if m and re.search(rf"\b(?:double|float)\s+{re.escape(m.group(1))}\b", header):
                    is_float = True
            index = fn["params"].index(divisor)
            for cpos, cname, args, _ in tr.calls:
                if cname == fn["name"] and index < len(args):
                    v = args[index]
                    if v and all(x not in (UNK, NULL) and x == 0 for x in v):
                        if language == "Java" and _in_try(masked, cpos, caught):
                            continue
                        out.append(_div_finding(
                            line_of(masked, pos), divisor, "confirmed", language, is_float,
                            f"The call to '{cname}()' on line {line_of(masked, cpos)} passes 0 "
                            f"for '{divisor}'."))
                        break
    return out


def _python_text_division(code: str) -> list[dict]:
    """Fallback for Python that does not parse: single-assignment constants only."""
    masked = mask_code(code, "Python")
    writes: dict[str, list] = {}
    for m in re.finditer(r"(?m)^\s*([A-Za-z_]\w*)\s*([-+*/]?)=(?!=)\s*([^\n]*)$", masked):
        n = _number(m.group(3).strip()) if not m.group(2) else None
        writes.setdefault(m.group(1), []).append(n)
    out = []
    for m in re.finditer(r"(?<!/)//?\s*([A-Za-z_]\w*|\d[\d.]*)(?!\s*[\w(\[.])", masked):
        tok = m.group(1)
        n = _number(tok)
        vals = [n] if n is not None else writes.get(tok, [None])
        if len(vals) == 1 and vals[0] == 0 and (
                n is not None or not re.search(rf"\b{tok}\s*(?:[!=]=|[<>])", masked[:m.start()])):
            out.append(_div_finding(line_of(masked, m.start()), tok, "confirmed", "Python"))
    return out


# ── Null dereference ──────────────────────────────────────────────────────────

def find_null_dereference(code: str, language: str) -> list[dict]:
    """A variable set to null and used before anything else is assigned to it."""
    masked = mask_code(code, language)
    funcs = functions(masked, language)
    caught = r"NullPointerException|TypeError|\bException\b|RuntimeException|Throwable|^\s*\w*\s*$"
    out = []
    if language == "JavaScript":
        decl = re.compile(r"\b(?:let|const|var)\s+(?P<n>[\w$]+)\s*=\s*(?:null|undefined)\s*;?[ \t]*(?=\n|;|$)")
    elif language == "Java":
        decl = re.compile(r"[\w>\]]\s+(?P<n>[A-Za-z_]\w*)\s*=\s*null\s*;")
    else:
        decl = re.compile(r"\*\s*(?P<n>[A-Za-z_]\w*)\s*=\s*(?:NULL|\(\s*void\s*\*\s*\)\s*0|0)\s*;")

    for m in decl.finditer(masked):
        name = m.group("n")
        n = re.escape(name)
        fn = _enclosing(funcs, m.start())
        end = fn["end"] if fn else len(masked)
        if not fn and language == "Java":
            continue                     # a field: other methods may set it
        # Search only until the enclosing block closes.
        depth, stop = 0, end
        for i in range(m.end(), end):
            if masked[i] == "{":
                depth += 1
            elif masked[i] == "}":
                depth -= 1
                if depth < 0:
                    stop = i
                    break
        region = masked[m.end():stop]
        if language == "C":
            use_re = re.compile(rf"(?<![\w.>]){n}\s*(?:->|\[)|(?<![\w)\]\s])\s*\*\s*{n}(?!\w)")
        else:
            use_re = re.compile(rf"(?<![\w$.]){n}\s*(?:\.(?!\.)|\[)")
        use = use_re.search(region)
        if not use:
            continue
        before = region[:use.start()]
        write = re.search(rf"(?<![\w$.*]){n}\s*=(?!=)|&\s*{n}(?!\w)", before)
        pos = m.end() + use.start()
        text = region[use.start():use.end()]
        pos += len(text) - len(text.lstrip())
        if _guarded(masked, name, m.end(), pos) or _in_try(masked, pos, caught):
            continue
        # A nested function/lambda runs later, when the value may have changed.
        inner = _enclosing(funcs, pos)
        if (inner or {}).get("start") != (fn or {}).get("start"):
            continue
        certainty = "confirmed"
        if write:
            w_pos = m.end() + write.start()
            blocks = masked[m.end():w_pos].count("{") - masked[m.end():w_pos].count("}")
            closed = masked[w_pos:pos].count("}") - masked[w_pos:pos].count("{")
            head = masked[m.end():w_pos]
            conditional = blocks > 0 and closed > 0 and re.search(r"\bif\b[^{}]*\{[^{}]*$", head) \
                and not re.search(r"\belse\b", masked[w_pos:pos])
            if not conditional:
                continue
            certainty = "potential"
        exc = {"Java": "NullPointerException", "JavaScript": "TypeError",
               "C": "segmentation fault"}[language]
        out.append({
            "bug_type":         "Null Reference",
            "severity":         "High" if certainty == "confirmed" else "Medium",
            "line_number":      line_of(masked, pos),
            "message":          f"Null dereference: '{name}' {'is' if certainty == 'confirmed' else 'may be'} "
                                f"null here — {exc}.",
            "description":      f"'{name}' is set to null on line {line_of(masked, m.start('n'))} and is used "
                                f"on this line {'without' if certainty == 'confirmed' else 'although not every path'} "
                                f"{'being given' if certainty == 'confirmed' else 'gives it'} another value.",
            "source":           "static",
            "certainty":        certainty,
            "exception_name":   exc,
            "root_cause":       f"'{name}' is dereferenced while null.",
            "detection_method": "constant-propagation",
            "fix_hint":         f"Initialise {name} or check it for null before use.",
        })
    return out


# ── Array bounds ──────────────────────────────────────────────────────────────

def find_array_bounds(code: str, language: str) -> list[dict]:
    masked = mask_code(code, language)
    funcs = functions(masked, language)
    out = []
    arrays = []                         # (name, size, decl_start, decl_end, scope_end)

    def add(name, size, m):
        fn = _enclosing(funcs, m.start())
        arrays.append((name, size, m.start(), m.end(), fn["end"] if fn else len(masked)))

    if language == "Java":
        for m in re.finditer(r"\[\s*\]\s*(\w+)\s*=\s*(?:new\s+\w+\s*\[\s*\]\s*)?\{([^{}]*)\}", masked):
            add(m.group(1), len(split_args(m.group(2))), m)
        for m in re.finditer(r"(?:\[\s*\]\s*)?\b(\w+)(?:\s*\[\s*\])?\s*=\s*new\s+\w+\s*\[\s*(\d+)\s*\]\s*;", masked):
            add(m.group(1), int(m.group(2)), m)
    elif language == "C":
        for m in re.finditer(r"\b(?:int|char|float|double|long|short|unsigned)\s+[\w\s,*=\[\]]*?\b(\w+)\s*\[\s*(\d+)\s*\](?!\s*\[)", masked):
            add(m.group(1), int(m.group(2)), m)
        for m in re.finditer(r"\b(?:int|float|double|long|short)\s+(\w+)\s*\[\s*\]\s*=\s*\{([^{}]*)\}", masked):
            add(m.group(1), len(split_args(m.group(2))), m)
    else:
        for m in re.finditer(r"\b(?:const|let|var)\s+(\w+)\s*=\s*\[([^\[\]]*)\]\s*;?", masked):
            if "..." not in m.group(2):
                add(m.group(1), len(split_args(m.group(2))), m)

    for name, size, d_start, d_end, scope_end in arrays:
        n = re.escape(name)
        region = masked[d_end:scope_end]
        if language == "JavaScript" and re.search(
                rf"\b{n}\s*\.\s*(?:push|unshift|splice|concat|length\s*=)|\b{n}\s*\[[^\]]*\]\s*=(?!=)|[(,]\s*{n}\s*[,)]", region):
            continue
        for m in re.finditer(rf"(?<![\w$.]){n}\s*\[\s*(-?\d+)\s*\]", region):
            # Stop at a redeclaration / reassignment.
            if re.search(rf"(?<![\w$.]){n}\s*=(?!=)", region[:m.start()]) or \
                    re.search(rf"\b(?:int|char|float|double|long|short|\])\s+{n}\s*\[\s*-?\d+\s*\]$",
                              region[:m.end()]):
                break
            i = int(m.group(1))
            if 0 <= i < size:
                continue
            js = language == "JavaScript"
            out.append({
                "bug_type":         "Index / Boundary Error",
                "severity":         "Medium" if js else "High",
                "line_number":      line_of(masked, d_end + m.start()),
                "message":          f"Index out of bounds: '{name}[{i}]' but '{name}' has {size} element(s).",
                "description":      f"Valid indexes are 0 to {size - 1}. "
                                    + {"Java": "Java throws ArrayIndexOutOfBoundsException.",
                                       "C": "Reading or writing outside an array is undefined behaviour in C.",
                                       "JavaScript": "JavaScript returns undefined."}[language],
                "source":           "static",
                "certainty":        "confirmed",
                "exception_name":   {"Java": "ArrayIndexOutOfBoundsException", "C": "Undefined behaviour",
                                     "JavaScript": "undefined value"}[language],
                "root_cause":       f"Constant index outside array '{name}'.",
                "detection_method": "constant-propagation",
                "fix_hint":         f"Use an index between 0 and {size - 1}.",
            })

    # Off-by-one loops:  for (i = 0; i <= a.length; i++) a[i]
    for m in re.finditer(r"\bfor\s*\([^;{}]*;\s*(\w+)\s*<=\s*([\w$.]+)\s*(?:\(\s*\))?\s*;[^){}]*\)", masked):
        i, bound = m.group(1), m.group(2)
        if masked[m.end():m.end() + 20].lstrip().startswith("{"):
            end = match_brace(masked, masked.index("{", m.end()))
        else:
            end = masked.find(";", m.end()) + 1
        body = masked[m.end():end]
        target = None
        if bound.endswith((".length", ".size")):
            target = bound.rsplit(".", 1)[0]
        elif bound.isdigit():
            for name, size, d_start, d_end, scope_end in arrays:
                if size == int(bound) and d_end < m.start() < scope_end \
                        and re.search(rf"\b{re.escape(name)}\s*\[\s*{i}\s*\]", body):
                    target = name
        elif re.fullmatch(r"\w+", bound):
            decl = re.search(rf"\b\w+\s+(\w+)\s*\[\s*{re.escape(bound)}\s*\]", masked[:m.start()])
            size = re.search(rf"\b{re.escape(bound)}\s*=\s*(\d+)\s*[,;]", masked[:m.start()])
            if decl and re.search(rf"\b{re.escape(decl.group(1))}\s*\[\s*{i}\s*\]", body):
                target = decl.group(1)
            elif size:
                for name, sz, d_start, d_end, scope_end in arrays:
                    if sz == int(size.group(1)) and d_end < m.start() < scope_end \
                            and re.search(rf"\b{re.escape(name)}\s*\[\s*{i}\s*\]", body):
                        target = name
        if target is None:
            continue
        t = re.escape(target)
        use = re.search(rf"(?<![\w$.]){t}\s*(?:\[\s*{i}\s*\]|\.(?:get|charAt)\s*\(\s*{i}\s*\))", body)
        if not use or re.search(r"\bbreak\b|\bif\b", body[:use.start()]):
            continue
        out.append({
            "bug_type":         "Index / Boundary Error",
            "severity":         "Medium" if language == "JavaScript" else "High",
            "line_number":      line_of(masked, m.start()),
            "message":          f"Off-by-one: loop uses '{i} <= {bound}', so '{target}[{i}]' is out of bounds on the last pass.",
            "description":      f"Indexes of '{target}' run from 0 to length - 1, but the loop also visits "
                                f"index {bound}.",
            "source":           "static",
            "certainty":        "confirmed" if language == "Java" else "potential",
            "exception_name":   {"Java": "ArrayIndexOutOfBoundsException", "C": "Undefined behaviour",
                                 "JavaScript": "undefined value"}[language],
            "root_cause":       "Loop condition uses <= instead of <.",
            "detection_method": "constant-propagation",
            "fix_hint":         f"Use '{i} < {bound}'.",
        })
    return out


# ── Infinite loops ────────────────────────────────────────────────────────────

def find_infinite_loops(code: str, language: str) -> list[dict]:
    masked = mask_code(code, language)
    out = []
    for m in re.finditer(r"\bwhile\s*\(\s*(?:true|1)\s*\)\s*\{|\bfor\s*\(\s*;\s*;\s*\)\s*\{", masked):
        body = masked[m.end():match_brace(masked, m.end() - 1)]
        if re.search(r"\b(?:break|return|throw|goto|yield|await)\b|\bexit\s*\(|process\.exit", body):
            continue
        out.append(_loop_finding(line_of(masked, m.start()), "the loop has no break, return or exit."))
    for m in re.finditer(r"\bwhile\s*\(\s*(\w+)\s*(?:<=?|>=?|!==?|===?)\s*(\w+)\s*\)\s*\{", masked):
        if re.search(r"\bdo\s*\{[^{}]*\}\s*$", masked[:m.start()]):
            continue
        body = masked[m.end():match_brace(masked, m.end() - 1)]
        names = [x for x in m.groups() if not x[0].isdigit()]
        if not names or re.search(r"\b(?:break|return|throw|goto|yield|await)\b|\bexit\s*\(", body):
            continue
        changed = any(re.search(
            rf"(?<![\w.]){re.escape(x)}\s*(?:\+\+|--|(?:[-+*/%&|^]|<<|>>)?=(?!=))|(?:\+\+|--|&)\s*{re.escape(x)}\b",
            body) for x in names)
        declared_local = all(re.search(rf"\b{re.escape(x)}\s*(?:=|\+\+|,|;|\))", masked[:m.start()])
                             for x in names)
        # Calls could change a field or captured variable: only trust call-free updates.
        own_calls = {f["name"] for f in functions(masked, language)}
        calls_own = any(c in own_calls for c in re.findall(r"(\w+)\s*\(", body))
        if not changed and declared_local and not calls_own:
            out.append(_loop_finding(
                line_of(masked, m.start()),
                f"{' / '.join(names)} in the condition never changes inside the loop."))
    return out


def _loop_finding(line: int, why: str) -> dict:
    return {
        "bug_type":         "Logical Error",
        "severity":         "High",
        "line_number":      line,
        "message":          f"Potential infinite loop: {why}",
        "description":      "Nothing in the loop body can make it stop, so the program will hang.",
        "source":           "static",
        "certainty":        "potential",
        "exception_name":   "N/A — program hangs",
        "root_cause":       "Loop has no reachable exit.",
        "detection_method": "heuristic",
        "fix_hint":         "Update the loop variable inside the body or add a break condition.",
    }


def shared_checks(code: str, language: str) -> list[dict]:
    """All brace-language checks; one failing check never hides the others."""
    from utils.logger import get_logger
    from analyzers.logical_bugs import find_logical_arithmetic_bugs
    out = []
    for check in (find_division_by_zero, find_null_dereference,
                  find_array_bounds, find_infinite_loops):
        try:
            out += check(code, language)
        except Exception as e:
            get_logger("analyzer.patterns").error(f"{check.__name__} ({language}): {e}")
    try:
        out += find_logical_arithmetic_bugs(code, language)
    except Exception as e:
        get_logger("analyzer.patterns").error(f"find_logical_arithmetic_bugs ({language}): {e}")
    return out
