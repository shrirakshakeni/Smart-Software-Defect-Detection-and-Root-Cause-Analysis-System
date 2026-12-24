# analyzers/python_logic_rules.py
#
# Stage C: Semantic / logical-rule checks for Python.
# These rules require a successfully parsed AST.
#
# Design rules:
#  - Every finding is labelled as "potential" / "suspected" — never "confirmed".
#  - Evidence is stated explicitly: function name, variable name, operator.
#  - No finding is produced without at least two corroborating signals.
#  - Rules are conservative: they flag unusual patterns, not every occurrence.

import ast
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)


# ── Token helpers ─────────────────────────────────────────────────────────────

def _func_name_lower(node: ast.FunctionDef) -> str:
    return node.name.lower()


def _contains_word(name: str, *words) -> bool:
    n = name.lower()
    return any(w in n for w in words)


# ── Rule 1: Incorrect arithmetic in discount/reduction functions ───────────────
#
# Pattern: a function whose name suggests reducing a price (discount, reduce,
# cut, off, subtract, deduct) but its body contains `price + expr` where expr
# involves "discount" or "percent" — almost certainly should be subtraction.
#
# Evidence required:
#   1. Function name contains a "reduction" keyword.
#   2. The return/assignment expression uses `+` on the price variable.
#   3. The added operand contains a multiplication (percent calculation).

_REDUCTION_WORDS = {
    "discount", "reduce", "reduction", "deduct", "cut",
    "rebate", "off", "subtract", "minus", "savings",
}

_DISCOUNT_PARAM_WORDS = {
    "discount", "percent", "pct", "rate", "off", "rebate",
}


def _check_discount_logic(tree: ast.AST, code: str) -> list[dict]:
    findings = []
    lines = code.splitlines()

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue

        func_name = node.name.lower()
        if not _contains_word(func_name, *_REDUCTION_WORDS):
            continue

        # Collect parameter names
        params = {a.arg.lower() for a in node.args.args}

        # Does this function have a param that looks like a price / amount?
        price_params = {p for p in params
                        if _contains_word(p, "price", "amount", "cost", "total", "value")}
        discount_params = {p for p in params
                           if _contains_word(p, *_DISCOUNT_PARAM_WORDS)}

        if not price_params or not discount_params:
            # Can't identify the price/discount params — skip to avoid false positives
            continue

        # Walk the function body looking for suspicious additions
        for child in ast.walk(node):
            if not isinstance(child, ast.BinOp):
                continue
            if not isinstance(child.op, ast.Add):
                continue

            lineno = getattr(child, "lineno", 0)

            # Is one of the operands a Name that matches a price parameter?
            left_name  = child.left.id  if isinstance(child.left,  ast.Name) else None
            right_name = child.right.id if isinstance(child.right, ast.Name) else None

            price_operand    = None
            non_price_operand = None
            if left_name  and left_name.lower()  in price_params:
                price_operand = left_name
                non_price_operand = child.right
            elif right_name and right_name.lower() in price_params:
                price_operand = right_name
                non_price_operand = child.left

            if price_operand is None:
                continue

            # Does the other operand look like a percentage of the price?
            # Heuristic: it contains a Mult operation where one operand is
            # the same price variable and another is a discount variable.
            has_percent_mult = _is_percent_expression(non_price_operand,
                                                      price_params, discount_params)
            if not has_percent_mult:
                continue

            # We have enough evidence
            source_line = lines[lineno - 1].strip() if 0 < lineno <= len(lines) else ""
            # Reconstruct the fixed expression hint
            # e.g. "price + (price * discount / 100)"
            # → suggest "price - (price * discount / 100)"
            fixed_hint = source_line.replace(
                f"{price_operand} +", f"{price_operand} -", 1
            ) if source_line else "Replace '+' with '-'"

            findings.append({
                "bug_type":    "Logical Error",
                "severity":    "Medium",
                "line_number": lineno,
                "message":     (
                    f"Suspected incorrect operator in discount function '{node.name}': "
                    f"'{price_operand} + ...' should likely be '{price_operand} - ...'."
                ),
                "description": (
                    f"The function '{node.name}' is named to suggest a price reduction, "
                    f"but its body adds the percentage amount to '{price_operand}' instead "
                    f"of subtracting it. "
                    f"'price + (price * discount / 100)' increases the price; "
                    f"'price - (price * discount / 100)' applies the discount."
                ),
                "source":           "static",
                "certainty":        "potential",
                "detection_method": "semantic-rule",
                "root_cause":       (
                    "Arithmetic operator mismatch: addition used where subtraction "
                    "is expected for a discount/reduction calculation."
                ),
                "fix_hint": (
                    f"Change the return expression to use subtraction:\n"
                    f"  Incorrect:  {source_line}\n"
                    f"  Suggested:  {fixed_hint}"
                ),
                "original_code":  source_line,
                "suggested_code": fixed_hint,
            })

    return findings


