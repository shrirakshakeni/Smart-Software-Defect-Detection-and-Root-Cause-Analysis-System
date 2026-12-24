# ml/xgboost_predictor.py
# XGBoost-based module-level defect predictor.
# Comparison model against the existing Random Forest.
# XGBoost is optional: if unavailable the module reports "Unavailable".

import os
import sys
import numpy as np
import joblib

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from config import MODELS_DIR, RF_RANDOM_STATE, RF_DEFECT_THRESHOLD
from utils.logger import get_logger

log = get_logger("ml.xgboost")

_XGB_MODEL_FILE = "xgboost_model.joblib"
_XGB_EVAL_FILE  = "xgboost_evaluation.joblib"

FEATURE_NAMES = [
    "loc", "cyclomatic", "halstead_volume", "code_churn",
    "num_authors", "nesting_depth", "fan_out",
    "past_defects", "test_coverage",
]


def xgboost_available() -> bool:
    try:
        import xgboost  # noqa: F401
        return True
    except ImportError:
        return False


def train_xgboost(X_tr: np.ndarray, y_tr: np.ndarray,
                  X_te: np.ndarray, y_te: np.ndarray) -> dict:
    if not xgboost_available():
        return {"available": False, "reason": "xgboost package not installed."}

    from xgboost import XGBClassifier
    from sklearn.metrics import (accuracy_score, precision_score, recall_score,
                                  f1_score, roc_auc_score, confusion_matrix)

    # Handle class imbalance with scale_pos_weight
    neg = int(np.sum(y_tr == 0))
    pos = int(np.sum(y_tr == 1))
    scale_pos = neg / pos if pos > 0 else 1.0

    xgb = XGBClassifier(
        n_estimators=300,
        max_depth=4,
        learning_rate=0.1,
        scale_pos_weight=scale_pos,
        random_state=RF_RANDOM_STATE,
        eval_metric="logloss",
        verbosity=0,
    )
    xgb.fit(X_tr, y_tr)

    y_pred = xgb.predict(X_te)
    y_prob = xgb.predict_proba(X_te)[:, 1]

    fi = {FEATURE_NAMES[i]: round(float(v), 4)
          for i, v in enumerate(xgb.feature_importances_)}

    eval_results = {
        "available":    True,
        "model_name":   "XGBoost (Defect Prediction)",
        "accuracy":     round(accuracy_score(y_te, y_pred), 4),
        "precision":    round(precision_score(y_te, y_pred, average="weighted", zero_division=0), 4),
        "recall":       round(recall_score(y_te, y_pred, average="weighted", zero_division=0), 4),
        "f1":           round(f1_score(y_te, y_pred, average="weighted", zero_division=0), 4),
        "roc_auc":      round(roc_auc_score(y_te, y_prob), 4),
        "confusion_matrix": confusion_matrix(y_te, y_pred).tolist(),
        "feature_importances": fi,
        "feature_names":  FEATURE_NAMES,
        "note": "Evaluated on held-out 20% of synthetic training data.",
    }

    model_path = os.path.join(MODELS_DIR, _XGB_MODEL_FILE)
    eval_path  = os.path.join(MODELS_DIR, _XGB_EVAL_FILE)
    joblib.dump(xgb,          model_path)
    joblib.dump(eval_results, eval_path)
    log.info(f"XGBoost saved: {model_path}  F1={eval_results['f1']}")
    return eval_results


def predict_defect_xgb(metrics: dict) -> dict:
    if not xgboost_available():
        return {"available": False, "reason": "xgboost package not installed."}

    xgb = _load_model()
    if xgb is None:
        return {"available": False, "reason": "XGBoost model not trained."}

    missing = []
    fv      = []
    for feat in FEATURE_NAMES:
        val = metrics.get(feat)
        if val is None or str(val).lower().startswith("n/a"):
            fv.append(0.0)
            missing.append(feat)
        else:
            try:
                fv.append(float(val))
            except (ValueError, TypeError):
                fv.append(0.0)
                missing.append(feat)

    X    = np.array(fv).reshape(1, -1)
    prob = float(xgb.predict_proba(X)[0][1])
    pred = int(prob >= RF_DEFECT_THRESHOLD)

    fi  = {FEATURE_NAMES[i]: round(float(v), 4)
           for i, v in enumerate(xgb.feature_importances_)}
    fi_ranked = sorted(fi.items(), key=lambda x: -x[1])

    return {
        "available":          True,
        "model_name":         "XGBoost",
        "defect_probability": round(prob, 4),
        "prediction":         pred,
        "label":              "Defect Likely" if pred == 1 else "Clean",
        "threshold":          RF_DEFECT_THRESHOLD,
        "missing_features":   missing,
        "feature_importances": [{"feature": f, "importance": v} for f, v in fi_ranked],
        "note": "XGBoost comparison model — synthetic training data only.",
    }


def get_eval_results() -> dict | None:
    path = os.path.join(MODELS_DIR, _XGB_EVAL_FILE)
    if not os.path.exists(path):
        return None
    try:
        return joblib.load(path)
    except Exception:
        return None


def _load_model():
    from ml.model_loader import load_model
    return load_model(_XGB_MODEL_FILE)


def model_available() -> bool:
    return os.path.exists(os.path.join(MODELS_DIR, _XGB_MODEL_FILE))
