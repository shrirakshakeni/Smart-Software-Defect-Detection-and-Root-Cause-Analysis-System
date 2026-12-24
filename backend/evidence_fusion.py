# backend/evidence_fusion.py - Evidence fusion: Priority(s) = p(m) * Susp(s)

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from utils.logger import get_logger

log = get_logger("backend.fusion")


def fuse_evidence(defect_result: dict, fl_result: dict) -> dict:
    """
    Compute evidence fusion priority scores.

    Priority(s) = p(m) × Susp(s)

    where:
        p(m)    = Random Forest defect probability for the module
        Susp(s) = Ochiai suspiciousness for statement s

    Both inputs must be available to compute fusion scores.
    If either is missing, the function returns an unavailable result
    with a clear explanation rather than inventing a score.
    """
    # Check defect probability
    if not defect_result or not defect_result.get("available"):
        return {
            "available": False,
            "reason": "Defect probability unavailable — defect model could not run.",
        }

    # Check fault localisation
    if not fl_result or not fl_result.get("available"):
        return {
            "available": False,
            "reason": "Fault localisation unavailable — no coverage data was provided or parseable.",
        }

    p_m      = defect_result.get("defect_probability", 0.0)
    ranked   = fl_result.get("ranked_statements", [])

    if not ranked:
        return {
            "available": False,
            "reason": "No ranked statements from fault localisation to fuse.",
        }

    fused = []
    for stmt in ranked:
        susp     = stmt.get("ochiai_score", 0.0)
        priority = round(p_m * susp, 6)
        fused.append({
            "line_number":    stmt["line_number"],
            "statement":      stmt.get("statement", ""),
            "ochiai_score":   susp,
            "defect_prob":    round(p_m, 4),
            "priority_score": priority,
        })

    fused.sort(key=lambda x: -x["priority_score"])
    for i, r in enumerate(fused):
        r["rank"] = i + 1

    return {
        "available":    True,
        "defect_prob":  round(p_m, 4),
        "fused_ranking": fused,
        "top_priority":  fused[0] if fused else None,
        "formula":      "Priority(s) = p(m) × Susp(s)",
        "note": "Evidence fusion is a prioritisation heuristic combining module-level defect "
                "probability with statement-level test-failure correlation. It does not guarantee "
                "the ranked statement is the fault location.",
    }