def _is_percent_expression(node: ast.AST, price_params: set,
                            discount_params: set) -> bool:
    """
    Return True when the node looks like  price * discount / 100
    or any rearrangement of those three factors.
    """
    if node is None:
        return False
    names = {n.id.lower() for n in ast.walk(node) if isinstance(n, ast.Name)}
    has_price    = bool(names & price_params)
    has_discount = bool(names & discount_params)
    has_div      = any(isinstance(n, (ast.Div, ast.FloorDiv))
                       for n in ast.walk(node) if isinstance(n, ast.operator))
    has_mult     = any(isinstance(n, ast.Mult)
                       for n in ast.walk(node) if isinstance(n, ast.operator))
    # e.g. price * discount / 100  → has_mult + has_div + price name + discount name
    return has_mult and has_div and (has_price or has_discount)


# ── Rule 2: Percentage calculation sanity ────────────────────────────────────
#
# Pattern: discount / 100 where discount could exceed 100 → negative price.
# Only flagged when: function name has reduction keyword AND
# there is no clamp/min/max on the discount value.
# Severity: Low (warning).

def _check_percentage_range(tree: ast.AST, code: str) -> list[dict]:
    findings = []

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not _contains_word(node.name.lower(), *_REDUCTION_WORDS):
            continue

        params = {a.arg.lower() for a in node.args.args}
        discount_params = {p for p in params
                           if _contains_word(p, *_DISCOUNT_PARAM_WORDS)}
        if not discount_params:
            continue

        # Look for divisions by 100 involving the discount param
        for child in ast.walk(node):
            if not isinstance(child, ast.BinOp):
                continue
            if not isinstance(child.op, (ast.Div, ast.FloorDiv)):
                continue
            right = child.right
            if not (isinstance(right, ast.Constant) and right.value == 100):
                continue
            # Check whether the numerator (or its sub-expression) contains discount param
            left_names = {n.id.lower() for n in ast.walk(child.left)
                          if isinstance(n, ast.Name)}
            if not (left_names & discount_params):
                continue
            # Check whether there is a min/max/clamp on the discount param in the function
            has_clamp = _function_has_range_check(node, discount_params)
            if not has_clamp:
                lineno = getattr(child, "lineno", 0)
                findings.append({
                    "bug_type":    "Code Quality",
                    "severity":    "Low",
                    "line_number": lineno,
                    "message":     (
                        "No range check on discount value: if discount > 100, "
                        "the result will be negative or incorrect."
                    ),
                    "description": (
                        f"The discount parameter in '{node.name}' is divided by 100 "
                        "but no validation ensures it is in the expected range [0, 100]. "
                        "A discount > 100 would produce a negative or over-applied price."
                    ),
                    "source":           "static",
                    "certainty":        "potential",
                    "detection_method": "semantic-rule",
                    "root_cause":       "Missing input validation on percentage parameter.",
                    "fix_hint": (
                        "Add a guard before using the discount: "
                        "if not (0 <= discount <= 100): raise ValueError(...)"
                    ),
                })

    return findings


def _function_has_range_check(func_node: ast.FunctionDef,
                               discount_params: set) -> bool:
    """Return True if the function body contains a Compare or Call that
    looks like a range check on the discount parameter."""
    for node in ast.walk(func_node):
        if isinstance(node, ast.Compare):
            names = {n.id.lower() for n in ast.walk(node) if isinstance(n, ast.Name)}
            if names & discount_params:
                return True
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in ("min", "max", "clamp"):
                return True
    return False


# ── Rule 3: Function name contradicts its operator ───────────────────────────
#
# def add(a, b): return a - b       -> name says '+', body uses only '-'
# Fires only for an exact name and a one-line `return param <op> param`.

_NAMED_OPS = {
    "add": (ast.Add, "+"), "addition": (ast.Add, "+"),
    "subtract": (ast.Sub, "-"), "subtraction": (ast.Sub, "-"),
    "multiply": (ast.Mult, "*"), "multiplication": (ast.Mult, "*"),
    "divide": (ast.Div, "/"), "division": (ast.Div, "/"),
}


def _potential(line, message, description, root_cause, fix_hint) -> dict:
    return {
        "bug_type": "Logical Error", "severity": "Medium", "line_number": line,
        "message": message, "description": description, "source": "static",
        "certainty": "potential", "detection_method": "semantic-rule",
        "root_cause": root_cause, "fix_hint": fix_hint,
    }


