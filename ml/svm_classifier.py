# ml/svm_classifier.py
# SVM-based failure-log root-cause classifier.
# Trained on the same synthetic log dataset as the Logistic Regression baseline.
# Used for model comparison; does NOT replace the existing LR classifier.

import os
import sys
import joblib

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from config import MODELS_DIR, RF_RANDOM_STATE
from nlp.text_preprocessing import normalise
from utils.logger import get_logger

log = get_logger("ml.svm")

_SVM_MODEL_FILE  = "svm_model.joblib"
_SVM_TFIDF_FILE  = "svm_tfidf.joblib"


# ── Training ───────────────────────────────────────────────────────────────────

def train_svm(texts: list[str], labels: list[str]) -> dict:
    """
    Train SVM classifier on pre-split training data.
    Returns evaluation results computed on the held-out test split
    that the caller must provide separately via evaluate_svm().
    """
    from sklearn.svm import SVC
    from sklearn.feature_extraction.text import TfidfVectorizer

    normed = [normalise(t) for t in texts]
    tfidf  = TfidfVectorizer(ngram_range=(1, 2), max_features=5000, sublinear_tf=True)
    X      = tfidf.fit_transform(normed)

    svm = SVC(
        kernel="linear",
        C=1.0,
        class_weight="balanced",
        random_state=RF_RANDOM_STATE,
        # probability=True is deprecated in sklearn 1.9; use CalibratedClassifierCV
        # for probability estimates if needed.  Linear SVC without probabilities
        # is used here for classification only.
    )
    svm.fit(X, labels)

    svm_path  = os.path.join(MODELS_DIR, _SVM_MODEL_FILE)
    tfidf_path = os.path.join(MODELS_DIR, _SVM_TFIDF_FILE)
    joblib.dump(svm,   svm_path)
    joblib.dump(tfidf, tfidf_path)
    log.info(f"SVM model saved: {svm_path}")
    return {"svm": svm, "tfidf": tfidf}


def evaluate_svm(texts: list[str], labels: list[str]) -> dict:
    """
    Load saved SVM model and evaluate on held-out test data.
    Returns metrics dict.
    """
    svm, tfidf = _load()
    if svm is None:
        return {"available": False, "reason": "SVM model not trained."}

    from sklearn.metrics import (accuracy_score, precision_score, recall_score,
                                  f1_score, confusion_matrix, classification_report)

    normed = [normalise(t) for t in texts]
    X      = tfidf.transform(normed)
    y_pred = svm.predict(X)

    classes = sorted(set(labels))
    return {
        "available":  True,
        "model_name": "SVM (Linear kernel)",
        "accuracy":   round(accuracy_score(labels, y_pred), 4),
        "precision":  round(precision_score(labels, y_pred, average="weighted", zero_division=0), 4),
        "recall":     round(recall_score(labels, y_pred, average="weighted", zero_division=0), 4),
        "f1":         round(f1_score(labels, y_pred, average="weighted", zero_division=0), 4),
        "confusion_matrix": confusion_matrix(labels, y_pred, labels=classes).tolist(),
        "class_labels":     classes,
        "classification_report": classification_report(labels, y_pred, zero_division=0),
        "note": "Evaluated on held-out 20% of synthetic training data.",
    }


# ── Inference ──────────────────────────────────────────────────────────────────

def classify_log_svm(text: str) -> dict:
    """Classify a single error message using the trained SVM."""
    svm, tfidf = _load()
    if svm is None:
        return {"available": False, "reason": "SVM model not trained."}
    if not text or not text.strip():
        return {"available": False, "reason": "Empty input text."}

    normed = normalise(text)
    X      = tfidf.transform([normed])
    pred   = svm.predict(X)[0]
    return {
        "available":    True,
        "model_name":   "SVM (Linear kernel)",
        "top_category": pred,
        "note": "SVM classification — no per-class probabilities (linear SVC). "
                "Use as a comparison model alongside Logistic Regression.",
    }


# ── Helpers ────────────────────────────────────────────────────────────────────

def _load():
    from ml.model_loader import load_model
    svm, tfidf = load_model(_SVM_MODEL_FILE), load_model(_SVM_TFIDF_FILE)
    return (svm, tfidf) if svm is not None and tfidf is not None else (None, None)


def model_available() -> bool:
    svm_path = os.path.join(MODELS_DIR, _SVM_MODEL_FILE)
    return os.path.exists(svm_path)
