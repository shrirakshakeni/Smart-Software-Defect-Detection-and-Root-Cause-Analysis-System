# evaluation/model_comparison.py
# Builds comparison tables and chart data from saved evaluation results.
# Used by the Dashboard and About Project pages.

import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)


def get_log_classification_comparison() -> list[dict]:
    """
    Return rows for the classification comparison table.
    Each row: {model, accuracy, precision, recall, f1, available}
    """
    try:
        from ml.extended_training import get_extended_evaluation
        ev = get_extended_evaluation()
        models = ev.get("log_classification", {}).get("models", {})
    except Exception:
        models = {}

    # Also pull the original LR result from model_evaluation.joblib
    rows = []
    _MODEL_DISPLAY = {
        "logistic_regression": "Logistic Regression",
        "svm":                 "SVM (Linear)",
        "naive_bayes":         "Multinomial Naive Bayes",
    }
    for key, label in _MODEL_DISPLAY.items():
        m = models.get(key, {})
        rows.append({
            "model":     label,
            "accuracy":  m.get("accuracy",  "N/A") if m.get("available") else "Not Evaluated",
            "precision": m.get("precision", "N/A") if m.get("available") else "Not Evaluated",
            "recall":    m.get("recall",    "N/A") if m.get("available") else "Not Evaluated",
            "f1":        m.get("f1",        "N/A") if m.get("available") else "Not Evaluated",
            "available": m.get("available", False),
        })
    return rows


def get_defect_prediction_comparison() -> list[dict]:
    """
    Return rows for the defect prediction comparison table.
    """
    try:
        from ml.extended_training import get_extended_evaluation
        ev = get_extended_evaluation()
        models = ev.get("defect_prediction", {}).get("models", {})
    except Exception:
        models = {}

    _MODEL_DISPLAY = {
        "random_forest": "Random Forest (existing)",
        "xgboost":       "XGBoost",
        "decision_tree": "Decision Tree",
    }
    rows = []
    for key, label in _MODEL_DISPLAY.items():
        m = models.get(key, {})
        rows.append({
            "model":     label,
            "accuracy":  m.get("accuracy",  "N/A") if m.get("available") else "Not Evaluated",
            "precision": m.get("precision", "N/A") if m.get("available") else "Not Evaluated",
            "recall":    m.get("recall",    "N/A") if m.get("available") else "Not Evaluated",
            "f1":        m.get("f1",        "N/A") if m.get("available") else "Not Evaluated",
            "available": m.get("available", False),
        })
    return rows


def get_embedding_status() -> dict:
    """Return embedding model metadata for display."""
    try:
        from nlp.word2vec_model import get_embedding_model
        em = get_embedding_model()
        return {
            "available":   em.backend != "untrained",
            "backend":     em.backend,
            "vocab_size":  em.vocab_size,
            "vector_size": em.vector_size,
            "corpus_size": em.corpus_size,
        }
    except Exception as e:
        return {"available": False, "reason": str(e)}


def models_trained_status() -> dict:
    """Return a dict of model → bool indicating whether each model is trained."""
    from ml.svm_classifier        import model_available as svm_avail
    from ml.naive_bayes_classifier import model_available as nb_avail
    from ml.xgboost_predictor     import (model_available as xgb_avail,
                                           xgboost_available)
    from nlp.word2vec_model        import get_embedding_model
    em = get_embedding_model()
    return {
        "logistic_regression": True,   # always trained by train_all()
        "random_forest":       True,   # always trained by train_all()
        "svm":                 svm_avail(),
        "naive_bayes":         nb_avail(),
        "xgboost":             xgb_avail() and xgboost_available(),
        "word2vec_lsa":        em.backend != "untrained",
    }