def _check_named_operator(tree: ast.AST, code: str) -> list[dict]:
    findings = []
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.FunctionDef):
            continue
        name = fn.name.lower()
        rets = [n for n in ast.walk(fn) if isinstance(n, ast.Return)]
        if len(rets) != 1 or rets[0].value is None:
            continue
        v = rets[0].value
        params = {a.arg for a in fn.args.args}
        if name in _NAMED_OPS and isinstance(v, ast.BinOp) \
                and isinstance(v.left, ast.Name) and isinstance(v.right, ast.Name) \
                and {v.left.id, v.right.id} <= params:
            op, symbol = _NAMED_OPS[name]
            ok = (op, ast.FloorDiv) if op is ast.Div else (op,)
            if not isinstance(v.op, ok):
                findings.append(_potential(
                    v.lineno,
                    f"Suspected wrong operator: '{fn.name}' returns `{ast.unparse(v)}`.",
                    f"A function named '{fn.name}' is expected to use '{symbol}'.",
                    "Arithmetic operator does not match the function's purpose.",
                    f"return {v.left.id} {symbol} {v.right.id}"))
        # is_even / is_odd with the inverted remainder
        if name in ("is_even", "iseven", "is_odd", "isodd") and isinstance(v, ast.Compare) \
                and len(v.ops) == 1 and isinstance(v.left, ast.BinOp) \
                and isinstance(v.left.op, ast.Mod) \
                and isinstance(v.left.right, ast.Constant) and v.left.right.value == 2 \
                and isinstance(v.comparators[0], ast.Constant) \
                and v.comparators[0].value in (0, 1) and isinstance(v.ops[0], (ast.Eq, ast.NotEq)):
            tests_even = (v.comparators[0].value == 0) == isinstance(v.ops[0], ast.Eq)
            if tests_even != ("even" in name):
                findings.append(_potential(
                    v.lineno,
                    f"Suspected inverted condition: '{fn.name}' returns `{ast.unparse(v)}`.",
                    "The remainder test is the opposite of what the function name says.",
                    "Inverted parity condition.",
                    f"return {ast.unparse(v.left)} == {0 if 'even' in name else 1}"))
    return findings


# ── Rule 4: Average without parentheses ──────────────────────────────────────
#
# average = a + b / 2      -> only b is divided

def _check_average_precedence(tree: ast.AST, code: str) -> list[dict]:
    findings = []

    def scan(name: str, value: ast.AST):
        if not _contains_word(name, "average", "avg", "mean"):
            return
        if not (isinstance(value, ast.BinOp) and isinstance(value.op, ast.Add)):
            return
        r = value.right
        if not (isinstance(r, ast.BinOp) and isinstance(r.op, (ast.Div, ast.FloorDiv))
                and isinstance(r.right, ast.Constant) and isinstance(r.right.value, int)):
            return
        terms, node = [r.left], value.left
        while isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            terms.append(node.right)
            node = node.left
        terms.append(node)
        if len(terms) == r.right.value and all(isinstance(t, (ast.Name, ast.Constant)) for t in terms):
            total = " + ".join(ast.unparse(t) for t in reversed(terms))
            findings.append(_potential(
                value.lineno,
                f"Suspected precedence error: `{ast.unparse(value)}` divides only the last term.",
                "Division binds tighter than addition, so this is not an average.",
                "Operator precedence: missing parentheses around the sum.",
                f"({total}) / {r.right.value}"))

    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            scan(n.targets[0].id, n.value)
        elif isinstance(n, ast.FunctionDef):
            for c in ast.walk(n):
                if isinstance(c, ast.Return) and c.value is not None:
                    scan(n.name, c.value)
    return findings


# ── Rule 5: total = price + quantity ─────────────────────────────────────────

def _check_price_quantity(tree: ast.AST, code: str) -> list[dict]:
    findings = []
    for n in ast.walk(tree):
        if not (isinstance(n, ast.Assign) and len(n.targets) == 1
                and isinstance(n.targets[0], ast.Name)
                and isinstance(n.value, ast.BinOp) and isinstance(n.value.op, ast.Add)
                and isinstance(n.value.left, ast.Name) and isinstance(n.value.right, ast.Name)):
            continue
        a, b, t = n.value.left.id, n.value.right.id, n.targets[0].id
        price = [x for x in (a, b) if _contains_word(x, "price", "cost", "fare", "rate")]
        qty = [x for x in (a, b) if _contains_word(x, "quantity", "qty", "count", "passengers", "units")]
        if len(price) == 1 and len(qty) == 1 and price != qty \
                and _contains_word(t, "total", "bill", "amount", "cost"):
            findings.append(_potential(
                n.lineno,
                f"Suspected arithmetic error: '{t} = {a} + {b}' adds a price and a quantity.",
                f"A total is normally '{price[0]} * {qty[0]}' (multiplication).",
                "Addition used where multiplication is expected.",
                f"{t} = {price[0]} * {qty[0]}"))
    return findings


# ── Public entry point ────────────────────────────────────────────────────────

def check_logic(tree: ast.AST, code: str) -> list[dict]:
    """Run all semantic/logic rules. Called only when the AST parsed cleanly."""
    findings = []
    for rule in (_check_discount_logic, _check_percentage_range, _check_named_operator,
                 _check_average_precedence, _check_price_quantity):
        findings += rule(tree, code)
    return findings
