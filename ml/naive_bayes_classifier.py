# ml/naive_bayes_classifier.py
# Multinomial Naive Bayes log classifier — comparison model.
# Trained on the same synthetic dataset as LR and SVM.

import os
import sys
import joblib

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from config import MODELS_DIR, RF_RANDOM_STATE
from nlp.text_preprocessing import normalise
from utils.logger import get_logger

log = get_logger("ml.nb")

_NB_MODEL_FILE  = "naive_bayes_model.joblib"
_NB_TFIDF_FILE  = "naive_bayes_tfidf.joblib"


def train_naive_bayes(texts: list[str], labels: list[str]) -> dict:
    from sklearn.naive_bayes import MultinomialNB
    from sklearn.feature_extraction.text import TfidfVectorizer

    normed = [normalise(t) for t in texts]
    tfidf  = TfidfVectorizer(ngram_range=(1, 2), max_features=5000, sublinear_tf=False)
    # Note: MultinomialNB requires non-negative features.
    # TF-IDF with sublinear_tf=False keeps values ≥ 0.
    X      = tfidf.fit_transform(normed)

    nb = MultinomialNB(alpha=1.0)
    nb.fit(X, labels)

    nb_path    = os.path.join(MODELS_DIR, _NB_MODEL_FILE)
    tfidf_path = os.path.join(MODELS_DIR, _NB_TFIDF_FILE)
    joblib.dump(nb,    nb_path)
    joblib.dump(tfidf, tfidf_path)
    log.info(f"Naive Bayes model saved: {nb_path}")
    return {"nb": nb, "tfidf": tfidf}


def evaluate_naive_bayes(texts: list[str], labels: list[str]) -> dict:
    nb, tfidf = _load()
    if nb is None:
        return {"available": False, "reason": "Naive Bayes model not trained."}

    from sklearn.metrics import (accuracy_score, precision_score, recall_score,
                                  f1_score, confusion_matrix, classification_report)

    normed = [normalise(t) for t in texts]
    X      = tfidf.transform(normed)
    y_pred = nb.predict(X)

    classes = sorted(set(labels))
    return {
        "available":  True,
        "model_name": "Multinomial Naive Bayes",
        "accuracy":   round(accuracy_score(labels, y_pred), 4),
        "precision":  round(precision_score(labels, y_pred, average="weighted", zero_division=0), 4),
        "recall":     round(recall_score(labels, y_pred, average="weighted", zero_division=0), 4),
        "f1":         round(f1_score(labels, y_pred, average="weighted", zero_division=0), 4),
        "confusion_matrix": confusion_matrix(labels, y_pred, labels=classes).tolist(),
        "class_labels":     classes,
        "classification_report": classification_report(labels, y_pred, zero_division=0),
        "note": "Evaluated on held-out 20% of synthetic training data.",
    }


def classify_log_nb(text: str) -> dict:
    nb, tfidf = _load()
    if nb is None:
        return {"available": False, "reason": "Naive Bayes model not trained."}
    if not text or not text.strip():
        return {"available": False, "reason": "Empty input text."}

    normed = normalise(text)
    X      = tfidf.transform([normed])
    pred   = nb.predict(X)[0]
    proba  = nb.predict_proba(X)[0]
    top3   = sorted(zip(nb.classes_, proba), key=lambda x: -x[1])[:3]

    return {
        "available":    True,
        "model_name":   "Multinomial Naive Bayes",
        "top_category": pred,
        "top3": [
            {"category": c, "probability": round(float(p), 4), "rank": i + 1}
            for i, (c, p) in enumerate(top3)
        ],
        "note": "Naive Bayes comparison model — trained on synthetic data only.",
    }


def _load():
    from ml.model_loader import load_model
    nb, tfidf = load_model(_NB_MODEL_FILE), load_model(_NB_TFIDF_FILE)
    return (nb, tfidf) if nb is not None and tfidf is not None else (None, None)


def model_available() -> bool:
    return os.path.exists(os.path.join(MODELS_DIR, _NB_MODEL_FILE))
