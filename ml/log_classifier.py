# ml/log_classifier.py - TF-IDF + Logistic Regression root-cause classifier

import re
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from config import ROOT_CAUSE_CATEGORIES
from ml.model_loader import get_log_classifier, get_tfidf_vectorizer
from utils.logger import get_logger

log = get_logger("ml.log_clf")


def _normalize(text: str) -> str:
    """Lowercase, mask numbers/hex, clean whitespace."""
    text = text.lower()
    text = re.sub(r'0x[0-9a-f]+', '0xHEX', text)
    text = re.sub(r'\b\d+\b', 'NUM', text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip()


def classify_log(log_text: str) -> dict:
    """
    Classify a failure log / error message into one of six root-cause categories.
    Returns a dict with top-3 predictions and their probabilities.
    """
    clf    = get_log_classifier()
    tfidf  = get_tfidf_vectorizer()

    if clf is None or tfidf is None:
        return {
            "available": False,
            "reason": "Log classifier not trained. Run ml/model_training.py first.",
        }

    if not log_text or not log_text.strip():
        return {
            "available": False,
            "reason": "No log text provided for root-cause classification.",
        }

    try:
        norm = _normalize(log_text)
        vec  = tfidf.transform([norm])
        probs = clf.predict_proba(vec)[0]
        classes = clf.classes_

        ranked = sorted(zip(classes, probs), key=lambda x: -x[1])
        top3   = ranked[:3]

        return {
            "available": True,
            "top_category": top3[0][0],
            "top_probability": round(float(top3[0][1]), 4),
            "top3": [
                {"category": c, "probability": round(float(p), 4), "rank": i + 1}
                for i, (c, p) in enumerate(top3)
            ],
            "all_probabilities": {c: round(float(p), 4) for c, p in zip(classes, probs)},
            "note": "Classification based on synthetic-trained model. Treat as a prioritization hint.",
        }
    except Exception as e:
        log.error(f"classify_log error: {e}")
        return {"available": False, "reason": str(e)}
