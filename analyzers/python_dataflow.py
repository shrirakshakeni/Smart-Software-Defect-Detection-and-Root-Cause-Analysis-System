# analyzers/python_dataflow.py
#
# AST-based data-flow analysis for Python (Stage D).
#
# A small abstract interpreter walks every function and the module body in
# execution order, tracking what each variable may hold. It understands
# branches, guards (if / and / or / ternary / early return), loops and
# try/except, so guarded code is not reported.
#
# Detects:
#   1. Division by zero   - literal, variable, len()/count(), and zero passed
#                           as an argument to a function that divides by it
#   2. None dereference   - attribute / subscript on a None value
#   3. Index / key errors - constant index outside a known sequence,
#                           access to an empty collection, off-by-one loops
#   4. Type errors        - str + number, comparing input() with a number,
#                           wrong number of call arguments
#   5. Non-termination    - while loops that cannot end, recursion with no base
#   6. Names assigned on only some paths (check_conditional_assignments)
#
# User code is never executed.

import ast
import builtins

# Abstract values are frozensets of atoms:
#   ("num", v)  ("none",)  ("str",)  ("seq", n)  ("dict", n)
#   ("len", key)  ("count",)  ("get",)  ("param", name)  ("safe",)  ("unk",)
UNK  = frozenset({("unk",)})
SAFE = frozenset({("safe",)})

_PURE_CALLS = {"len", "print", "sum", "max", "min", "sorted", "str", "repr", "list",
               "tuple", "set", "any", "all", "enumerate", "zip", "range", "type",
               "isinstance", "id", "bool", "abs", "map", "filter", "reversed"}

_CATCHES = {
    "div":   {"ZeroDivisionError", "ArithmeticError", "Exception", "BaseException"},
    "none":  {"AttributeError", "TypeError", "Exception", "BaseException"},
    "index": {"IndexError", "KeyError", "LookupError", "Exception", "BaseException"},
    "type":  {"TypeError", "Exception", "BaseException"},
}


