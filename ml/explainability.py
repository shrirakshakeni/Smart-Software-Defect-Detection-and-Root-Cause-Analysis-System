# ml/explainability.py - Feature importance and model explanation helpers

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from ml.model_loader import get_defect_model, get_eval_results
from ml.model_training import FEATURE_NAMES
from utils.logger import get_logger

log = get_logger("ml.xai")


# ── Safe numeric conversion ────────────────────────────────────────────────────

def _safe_float(value, fallback: float | None = None) -> float | None:
    """
    Convert a metric value to float, returning fallback for anything that
    cannot be represented as a finite number.

    Handles:
        None, "", "N/A", "NA", "None", "N/A (Java)", "N/A (JavaScript)",
        "N/A (C heuristic only)", "not supplied", arbitrary non-numeric strings,
        and any value where float() would raise ValueError or OverflowError.

    Returns fallback (default None) when the value is unavailable or invalid.
    """
    if value is None:
        return fallback

    # Already a number
    if isinstance(value, (int, float)):
        if math.isfinite(value):
            return float(value)
        return fallback   # nan, inf, -inf

    # Convert string
    s = str(value).strip().lower()
    if s in ("", "n/a", "na", "none", "not available", "not supplied", "unavailable"):
        return fallback
    # Catch "n/a (java)", "n/a (javascript)", "n/a (c heuristic only)", etc.
    if s.startswith("n/a"):
        return fallback

    try:
        result = float(s)
        if math.isfinite(result):
            return result
        return fallback
    except (ValueError, OverflowError):
        return fallback


# ── Public functions ───────────────────────────────────────────────────────────

def get_feature_importances() -> list[dict]:
    """Return feature importances from the trained Random Forest model."""
    model = get_defect_model()
    if model is None:
        return []
    fi = model.feature_importances_
    ranked = sorted(zip(FEATURE_NAMES, fi), key=lambda x: -x[1])
    return [{"feature": f, "importance": round(float(v), 4)} for f, v in ranked]


def explain_prediction(metrics: dict, defect_result: dict) -> dict:
    """
    Build a human-readable explanation for a defect prediction.
    Never crashes on unavailable or non-numeric metric values.
    Does not claim causation; presents contributing evidence only.
    """
    if not defect_result.get("available"):
        return {
            "available": False,
            "reason": defect_result.get("reason", "Model unavailable."),
        }

    prob   = defect_result["defect_probability"]
    fi     = defect_result.get("feature_importances", [])
    top_fi = fi[:5] if fi else []

    # Build evidence sentences. _safe_float() guarantees we never call float()
    # on a string such as "N/A (Java)" or an absent key.
    evidence = []

    cc = _safe_float(metrics.get("cyclomatic"))
    if cc is not None and cc > 10:
        evidence.append(
            f"Cyclomatic complexity ({metrics['cyclomatic']}) exceeds the "
            f"low-risk threshold of 10."
        )

    nd = _safe_float(metrics.get("nesting_depth"))
    if nd is not None and nd > 4:
        evidence.append(
            f"Nesting depth ({metrics['nesting_depth']}) is high, increasing "
            f"code comprehension difficulty."
        )

    loc = _safe_float(metrics.get("loc"))
    if loc is not None and loc > 300:
        evidence.append(
            f"Module has {metrics['loc']} lines of code — larger modules tend "
            f"to accumulate more defects."
        )

    cov = _safe_float(metrics.get("test_coverage"))
    if cov is not None and cov < 0.5:
        evidence.append(
            f"Test coverage ({cov * 100:.0f}%) is below 50%, leaving significant "
            f"code paths untested."
        )

    churn = _safe_float(metrics.get("code_churn"))
    if churn is not None and churn > 0.6:
        evidence.append(
            f"Code churn ({churn * 100:.0f}%) is high, suggesting recent heavy "
            f"modification."
        )

    fan_out = _safe_float(metrics.get("fan_out"))
    if fan_out is not None and fan_out > 15:
        evidence.append(
            f"Fan-out ({metrics['fan_out']}) is high — the module calls many "
            f"other functions, increasing coupling."
        )

    # Caveats for missing/unavailable features
    missing = defect_result.get("missing_features", [])
    caveats = []
    if missing:
        caveats.append(
            f"The following features were unavailable and defaulted to 0: "
            f"{', '.join(missing)}. "
            f"Predictions may be less accurate without complete metrics."
        )

    # Flag any metrics the analyzer reported as N/A strings (not None — explicitly unavailable)
    na_metrics = [
        k for k, v in metrics.items()
        if isinstance(v, str) and str(v).strip().lower().startswith("n/a")
    ]
    if na_metrics:
        caveats.append(
            f"The following metrics are not supported for this language and "
            f"were excluded from the prediction: {', '.join(na_metrics)}."
        )

    return {
        "available":   True,
        "probability": prob,
        "label":       defect_result["label"],
        "top_features": top_fi,
        "evidence":    evidence,
        "caveats":     caveats,
        "disclaimer":  (
            "Feature importance indicates correlation in the synthetic training "
            "dataset, not proof of causation in this specific program."
        ),
        "eval_note":   "Model evaluated on a held-out 20% split of synthetic data only.",
    }
