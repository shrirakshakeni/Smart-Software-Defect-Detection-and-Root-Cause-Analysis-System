# ml/extended_training.py
#
# Trains SVM, Multinomial Naive Bayes, XGBoost, and Word2Vec/LSA embeddings
# on the SAME synthetic datasets used by the existing Random Forest and
# Logistic Regression models.  Uses identical train/test splits to enable
# fair model comparison.
#
# Design rules:
#  - Import the existing _generate_defect_dataset and _generate_log_dataset
#    from ml.model_training so the data generating process is never duplicated.
#  - Use the SAME random seed and split ratio (20% test) for all models.
#  - Persist evaluation results to models/extended_evaluation.joblib.
#  - If a model file already exists and force=False, skip that model.
#  - Never report training accuracy as held-out test accuracy.

import os
import sys
import numpy as np
import joblib

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from config import MODELS_DIR, RF_RANDOM_STATE
from utils.logger import get_logger

log = get_logger("ml.extended_training")

_EVAL_FILE = "extended_evaluation.joblib"


# ─────────────────────────────────────────────────────────────────────────────
# Log-classification models  (SVM + Naive Bayes)
# ─────────────────────────────────────────────────────────────────────────────

def train_log_comparison_models(force: bool = False) -> dict:
    """
    Train SVM and Naive Bayes on the synthetic log dataset.
    Uses the same 1,800-sample corpus and 80/20 split as the LR baseline.
    Returns a comparison dict for all three classifiers.
    """
    from sklearn.model_selection import train_test_split
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import (accuracy_score, precision_score,
                                  recall_score, f1_score, confusion_matrix)

    # Import generators from the existing training module
    from ml.model_training import _generate_log_dataset, LOG_TEMPLATES

    # Import the new classifier modules
    from ml.svm_classifier       import train_svm, evaluate_svm, _SVM_MODEL_FILE
    from ml.naive_bayes_classifier import train_naive_bayes, evaluate_naive_bayes, _NB_MODEL_FILE

    if not force and _loadable(_SVM_MODEL_FILE, _NB_MODEL_FILE):
        log.info("Log comparison models already exist — skipping (use force=True to retrain).")
        return _load_eval()

    log.info("Generating synthetic log dataset for comparison models…")
    texts, labels = _generate_log_dataset(300)   # 300×6 = 1800 samples

    # Identical split to the LR baseline
    X_tr, X_te, y_tr, y_te = train_test_split(
        texts, labels,
        test_size=0.2,
        random_state=RF_RANDOM_STATE,
        stratify=labels,
    )

    # ── LR baseline (re-evaluate on this split for a fair comparison) ─────────
    tfidf_lr = TfidfVectorizer(ngram_range=(1, 2), max_features=5000, sublinear_tf=True)
    X_tr_lr  = tfidf_lr.fit_transform(X_tr)
    X_te_lr  = tfidf_lr.transform(X_te)
    lr = LogisticRegression(max_iter=1000, class_weight="balanced",
                            random_state=RF_RANDOM_STATE, C=1.0)
    lr.fit(X_tr_lr, y_tr)
    y_pred_lr = lr.predict(X_te_lr)
    lr_eval   = _eval_dict("Logistic Regression (baseline)", y_te, y_pred_lr)

    # ── SVM ───────────────────────────────────────────────────────────────────
    log.info("Training SVM…")
    train_svm(X_tr, y_tr)
    svm_eval = evaluate_svm(X_te, y_te)

    # ── Naive Bayes ───────────────────────────────────────────────────────────
    log.info("Training Naive Bayes…")
    train_naive_bayes(X_tr, y_tr)
    nb_eval = evaluate_naive_bayes(X_te, y_te)

    comparison = {
        "task":       "log_classification",
        "n_train":    len(X_tr),
        "n_test":     len(X_te),
        "classes":    sorted(set(labels)),
        "models": {
            "logistic_regression": lr_eval,
            "svm":                 svm_eval,
            "naive_bayes":         nb_eval,
        },
        "note": (
            "All three models trained and evaluated on the same 80/20 split "
            "of the same 1,800-sample synthetic log dataset. "
            "Results reflect synthetic-data performance only."
        ),
    }

    _save_partial(comparison, "log_classification")
    log.info("Log comparison models trained.")
    return comparison


# ─────────────────────────────────────────────────────────────────────────────
# Defect-prediction models  (XGBoost + Decision Tree baseline)
# ─────────────────────────────────────────────────────────────────────────────