def _key(node: ast.AST) -> str | None:
    """State key for `name` or `a.b.c`; None for anything else."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _key(node.value)
        return f"{base}.{node.attr}" if base else None
    return None


def _is_zero(atom) -> bool:
    return atom[0] == "num" and atom[1] == 0


def _join(*states):
    """Join states from alternative paths; None means 'path not reachable'."""
    live = [s for s in states if s is not None]
    if not live:
        return None
    out = {}
    for k in set().union(*live):
        vals = [s.get(k, UNK) for s in live]
        out[k] = frozenset().union(*vals)
    return out


def _assigned_keys(nodes) -> set[str]:
    """Names / attributes written (or mutated by subscript) anywhere in nodes."""
    out = set()
    for root in nodes:
        for n in ast.walk(root):
            if isinstance(n, (ast.Name, ast.Attribute)) and isinstance(n.ctx, (ast.Store, ast.Del)):
                k = _key(n)
                if k:
                    out.add(k)
            elif isinstance(n, ast.Subscript) and isinstance(n.ctx, (ast.Store, ast.Del)):
                k = _key(n.value)
                if k:
                    out.add(k)
            elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
                k = _key(n.func.value)
                if k:
                    out.add(k)
    return out


class _Function:
    """Summary of a module-level function, used for call-site checks."""

    def __init__(self, node):
        self.node = node
        self.params = [a.arg for a in node.args.posonlyargs + node.args.args]
        n_def = len(node.args.defaults)
        self.defaults = dict(zip(self.params[len(self.params) - n_def:], node.args.defaults))
        self.div_params: dict[str, int] = {}      # param -> line that divides by it
        self.len_params: dict[str, int] = {}      # param -> line dividing by len(param)
        self.none_params: dict[str, int] = {}     # param -> line dereferencing it


class _Analyzer:
    def __init__(self, tree, lines):
        self.tree = tree
        self.lines = lines
        self.findings: list[dict] = []
        self.functions: dict[str, _Function] = {}
        self.current: _Function | None = None
        self.suppress: list[set[str]] = []
        self.quiet = False

    # ── Driver ────────────────────────────────────────────────────────────────

    def run(self):
        counts: dict[str, int] = {}
        for n in ast.walk(self.tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                counts[n.name] = counts.get(n.name, 0) + 1
        rebound = {n.id for n in ast.walk(self.tree)
                   if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        for n in self.tree.body:
            if isinstance(n, ast.FunctionDef) and counts[n.name] == 1 and n.name not in rebound:
                self.functions[n.name] = _Function(n)

        self.globals_written = {n for g in ast.walk(self.tree)
                                if isinstance(g, ast.Global) for n in g.names}
        # Module-level literals that are set once and never modified.
        stores: dict[str, int] = {}
        for n in ast.walk(self.tree):
            if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load):
                stores[n.id] = stores.get(n.id, 0) + 1
        mutated = {k for n in ast.walk(self.tree) if isinstance(n, ast.Subscript)
                   and not isinstance(n.ctx, ast.Load) for k in (_key(n.value),) if k}
        mutated |= {k for n in ast.walk(self.tree) if isinstance(n, ast.Call)
                    and isinstance(n.func, ast.Attribute) for k in (_key(n.func.value),) if k}
        self.constants = {}
        for n in self.tree.body:
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
                name = n.targets[0].id
                v = self._eval(n.value, {})
                if stores[name] == 1 and name not in mutated | self.globals_written \
                        and all(a[0] in ("num", "seq", "dict") for a in v):
                    self.constants[name] = v

        # Summaries first (repeat so that f -> g -> h chains propagate).
        self.quiet = True
        for _ in range(3):
            for fn in self.functions.values():
                self._run_function(fn.node, fn)
        self.quiet = False

        self._block(self.tree.body, {})
        for n in ast.walk(self.tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                fn = self.functions.get(n.name)
                self._run_function(n, fn if fn and fn.node is n else None)
                self._check_recursion(n)
        self._check_loops()
        return self.findings

    def _run_function(self, node, summary):
        self.current = summary
        args = node.args
        names = [a.arg for a in args.posonlyargs + args.args + args.kwonlyargs]
        state = dict(self.constants)
        state.update({p: (frozenset({("param", p)}) if summary else UNK) for p in names})
        for extra in (args.vararg, args.kwarg):
            if extra:
                state[extra.arg] = UNK
        saved, self.suppress = self.suppress, []
        self._block(node.body, state)
        self.suppress = saved
        self.current = None

    # ── Reporting ─────────────────────────────────────────────────────────────

    def _suppressed(self, kind: str) -> bool:
        return any(kinds & _CATCHES[kind] for kinds in self.suppress)

    def _report(self, kind, line, bug_type, certainty, message, description,
                exception, root_cause, fix_hint, severity=None):
        if self.quiet or self._suppressed(kind):
            return
        self.findings.append({
            "bug_type":         bug_type,
            "severity":         severity or ("High" if certainty == "confirmed" else "Medium"),
            "line_number":      line,
            "message":          message,
            "description":      description,
            "source":           "static",
            "certainty":        certainty,
            "exception_name":   exception,
            "root_cause":       root_cause,
            "detection_method": "ast-dataflow",
            "fix_hint":         fix_hint,
        })

    def _report_div(self, line, divisor, certainty, extra, guard):
        confirmed = certainty == "confirmed"
        self._report(
            "div", line, "Runtime Error", certainty,
            f"{'Division by zero' if confirmed else 'Potential division by zero'}: "
            f"divisor `{divisor}` {'is' if confirmed else 'may be'} 0 — ZeroDivisionError at runtime.",
            f"{extra} Python raises ZeroDivisionError when the divisor is 0. {guard}",
            "ZeroDivisionError", f"Unguarded division by `{divisor}`, which can be zero.", guard)

    # ── Evaluation ────────────────────────────────────────────────────────────

    def _eval(self, node, state) -> frozenset:
        if isinstance(node, ast.Constant):
            v = node.value
            if v is None:
                return frozenset({("none",)})
            if isinstance(v, (bool, int, float)):
                return frozenset({("num", v)})
            if isinstance(v, str):
                return frozenset({("str",)})
            return UNK
        if isinstance(node, ast.JoinedStr):
            return frozenset({("str",)})
        if isinstance(node, (ast.List, ast.Tuple)):
            if any(isinstance(e, ast.Starred) for e in node.elts):
                return UNK
            return frozenset({("seq", len(node.elts))})
        if isinstance(node, ast.Dict):
            return frozenset({("dict", len(node.keys))}) if all(node.keys) else UNK
        if isinstance(node, (ast.Name, ast.Attribute)):
            k = _key(node)
            return state.get(k, UNK) if k else UNK
        if isinstance(node, ast.IfExp):
            return self._eval(node.body, state) | self._eval(node.orelse, state)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            v = self._eval(node.operand, state)
            return frozenset(("num", -a[1]) if a[0] == "num" else ("unk",) for a in v)
        if isinstance(node, ast.BinOp):
            return self._eval_binop(node, state)
        if isinstance(node, ast.Call):
            return self._eval_call(node, state)
        return UNK

    def _eval_binop(self, node, state):
        left, right = self._eval(node.left, state), self._eval(node.right, state)
        if len(left) == len(right) == 1:
            (a,), (b,) = left, right
            if a[0] == b[0] == "num":
                try:
                    if isinstance(node.op, ast.Add):
                        return frozenset({("num", a[1] + b[1])})
                    if isinstance(node.op, ast.Sub):
                        return frozenset({("num", a[1] - b[1])})
                    if isinstance(node.op, ast.Mult) and abs(a[1]) < 1e9 and abs(b[1]) < 1e9:
                        return frozenset({("num", a[1] * b[1])})
                except (OverflowError, ValueError):
                    return UNK
            if a[0] == b[0] == "str" and isinstance(node.op, ast.Add):
                return frozenset({("str",)})
        return UNK

    def _eval_call(self, node, state):
        f = node.func
        if isinstance(f, ast.Name) and f.id not in self.functions:
            if f.id == "len" and len(node.args) == 1:
                vals = self._eval(node.args[0], state)
                if vals and all(a[0] in ("seq", "dict") for a in vals):
                    return frozenset(("num", a[1]) for a in vals)
                k = _key(node.args[0])
                if vals == SAFE:
                    return SAFE
                return frozenset({("len", k)})
            if f.id in ("input", "str", "repr") :
                return frozenset({("str",)})
            if f.id in ("list", "tuple") and not node.args:
                return frozenset({("seq", 0)})
            if f.id == "dict" and not node.args and not node.keywords:
                return frozenset({("dict", 0)})
        if isinstance(f, ast.Attribute):
            if f.attr == "count" and node.args:
                return frozenset({("count",)})
            if f.attr == "get" and len(node.args) == 1 and not node.keywords:
                return frozenset({("get",)})
        return UNK

    # ── Guards ────────────────────────────────────────────────────────────────

    def _refine(self, test, state, truth: bool) -> dict:
        """State after `test` evaluated to `truth`."""
        state = dict(state)
        if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
            return self._refine(test.operand, state, not truth)
        if isinstance(test, ast.BoolOp):
            if isinstance(test.op, ast.And) == truth:
                for v in test.values:
                    state = self._refine(v, state, truth)
            else:
                # We do not know which operand decided: forget what they mention.
                for v in test.values:
                    for n in ast.walk(v):
                        k = _key(n)
                        if k:
                            state[k] = UNK
            return state
        if isinstance(test, ast.NamedExpr):
            state[test.target.id] = SAFE if truth else UNK
            return state

        key = _key(test)
        if key:
            state[key] = SAFE if truth else state.get(key, UNK)
            return state

        if isinstance(test, ast.Call):
            # len(x) truthy, isinstance(x, T), x.strip(), custom checks ...
            for n in ast.walk(test):
                k = _key(n)
                if k:
                    state[k] = SAFE if truth else UNK
            return state

        if isinstance(test, ast.Compare) and len(test.ops) == 1:
            op, left, right = test.ops[0], test.left, test.comparators[0]
            target = left
            is_len = (isinstance(left, ast.Call) and isinstance(left.func, ast.Name)
                      and left.func.id == "len" and len(left.args) == 1)
            if is_len:
                target = left.args[0]
            k = _key(target)
            if k and isinstance(op, (ast.Is, ast.IsNot, ast.Eq, ast.NotEq)) \
                    and isinstance(right, ast.Constant):
                equal = isinstance(op, (ast.Is, ast.Eq)) == truth
                v = right.value
                if v is None:
                    cur = frozenset(a for a in state.get(k, UNK)
                                    if a[0] not in ("none", "get", "param"))
                    state[k] = frozenset({("none",)}) if equal else (cur or SAFE)
                elif v == 0 and not isinstance(v, str):
                    if equal:
                        state[k] = frozenset({("seq", 0)} if is_len else {("num", 0)})
                    else:
                        state[k] = SAFE
                else:
                    state[k] = SAFE if equal else UNK
                return state

        # Any other comparison: treat mentioned values as validated.
        for n in ast.walk(test):
            k = _key(n)
            if k:
                state[k] = SAFE
        return state

    # ── Expression checks ─────────────────────────────────────────────────────

    def _check(self, node, state):
        """Check an expression for defects, honouring short-circuit guards."""
        if node is None:
            return
        if isinstance(node, ast.BoolOp):
            st = state
            for v in node.values:
                self._check(v, st)
                st = self._refine(v, st, isinstance(node.op, ast.And))
            return
        if isinstance(node, ast.IfExp):
            self._check(node.test, state)
            self._check(node.body, self._refine(node.test, state, True))
            self._check(node.orelse, self._refine(node.test, state, False))
            return
        if isinstance(node, ast.Lambda):
            inner = dict(state)
            for a in node.args.args:
                inner[a.arg] = UNK
            for k in inner:      # runs later: captured values may have changed
                inner[k] = UNK
            self._check(node.body, inner)
            return
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            inner = dict(state)
            for gen in node.generators:
                self._check(gen.iter, inner)
                for k in _assigned_keys([gen.target]):
                    inner[k] = UNK
                for cond in gen.ifs:
                    self._check(cond, inner)
                    inner = self._refine(cond, inner, True)
            if isinstance(node, ast.DictComp):
                self._check(node.key, inner)
                self._check(node.value, inner)
            else:
                self._check(node.elt, inner)
            return

        if isinstance(node, ast.BinOp):
            self._check_binop(node, state)
        elif isinstance(node, ast.Compare):
            self._check_compare(node, state)
        elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
            self._check_none(node, node.value, f".{node.attr}", state)
        elif isinstance(node, ast.Subscript):
            self._check_subscript(node, state)
        elif isinstance(node, ast.Call):
            self._check_call(node, state)

        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.expr, ast.keyword, ast.FormattedValue, ast.Slice)):
                self._check(child.value if isinstance(child, ast.keyword) else child, state)

        if isinstance(node, ast.NamedExpr):
            state[node.target.id] = self._eval(node.value, state)
        if isinstance(node, ast.Call):
            self._call_effects(node, state)

    def _check_binop(self, node, state):
        if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)):
            if isinstance(node.op, ast.Mod) and (
                    ("str",) in self._eval(node.left, state)):
                return       # string formatting
            self._check_division(node.lineno, node.right, state)

        left, right = self._eval(node.left, state), self._eval(node.right, state)
        self._check_operand_types(node, left, right, state)

    def _check_operand_types(self, node, left, right, state):
        def all_kind(vals, kind):
            return bool(vals) and all(a[0] == kind for a in vals)

        l_str, r_str = all_kind(left, "str"), all_kind(right, "str")
        l_num = all_kind(left, "num") or all_kind(left, "len")
        r_num = all_kind(right, "num") or all_kind(right, "len")
        l_none, r_none = all_kind(left, "none"), all_kind(right, "none")
        op = node.op
        bad = False
        if isinstance(op, ast.Add):
            bad = (l_str and r_num) or (l_num and r_str)
        elif isinstance(op, (ast.Sub, ast.Div, ast.FloorDiv, ast.Pow)):
            bad = (l_str and (r_num or r_str)) or (r_str and l_num)
        if isinstance(op, (ast.Add, ast.Sub, ast.Mult, ast.Div)) and (
                (l_none and (r_num or r_str)) or (r_none and (l_num or l_str))):
            self._report(
                "type", node.lineno, "Runtime Error", "confirmed",
                "TypeError: arithmetic with a value that may be None (NoneType operand).",
                "One operand of this expression is None, so the operation raises TypeError.",
                "TypeError", "None used in an arithmetic expression.",
                "Give the variable a real value before using it in a calculation.")
            return
        if bad:
            self._report(
                "type", node.lineno, "Type Error", "confirmed",
                "TypeError: a string and a number are combined without conversion.",
                "Python does not convert between str and numbers automatically. "
                "Remember that input() always returns a string.",
                "TypeError", "Mismatched operand types (str and number).",
                "Convert explicitly: use int(...) / float(...) for arithmetic, "
                "or str(...) / an f-string for text.")

    def _check_compare(self, node, state):
        operands = [node.left] + node.comparators
        for i, op in enumerate(node.ops):
            if not isinstance(op, (ast.Lt, ast.Gt, ast.LtE, ast.GtE)):
                continue
            a, b = self._eval(operands[i], state), self._eval(operands[i + 1], state)
            kinds = {x[0] for x in a}, {x[0] for x in b}
            if kinds in (({"str"}, {"num"}), ({"num"}, {"str"})):
                self._report(
                    "type", node.lineno, "Type Error", "confirmed",
                    "TypeError: a string is compared with a number.",
                    "Ordering comparisons between str and numbers raise TypeError. "
                    "input() returns a string, so convert it first.",
                    "TypeError", "Comparison between str and number.",
                    "Convert the value first, e.g. int(input(...)).")

    def _check_division(self, line, divisor, state):
        text = ast.unparse(divisor)
        vals = self._eval(divisor, state)
        if not vals:
            return
        if all(_is_zero(a) for a in vals):
            self._report_div(line, text, "confirmed", f"`{text}` is 0 at this point.",
                             f"Check `if {text} != 0:` before dividing.")
            return
        if any(_is_zero(a) for a in vals):
            self._report_div(line, text, "potential", f"`{text}` is 0 on at least one path.",
                             f"Check `if {text} != 0:` before dividing.")
            return
        for a in vals:
            if a[0] == "len":
                if a[1] and state.get(a[1]) == SAFE:
                    continue
                if self.current and a[1] in self.current.params \
                        and state.get(a[1]) == frozenset({("param", a[1])}) \
                        and not self._suppressed("div"):
                    self.current.len_params.setdefault(a[1], line)
                self._report_div(line, text, "potential",
                                 "If the collection is empty, its length is 0.",
                                 "Check that the collection is not empty before dividing.")
            elif a[0] == "count":
                self._report_div(line, text, "potential",
                                 ".count() returns 0 when nothing matches.",
                                 "Check that the count is greater than 0 before dividing.")
            elif a[0] == "param" and self.current and not self._suppressed("div"):
                self.current.div_params.setdefault(a[1], line)

    def _check_none(self, node, base, what, state):
        k = _key(base)
        if not k:
            return
        vals = state.get(k, UNK)
        if vals and all(a[0] == "none" for a in vals):
            certainty, extra = "confirmed", f"'{k}' is None at this point."
        elif ("none",) in vals:
            certainty, extra = "potential", f"'{k}' is None on at least one path."
        elif ("get",) in vals:
            certainty, extra = "potential", f"'{k}' comes from .get() and is None when the key is missing."
        else:
            if self.current and not self._suppressed("none"):
                for a in vals:
                    if a[0] == "param":
                        self.current.none_params.setdefault(a[1], node.lineno)
            return
        exc = "AttributeError" if what.startswith(".") else "TypeError"
        self._report(
            "none", node.lineno, "Null Reference", certainty,
            f"{exc} / NoneType dereference: '{k}{what}' is used while '{k}' "
            f"{'is' if certainty == 'confirmed' else 'may be'} None.",
            f"{extra} Using it here raises {exc}.",
            f"{exc}: 'NoneType' object ...", f"NoneType dereference on '{k}'.",
            f"Check `if {k} is not None:` before using it.")

    def _check_subscript(self, node, state):
        self._check_none(node, node.value, "[...]", state)
        vals = self._eval(node.value, state)
        name = _key(node.value) or "collection"
        idx = node.slice
        if isinstance(idx, ast.Slice) or not vals:
            return
        store = not isinstance(node.ctx, ast.Load)
        if all(a == ("dict", 0) for a in vals) and not store:
            self._report(
                "index", node.lineno, "Index / Boundary Error", "confirmed",
                f"KeyError: '{name}' is an empty dictionary (empty collection index).",
                f"'{name}' has no keys when this line runs.", "KeyError",
                f"Lookup in empty dictionary '{name}'.",
                f"Add the key first or use {name}.get(key, default).")
        elif all(a[0] == "seq" for a in vals):
            i = self._eval(idx, state)
            nums = [a[1] for a in i if a[0] == "num"]
            if len(i) == 1 and nums and isinstance(nums[0], int):
                if all(nums[0] >= a[1] or nums[0] < -a[1] for a in vals):
                    n = max(a[1] for a in vals)
                    self._report(
                        "index", node.lineno, "Index / Boundary Error", "confirmed",
                        f"IndexError: index {nums[0]} is outside '{name}', which has {n} element(s)"
                        f"{' (empty)' if n == 0 else ''}.",
                        (f"'{name}' is empty, so any index is invalid." if n == 0 else
                         f"Valid indexes for '{name}' are 0 to {n - 1}."),
                        "IndexError", f"Index out of range on '{name}'.",
                        f"Check `if len({name}) > {max(nums[0], 0)}:` or use a valid index.")
            elif all(a[1] == 0 for a in vals):
                self._report(
                    "index", node.lineno, "Index / Boundary Error", "confirmed",
                    f"IndexError: '{name}' is an empty collection.",
                    f"'{name}' has no elements when this line runs.", "IndexError",
                    f"Subscript on empty collection '{name}'.",
                    f"Check `if {name}:` before indexing.")

    # ── Calls ─────────────────────────────────────────────────────────────────

    def _check_call(self, node, state):
        if not isinstance(node.func, ast.Name) or node.func.id not in self.functions:
            return
        fn = self.functions[node.func.id]
        a = fn.node.args
        if any(isinstance(x, ast.Starred) for x in node.args) \
                or any(k.arg is None for k in node.keywords) or fn.node.decorator_list:
            return

        given = {}
        for p, arg in zip(fn.params, node.args):
            given[p] = arg
        for kw in node.keywords:
            given[kw.arg] = kw.value

        missing = [p for p in fn.params if p not in given and p not in fn.defaults]
        too_many = len(node.args) > len(fn.params) and not a.vararg
        if missing or too_many:
            detail = (f"missing argument(s): {', '.join(missing)}" if missing else
                      f"takes {len(fn.params)} argument(s) but {len(node.args)} given")
            self._report(
                "type", node.lineno, "Type Error", "confirmed",
                f"TypeError: call to '{fn.node.name}()' {detail}.",
                f"'{fn.node.name}' is defined on line {fn.node.lineno} with parameters "
                f"({', '.join(fn.params)}).", "TypeError",
                "Call does not match the function signature.",
                f"Call {fn.node.name}({', '.join(fn.params)}).")

        def vals(p):
            if p in given:
                return self._eval(given[p], state)
            return self._eval(fn.defaults[p], {}) if p in fn.defaults else UNK

        for p, line in fn.div_params.items():
            v = vals(p)
            if v and all(_is_zero(x) for x in v):
                self._report_div(
                    line, p, "confirmed",
                    f"The call to '{fn.node.name}()' on line {node.lineno} passes 0 for '{p}'.",
                    f"Check `if {p} != 0:` before dividing.")
            elif any(_is_zero(x) for x in v):
                self._report_div(
                    line, p, "potential",
                    f"The call to '{fn.node.name}()' on line {node.lineno} may pass 0 for '{p}'.",
                    f"Check `if {p} != 0:` before dividing.")
            elif self.current:
                for x in v:
                    if x[0] == "param" and not self._suppressed("div"):
                        self.current.div_params.setdefault(x[1], node.lineno)
        for p, line in fn.len_params.items():
            v = vals(p)
            if v and all(x in (("seq", 0), ("dict", 0)) for x in v):
                self._report_div(
                    line, f"len({p})", "confirmed",
                    f"The call to '{fn.node.name}()' on line {node.lineno} passes an empty collection.",
                    f"Check `if {p}:` before dividing.")
        for p, line in fn.none_params.items():
            v = vals(p)
            if v and all(x[0] == "none" for x in v):
                self._report(
                    "none", line, "Null Reference", "confirmed",
                    f"NoneType dereference: '{p}' is None for the call on line {node.lineno}.",
                    f"'{fn.node.name}()' uses '{p}' without checking it, and line "
                    f"{node.lineno} passes None.", "AttributeError / TypeError",
                    f"None passed for parameter '{p}'.",
                    f"Check `if {p} is not None:` inside '{fn.node.name}'.")

    def _call_effects(self, node, state):
        """Calls may mutate collections they receive or are invoked on."""
        f = node.func
        if isinstance(f, ast.Attribute):
            k = _key(f.value)
            if k and any(a[0] in ("seq", "dict") for a in state.get(k, UNK)) \
                    and f.attr not in ("index", "count", "get", "keys", "values", "items", "copy"):
                state[k] = UNK
        if isinstance(f, ast.Name) and f.id in _PURE_CALLS and f.id not in self.functions:
            return
        for arg in list(node.args) + [kw.value for kw in node.keywords]:
            k = _key(arg)
            if k and any(a[0] in ("seq", "dict") for a in state.get(k, UNK)):
                state[k] = UNK
        # A method may change its object's attributes; a function may change globals.
        for k in list(state):
            if "." in k or k in self.globals_written:
                state[k] = UNK

    # ── Statements ────────────────────────────────────────────────────────────

    def _block(self, stmts, state):
        """Run statements; return the resulting state or None if control leaves."""
        for s in stmts:
            if state is None:
                return None
            state = self._stmt(s, state)
        return state

    def _bind(self, target, value, state):
        if isinstance(target, (ast.Name, ast.Attribute)):
            k = _key(target)
            if k:
                for other in [o for o in state if o.startswith(k + ".")]:
                    state[other] = UNK
                state[k] = self._eval(value, state) if value is not None else UNK
        elif isinstance(target, (ast.Tuple, ast.List)):
            elts = None
            if isinstance(value, (ast.Tuple, ast.List)) and len(value.elts) == len(target.elts) \
                    and not any(isinstance(e, ast.Starred) for e in value.elts + target.elts):
                elts = [self._eval(v, state) for v in value.elts]
            for i, t in enumerate(target.elts):
                k = _key(t)
                if k:
                    state[k] = elts[i] if elts else UNK
                elif isinstance(t, (ast.Tuple, ast.List, ast.Starred)):
                    for n in _assigned_keys([t]):
                        state[n] = UNK
        elif isinstance(target, ast.Subscript):
            self._check(target, state)
            k = _key(target.value)
            if k:
                state[k] = UNK

    def _stmt(self, s, state):
        if isinstance(s, ast.Assign):
            self._check(s.value, state)
            for t in s.targets:
                self._bind(t, s.value, state)
        elif isinstance(s, ast.AnnAssign):
            if s.value is not None:
                self._check(s.value, state)
                self._bind(s.target, s.value, state)
        elif isinstance(s, ast.AugAssign):
            self._check(s.value, state)
            fake = ast.copy_location(ast.BinOp(left=s.target, op=s.op, right=s.value), s)
            if isinstance(s.op, (ast.Div, ast.FloorDiv, ast.Mod)):
                self._check_division(s.lineno, s.value, state)
            self._check_operand_types(fake, self._eval(s.target, state),
                                      self._eval(s.value, state), state)
            k = _key(s.target) or (_key(s.target.value) if isinstance(s.target, ast.Subscript) else None)
            if k:
                state[k] = self._eval(fake, state)
        elif isinstance(s, ast.Expr):
            self._check(s.value, state)
            if self._exits(s.value):
                return None
        elif isinstance(s, ast.Return):
            self._check(s.value, state)
            return None
        elif isinstance(s, ast.Raise):
            self._check(s.exc, state)
            return None
        elif isinstance(s, (ast.Break, ast.Continue)):
            return None
        elif isinstance(s, ast.Assert):
            self._check(s.test, state)
            return self._refine(s.test, state, True)
        elif isinstance(s, ast.Delete):
            for t in s.targets:
                k = _key(t) or (_key(t.value) if isinstance(t, ast.Subscript) else None)
                if k:
                    state[k] = UNK
        elif isinstance(s, (ast.Global, ast.Nonlocal)):
            for n in s.names:
                state[n] = UNK
        elif isinstance(s, ast.If):
            self._check(s.test, state)
            then = self._block(s.body, self._refine(s.test, state, True))
            other = self._block(s.orelse, self._refine(s.test, state, False))
            return _join(then, other)
        elif isinstance(s, ast.While):
            return self._loop(s, state, test=s.test)
        elif isinstance(s, (ast.For, ast.AsyncFor)):
            self._check(s.iter, state)
            return self._loop(s, state, target=s.target)
        elif isinstance(s, (ast.With, ast.AsyncWith)):
            for item in s.items:
                self._check(item.context_expr, state)
                if item.optional_vars is not None:
                    self._bind(item.optional_vars, None, state)
            return self._block(s.body, state)
        elif isinstance(s, (ast.Try, getattr(ast, "TryStar", ast.Try))):
            return self._try(s, state)
        elif isinstance(s, ast.Match):
            self._check(s.subject, state)
            ends = []
            for case in s.cases:
                st = dict(state)
                for k in _assigned_keys([case.pattern]):
                    st[k] = UNK
                ends.append(self._block(case.body, st))
            return _join(dict(state), *ends)
        elif isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            state[s.name] = UNK
        return state

    def _loop(self, s, state, test=None, target=None):
        written = _assigned_keys([s])
        entry = dict(state)
        for k in written:
            entry[k] = UNK
        if test is not None:
            self._check(test, entry)
            body_state = self._refine(test, entry, True)
        else:
            body_state = dict(entry)
            it = _key(s.iter)
            if it:
                body_state[it] = SAFE      # the body only runs when non-empty
        self._block(s.body, body_state)
        forever = isinstance(test, ast.Constant) and bool(test.value)
        if forever and not self._has_break(s):
            return None
        after = dict(entry)
        if s.orelse:
            after = _join(after, self._block(s.orelse, dict(entry)))
        return after

    def _try(self, s, state):
        caught = set()
        for h in s.handlers:
            if h.type is None:
                caught.add("BaseException")
            else:
                types = h.type.elts if isinstance(h.type, ast.Tuple) else [h.type]
                for t in types:
                    caught.add(t.id if isinstance(t, ast.Name) else getattr(t, "attr", ""))
        before = dict(state)
        self.suppress.append(caught)
        end = self._block(s.body, dict(state))
        self.suppress.pop()
        if end is not None and s.orelse:
            end = self._block(s.orelse, end)
        for k in _assigned_keys(s.body):
            before[k] = UNK
        ends = [end]
        for h in s.handlers:
            st = dict(before)
            if h.name:
                st[h.name] = UNK
            ends.append(self._block(h.body, st))
        out = _join(*ends)
        if s.finalbody:
            fin = self._block(s.finalbody, out if out is not None else dict(before))
            return fin if out is not None else None
        return out

    # ── Non-termination ───────────────────────────────────────────────────────

    @staticmethod
    def _exits(expr) -> bool:
        if not isinstance(expr, ast.Call):
            return False
        f = expr.func
        return (isinstance(f, ast.Name) and f.id in ("exit", "quit")) or \
               (isinstance(f, ast.Attribute) and f.attr in ("exit", "_exit"))

    @staticmethod
    def _has_break(loop) -> bool:
        """True if the loop body contains a break that belongs to this loop."""
        stack = list(loop.body)
        while stack:
            n = stack.pop()
            if isinstance(n, ast.Break):
                return True
            if isinstance(n, (ast.For, ast.AsyncFor, ast.While)):
                stack.extend(n.orelse)
                continue
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                continue
            stack.extend(ast.iter_child_nodes(n))
        return False

    def _check_loops(self):
        # A loop inside `try`, or containing one, may end through an exception.
        in_try = {id(x) for t in ast.walk(self.tree) if isinstance(t, ast.Try)
                  for b in t.body for x in ast.walk(b) if isinstance(x, ast.While)}
        for n in ast.walk(self.tree):
            if isinstance(n, ast.While) and id(n) not in in_try:
                self._check_while(n)
            elif isinstance(n, ast.For):
                self._check_off_by_one(n)

    def _check_while(self, loop):
        leaves = self._has_break(loop)
        for c in ast.walk(loop):
            if isinstance(c, (ast.Return, ast.Raise, ast.Yield, ast.YieldFrom, ast.Await)) \
                    or self._exits(c):
                leaves = True
        if leaves:
            return
        test = loop.test
        if isinstance(test, ast.Constant) and bool(test.value):
            why = "'while True:' has no break, return, or raise."
        else:
            # Only simple conditions over plain names and constants.
            names = {x.id for x in ast.walk(test) if isinstance(x, ast.Name)}
            if not names or any(isinstance(x, (ast.Call, ast.Attribute, ast.Subscript, ast.NamedExpr))
                                for x in ast.walk(test)):
                return
            written = _assigned_keys(loop.body)
            passed = {k for x in ast.walk(loop) if isinstance(x, ast.Call)
                      and not (isinstance(x.func, ast.Name) and x.func.id in _PURE_CALLS)
                      for k in (_key(a) for a in x.args) if k}
            has_global = any(isinstance(x, ast.Global) and names & set(x.names)
                             for x in ast.walk(self.tree))
            if names & (written | passed) or has_global:
                return
            why = (f"the condition `{ast.unparse(test)}` never changes inside the loop "
                   f"({', '.join(sorted(names))} not updated).")
        self._report(
            "type", loop.lineno, "Logical Error", "potential",
            f"Potential infinite loop: {why}",
            "Nothing in the loop body can make it stop, so the program will hang.",
            "N/A — program hangs", "Loop has no reachable exit.",
            "Update the loop variable inside the body or add a break condition.",
            severity="High")

    def _check_off_by_one(self, loop):
        it = loop.iter
        if not (isinstance(loop.target, ast.Name) and isinstance(it, ast.Call)
                and isinstance(it.func, ast.Name) and it.func.id == "range" and it.args):
            return
        i = loop.target.id
        stop = it.args[0] if len(it.args) == 1 else it.args[1]
        extra = 0
        if isinstance(stop, ast.BinOp) and isinstance(stop.right, ast.Constant) \
                and isinstance(stop.right.value, int):
            if isinstance(stop.op, ast.Add):
                extra = stop.right.value
            elif isinstance(stop.op, ast.Sub):
                extra = -stop.right.value
            stop = stop.left
        if not (isinstance(stop, ast.Call) and isinstance(stop.func, ast.Name)
                and stop.func.id == "len" and stop.args):
            return
        coll = _key(stop.args[0])
        if not coll or any(isinstance(n, (ast.If, ast.IfExp, ast.Try, ast.BoolOp, ast.Break))
                           for b in loop.body for n in ast.walk(b)) \
                or coll in _assigned_keys(loop.body):
            return
        for b in loop.body:
            for n in ast.walk(b):
                if not (isinstance(n, ast.Subscript) and _key(n.value) == coll):
                    continue
                offset = None
                if isinstance(n.slice, ast.Name) and n.slice.id == i:
                    offset = 0
                elif (isinstance(n.slice, ast.BinOp) and isinstance(n.slice.op, (ast.Add, ast.Sub))
                      and isinstance(n.slice.left, ast.Name) and n.slice.left.id == i
                      and isinstance(n.slice.right, ast.Constant)
                      and isinstance(n.slice.right.value, int)):
                    offset = n.slice.right.value * (1 if isinstance(n.slice.op, ast.Add) else -1)
                if offset is not None and offset + extra > 0:
                    self._report(
                        "index", n.lineno, "Index / Boundary Error", "potential",
                        f"IndexError risk: '{ast.unparse(n)}' goes past the end of '{coll}' "
                        f"on the last iteration (off-by-one).",
                        f"The loop runs to `{ast.unparse(it.args[-1 if len(it.args) == 1 else 1])}`, "
                        f"so the index reaches len({coll}) or more.", "IndexError",
                        "Off-by-one loop bound.",
                        f"Reduce the loop bound so that the index stays below len({coll}).",
                        severity="High")
                    return

    def _check_recursion(self, fn):
        calls_self = False
        for n in ast.walk(fn):
            if n is not fn and isinstance(n, (ast.If, ast.IfExp, ast.BoolOp, ast.While, ast.For,
                                              ast.Try, ast.Match, ast.Yield, ast.Await,
                                              ast.ListComp, ast.GeneratorExp, ast.Lambda,
                                              ast.FunctionDef)):
                return
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == fn.name:
                calls_self = True
        if calls_self and fn.name in self.functions:
            self._report(
                "type", fn.lineno, "Logical Error", "confirmed",
                f"Infinite recursion: '{fn.name}' always calls itself (no base case).",
                "Every path calls the function again, so Python raises RecursionError.",
                "RecursionError", "Recursive function without a base case.",
                "Add an if-statement that returns without recursing.")


def analyze_dataflow(tree: ast.AST, code: str) -> list[dict]:
    """Return data-flow findings for a parsed module."""
    return _Analyzer(tree, code.splitlines()).run()


# ── Conditional assignment check ──────────────────────────────────────────────

class _DefiniteAssignment:
    """
    Finds names that are assigned on only some paths and then read.
    Loops are treated optimistically (assumed to run) to avoid noise.
    """

    def __init__(self, lines, scope_names):
        self.lines = lines
        self.scope_names = scope_names
        self.findings: list[dict] = []
        self.reported: set[str] = set()
        self.partial: dict[str, tuple[int, str, str, int]] = {}   # name -> (line, test, kind, depth)
        self.tests: list[str] = []

    def block(self, stmts, definite):
        for s in stmts:
            if definite is None:
                return None
            definite = self.stmt(s, definite)
        return definite

    def reads(self, node, definite):
        if node is None:
            return
        bound = set()
        for n in ast.walk(node):
            if isinstance(n, ast.comprehension):
                bound |= {x.id for x in ast.walk(n.target) if isinstance(x, ast.Name)}
            elif isinstance(n, ast.Lambda):
                bound |= {a.arg for a in n.args.args}
        for n in ast.walk(node):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id not in bound:
                self.read(n, definite)

    def read(self, n, definite):
        name = n.id
        if name in definite or name in self.reported or name not in self.partial:
            return
        line, test, kind, depth = self.partial[name]
        # A read inside a further `if` is normally tied to the same condition
        # (a flag, a mode, the value itself), so it is not reported.
        if test in self.tests or len(self.tests) > depth:
            return
        self.reported.add(name)
        src = self.lines[n.lineno - 1].strip() if n.lineno <= len(self.lines) else ""
        self.findings.append({
            "bug_type":    "Runtime Error",
            "severity":    "Medium",
            "line_number": n.lineno,
            "message":     (f"NameError risk: '{name}' is only assigned inside '{kind}' "
                            f"on line {line} and may be undefined here."),
            "description": (f"'{name}' is assigned only on some paths (see line {line}). "
                            f"On the other paths, using it on line {n.lineno} raises "
                            f"NameError / UnboundLocalError."),
            "source":           "static",
            "certainty":        "potential",
            "exception_name":   "NameError",
            "root_cause":       f"Variable '{name}' is initialised on only some paths.",
            "detection_method": "ast-dataflow",
            "fix_hint":         f"Initialise '{name}' with a default value before line {line}.",
            "original_code":    src,
        })

    def note_partial(self, before, ends, line, test, kind):
        live = [e for e in ends if e is not None]
        if not live:
            return None
        both = set.intersection(*live)
        for name in set().union(*live) - both:
            if name in self.scope_names:
                self.partial.setdefault(name, (line, test, kind, len(self.tests)))
        return both

    def targets(self, *nodes):
        return {n.id for t in nodes if t is not None for n in ast.walk(t)
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}

    def stmt(self, s, d):
        d = set(d)
        if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            d.add(s.name)
        elif isinstance(s, (ast.Import, ast.ImportFrom)):
            d |= {(a.asname or a.name.split(".")[0]) for a in s.names}
        elif isinstance(s, ast.If):
            self.reads(s.test, d)
            d |= self.targets(s.test)
            test = ast.unparse(s.test)
            self.tests.append(test)
            a = self.block(s.body, d)
            self.tests.pop()
            b = self.block(s.orelse, d)
            return self.note_partial(d, [a, b], s.lineno, test, "if")
        elif isinstance(s, (ast.For, ast.AsyncFor)):
            self.reads(s.iter, d)
            d |= self.targets(s.target)
            inner = self.block(s.body, d)
            d |= inner if inner is not None else set()
            d |= self.targets(*s.body) if inner is None else set()
            return self.block(s.orelse, d) if s.orelse else d
        elif isinstance(s, ast.While):
            self.reads(s.test, d)
            self.block(s.body, d)
            # Optimistic: names set anywhere in the loop count as assigned after it.
            d |= self.targets(*s.body)
        elif isinstance(s, (ast.With, ast.AsyncWith)):
            for i in s.items:
                self.reads(i.context_expr, d)
                d |= self.targets(i.optional_vars)
            return self.block(s.body, d)
        elif isinstance(s, (ast.Try, getattr(ast, "TryStar", ast.Try))):
            end = self.block(s.body, d)
            if end is not None:
                end = self.block(s.orelse, end)
            ends = [end]
            for h in s.handlers:
                ends.append(self.block(h.body, d | ({h.name} if h.name else set())))
            out = self.note_partial(d, ends, s.lineno, "<try>", "try")
            if s.finalbody:
                fin = self.block(s.finalbody, out if out is not None else d)
                return fin if out is not None else None
            return out
        elif isinstance(s, ast.Match):
            self.reads(s.subject, d)
            for case in s.cases:
                self.block(case.body, d | {n.id for n in ast.walk(case)
                                           if isinstance(n, ast.Name)
                                           and isinstance(n.ctx, ast.Store)})
            d |= self.targets(*[b for c in s.cases for b in c.body])
        elif isinstance(s, (ast.Return, ast.Raise)):
            self.reads(s, d)
            return None
        elif isinstance(s, (ast.Break, ast.Continue)):
            return None
        elif isinstance(s, (ast.Global, ast.Nonlocal)):
            d |= set(s.names)
        else:
            self.reads(s, d)
            d |= self.targets(s)
            if isinstance(s, ast.Expr) and _Analyzer._exits(s.value):
                return None
        return d


def check_conditional_assignments(tree: ast.AST, code: str) -> list[dict]:
    """Report variables that may be undefined because only some paths set them."""
    findings = []
    lines = code.splitlines()
    scopes = [tree] + [n for n in ast.walk(tree)
                       if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    for scope in scopes:
        names, args = set(), set()
        stack = list(scope.body)
        while stack:
            n = stack.pop()
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                continue
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                names.add(n.id)
            stack.extend(ast.iter_child_nodes(n))
        if scope is not tree:
            a = scope.args
            args = {x.arg for x in a.posonlyargs + a.args + a.kwonlyargs}
            args |= {x.arg for x in (a.vararg, a.kwarg) if x}
        else:
            names -= set(dir(builtins))
        da = _DefiniteAssignment(lines, names - args)
        da.block(scope.body, set(args))
        findings += da.findings
    return findings
