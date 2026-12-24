# backend/fault_localization.py - Spectrum-Based Fault Localization using Ochiai

import math
import os
import sys
import json

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from utils.logger import get_logger

log = get_logger("backend.fl")


def ochiai(ef: int, ep: int, total_failing: int) -> float:
    """
    Ochiai suspiciousness formula:
        Susp(s) = ef / sqrt(F * (ef + ep))
    where:
        ef           = failing tests that execute statement s
        ep           = passing tests that execute statement s
        total_failing = total number of failing tests (F)
    """
    if total_failing == 0 or ef == 0:
        return 0.0
    denominator = math.sqrt(total_failing * (ef + ep))
    if denominator == 0:
        return 0.0
    return round(ef / denominator, 6)


def localize_faults(coverage_input: str | dict) -> dict:
    """
    Parse a coverage matrix and compute Ochiai scores per statement.

    Expected JSON format:
    {
      "total_failing": 3,
      "total_passing": 7,
      "statements": [
        {"line": 6, "statement": "result = divide(num1, num2)", "ef": 3, "ep": 1},
        ...
      ]
    }

    Returns ranked list of suspicious statements.
    """
    if not coverage_input:
        return {"available": False, "reason": "No coverage data provided."}

    # Parse
    try:
        if isinstance(coverage_input, str):
            data = json.loads(coverage_input)
        else:
            data = coverage_input
    except (json.JSONDecodeError, TypeError) as e:
        return {"available": False, "reason": f"Coverage JSON parse error: {e}"}

    if not isinstance(data, dict):
        return {"available": False, "reason": "Coverage data must be a JSON object."}
    statements = data.get("statements", [])
    try:
        total_failing = int(data.get("total_failing", 0))
        total_passing = int(data.get("total_passing", 0))
    except (TypeError, ValueError):
        return {"available": False, "reason": "total_failing and total_passing must be numbers."}

    if not isinstance(statements, list) or not statements:
        return {"available": False, "reason": "No statement entries in coverage data."}
    if total_failing <= 0:
        return {"available": False, "reason": "total_failing is 0 — Ochiai requires at least one failing test."}

    results = []
    for n, stmt in enumerate(statements, 1):
        try:
            ef, ep = int(stmt.get("ef", 0)), int(stmt.get("ep", 0))
            line = int(stmt.get("line", 0))
            text = str(stmt.get("statement", ""))
        except (AttributeError, TypeError, ValueError):
            return {"available": False, "reason": f"Statement entry {n} is not valid."}
        if ef < 0 or ep < 0 or ef > total_failing:
            return {"available": False,
                    "reason": f"Statement entry {n}: ef must be between 0 and total_failing, "
                              "and ep cannot be negative."}
        results.append({
            "line_number":   line,
            "statement":     text,
            "ef":            ef,
            "ep":            ep,
            "total_failing": total_failing,
            "ochiai_score":  ochiai(ef, ep, total_failing),
        })

    # Rank by suspiciousness descending
    results.sort(key=lambda x: -x["ochiai_score"])
    for i, r in enumerate(results):
        r["rank"] = i + 1

    return {
        "available":      True,
        "total_failing":  total_failing,
        "total_passing":  total_passing,
        "ranked_statements": results,
        "top_suspicious": results[0] if results else None,
        "note": "Ochiai scores rank statements by co-occurrence with test failures. "
                "High score indicates correlation, not guaranteed causation.",
    }
