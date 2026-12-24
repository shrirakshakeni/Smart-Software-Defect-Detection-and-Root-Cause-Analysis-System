# ml/model_loader.py - Lazy-load trained models with clear status reporting

import os
import sys
import joblib

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from config import MODELS_DIR, DEFECT_MODEL_FILE, LOG_CLASSIFIER_FILE, TFIDF_VECTORIZER_FILE
from utils.logger import get_logger

log = get_logger("ml.loader")

_cache = {}


def load_model(filename: str):
    """Load a joblib file once; reload automatically if it changes on disk."""
    path = os.path.join(MODELS_DIR, filename)
    if not os.path.exists(path):
        return None
    stamp = os.path.getmtime(path)
    cached = _cache.get(filename)
    if cached and cached[0] == stamp:
        return cached[1]
    try:
        model = joblib.load(path)
    except Exception as e:
        log.error(f"Failed to load {filename}: {e}")
        return None
    _cache[filename] = (stamp, model)
    log.info(f"Loaded model: {filename}")
    return model


_load = load_model


def get_defect_model():
    return _load(DEFECT_MODEL_FILE)


def get_log_classifier():
    return _load(LOG_CLASSIFIER_FILE)


def get_tfidf_vectorizer():
    return _load(TFIDF_VECTORIZER_FILE)


def get_eval_results() -> dict | None:
    path = os.path.join(MODELS_DIR, "model_evaluation.joblib")
    if not os.path.exists(path):
        return None
    try:
        return joblib.load(path)
    except Exception:
        return None


def models_ready() -> dict:
    """Return availability status of each model component."""
    return {
        "defect_model":     os.path.exists(os.path.join(MODELS_DIR, DEFECT_MODEL_FILE)),
        "log_classifier":   os.path.exists(os.path.join(MODELS_DIR, LOG_CLASSIFIER_FILE)),
        "tfidf_vectorizer": os.path.exists(os.path.join(MODELS_DIR, TFIDF_VECTORIZER_FILE)),
    }


def clear_cache():
    _cache.clear()