def train_defect_comparison_models(force: bool = False) -> dict:
    """
    Train XGBoost and Decision Tree on the synthetic defect dataset.
    Uses the same 3,000-sample corpus and 80/20 split as the RF baseline.
    """
    from sklearn.model_selection import train_test_split
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.tree import DecisionTreeClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import (accuracy_score, precision_score,
                                  recall_score, f1_score, roc_auc_score)

    from ml.model_training    import _generate_defect_dataset, FEATURE_NAMES
    from ml.xgboost_predictor import (train_xgboost, _XGB_MODEL_FILE,
                                       xgboost_available)
    from config import RF_N_ESTIMATORS, RF_MIN_SAMPLES_LEAF, RF_CLASS_WEIGHT

    if not force and (_loadable(_XGB_MODEL_FILE) or not xgboost_available()):
        log.info("Defect comparison models already exist — skipping.")
        return _load_eval()

    log.info("Generating synthetic defect dataset for comparison models…")
    X, y = _generate_defect_dataset(3000)

    X_tr, X_te, y_tr, y_te = train_test_split(
        X, y, test_size=0.2, random_state=RF_RANDOM_STATE, stratify=y
    )

    # ── RF baseline ───────────────────────────────────────────────────────────
    rf = RandomForestClassifier(
        n_estimators=RF_N_ESTIMATORS,
        min_samples_leaf=RF_MIN_SAMPLES_LEAF,
        class_weight=RF_CLASS_WEIGHT,
        random_state=RF_RANDOM_STATE,
    )
    rf.fit(X_tr, y_tr)
    y_pred_rf   = rf.predict(X_te)
    y_prob_rf   = rf.predict_proba(X_te)[:, 1]
    rf_fi        = {FEATURE_NAMES[i]: round(float(v), 4)
                    for i, v in enumerate(rf.feature_importances_)}
    rf_eval      = _eval_dict("Random Forest (baseline)", y_te, y_pred_rf, y_prob_rf, rf_fi)

    # ── Decision Tree baseline ────────────────────────────────────────────────
    dt = DecisionTreeClassifier(class_weight="balanced", random_state=RF_RANDOM_STATE)
    dt.fit(X_tr, y_tr)
    y_pred_dt = dt.predict(X_te)
    y_prob_dt = dt.predict_proba(X_te)[:, 1]
    dt_eval   = _eval_dict("Decision Tree (baseline)", y_te, y_pred_dt, y_prob_dt)

    # ── XGBoost ───────────────────────────────────────────────────────────────
    if xgboost_available():
        log.info("Training XGBoost…")
        xgb_eval = train_xgboost(X_tr, y_tr, X_te, y_te)
    else:
        xgb_eval = {"available": False, "reason": "xgboost not installed.",
                    "model_name": "XGBoost"}

    comparison = {
        "task":       "defect_prediction",
        "n_train":    len(X_tr),
        "n_test":     len(X_te),
        "features":   FEATURE_NAMES,
        "models": {
            "random_forest":   rf_eval,
            "decision_tree":   dt_eval,
            "xgboost":         xgb_eval,
        },
        "note": (
            "All models trained on the same 80/20 split of the same 3,000-sample "
            "synthetic defect dataset. Results reflect synthetic-data performance only."
        ),
    }

    _save_partial(comparison, "defect_prediction")
    log.info("Defect comparison models trained.")
    return comparison


# ─────────────────────────────────────────────────────────────────────────────
# Word2Vec / LSA embeddings
# ─────────────────────────────────────────────────────────────────────────────

def train_embeddings(force: bool = False) -> dict:
    """Train and save the embedding model on the synthetic log corpus."""
    from nlp.word2vec_model import EmbeddingModel, _W2V_MODEL_FILE
    from ml.model_training  import _generate_log_dataset

    model_path = os.path.join(MODELS_DIR, _W2V_MODEL_FILE)
    if not force and os.path.exists(model_path):
        log.info("Embedding model already exists — skipping.")
        return {"available": True, "note": "Loaded from disk."}

    log.info("Training embeddings on synthetic log corpus…")
    texts, _ = _generate_log_dataset(300)
    em       = EmbeddingModel()
    meta     = em.train(texts)
    if meta.get("available"):
        em.save(model_path)
    return meta


# ─────────────────────────────────────────────────────────────────────────────
# Master entry point
# ─────────────────────────────────────────────────────────────────────────────

def train_all_extended(force: bool = False) -> dict:
    """Train all extended models in one call."""
    log.info("=== Extended model training ===")
    results = {}
    results["log_comparison"]    = train_log_comparison_models(force=force)
    results["defect_comparison"] = train_defect_comparison_models(force=force)
    results["embeddings"]        = train_embeddings(force=force)
    log.info("=== Extended training complete ===")
    return results


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _eval_dict(name: str, y_true, y_pred,
               y_prob=None, feature_importances=None) -> dict:
    from sklearn.metrics import (accuracy_score, precision_score,
                                  recall_score, f1_score,
                                  confusion_matrix, roc_auc_score)
    classes = sorted(set(y_true))
    d = {
        "available":    True,
        "model_name":   name,
        "accuracy":     round(accuracy_score(y_true, y_pred), 4),
        "precision":    round(precision_score(y_true, y_pred, average="weighted",
                                              zero_division=0), 4),
        "recall":       round(recall_score(y_true, y_pred, average="weighted",
                                           zero_division=0), 4),
        "f1":           round(f1_score(y_true, y_pred, average="weighted",
                                       zero_division=0), 4),
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=classes).tolist(),
        "class_labels": classes,
    }
    if y_prob is not None:
        try:
            d["roc_auc"] = round(roc_auc_score(y_true, y_prob), 4)
        except Exception:
            pass
    if feature_importances:
        d["feature_importances"] = feature_importances
    return d


def _loadable(*files: str) -> bool:
    from ml.model_loader import load_model
    return all(load_model(f) is not None for f in files)


def _save_partial(data: dict, key: str):
    """Merge partial result into the extended_evaluation file."""
    path = os.path.join(MODELS_DIR, _EVAL_FILE)
    existing = {}
    if os.path.exists(path):
        try:
            existing = joblib.load(path)
        except Exception:
            existing = {}
    existing[key] = data
    joblib.dump(existing, path)


def _load_eval() -> dict:
    path = os.path.join(MODELS_DIR, _EVAL_FILE)
    if os.path.exists(path):
        try:
            return joblib.load(path)
        except Exception:
            pass
    return {}


def get_extended_evaluation() -> dict:
    """Return the full saved extended evaluation dict."""
    return _load_eval()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    train_all_extended(force=args.force)
