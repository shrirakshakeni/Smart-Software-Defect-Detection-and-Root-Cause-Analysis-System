# ml/model_training.py
# Generates synthetic training data (documented as synthetic) and trains
# the defect prediction + root-cause classifier models.

import os
import sys
import numpy as np
import joblib

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from config import (
    MODELS_DIR, DEFECT_MODEL_FILE, LOG_CLASSIFIER_FILE, TFIDF_VECTORIZER_FILE,
    RF_N_ESTIMATORS, RF_MIN_SAMPLES_LEAF, RF_CLASS_WEIGHT, RF_RANDOM_STATE,
    ROOT_CAUSE_CATEGORIES,
)
from utils.logger import get_logger

log = get_logger("ml.training")

# ── Synthetic data note ────────────────────────────────────────────────────────
# The datasets below replicate the controlled synthetic design described in the
# reference paper (3,000 modules, 1,800 log templates, 500 coverage matrices).
# Their synthetic origin is explicitly documented here and in the UI.
# They are NOT claimed to represent real-world defect distributions.

np.random.seed(RF_RANDOM_STATE)


# ─────────────────────────────────────────────────────────────────────────────
# 1. Defect prediction (Random Forest on module metrics)
# ─────────────────────────────────────────────────────────────────────────────

FEATURE_NAMES = [
    "loc", "cyclomatic", "halstead_volume", "code_churn",
    "num_authors", "nesting_depth", "fan_out",
    "past_defects", "test_coverage",
]


def _generate_defect_dataset(n: int = 3000):
    """
    Generate n synthetic module records.
    Defective modules tend to have higher complexity, lower coverage, more churn.
    """
    rng = np.random.default_rng(RF_RANDOM_STATE)

    # Base features
    loc         = rng.integers(10, 600, n).astype(float)
    cyclomatic  = rng.integers(1, 40, n).astype(float)
    halstead    = rng.uniform(50, 8000, n)
    churn       = rng.uniform(0, 1, n)
    authors     = rng.integers(1, 10, n).astype(float)
    nesting     = rng.integers(1, 8, n).astype(float)
    fan_out     = rng.integers(0, 20, n).astype(float)
    past_def    = rng.integers(0, 15, n).astype(float)
    coverage    = rng.uniform(0, 1, n)

    X = np.column_stack([loc, cyclomatic, halstead, churn,
                         authors, nesting, fan_out, past_def, coverage])

    # Defect probability driven by domain knowledge
    score = (
        0.003 * loc
        + 0.05  * cyclomatic
        + 0.00005 * halstead
        + 0.4   * churn
        + 0.03  * authors
        + 0.08  * nesting
        + 0.02  * fan_out
        + 0.12  * past_def
        - 0.5   * coverage
    )
    prob = 1 / (1 + np.exp(-score + 1.5))  # sigmoid centred at 1.5
    y    = (rng.uniform(0, 1, n) < prob).astype(int)

    return X, y


def train_defect_model():
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.tree import DecisionTreeClassifier
    from sklearn.model_selection import train_test_split
    from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score, roc_auc_score

    log.info("Generating synthetic defect dataset (n=3000) …")
    X, y = _generate_defect_dataset(3000)
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2,
                                               random_state=RF_RANDOM_STATE,
                                               stratify=y)

    rf = RandomForestClassifier(
        n_estimators=RF_N_ESTIMATORS,
        min_samples_leaf=RF_MIN_SAMPLES_LEAF,
        class_weight=RF_CLASS_WEIGHT,
        random_state=RF_RANDOM_STATE,
    )
    rf.fit(X_tr, y_tr)

    y_pred = rf.predict(X_te)
    y_prob = rf.predict_proba(X_te)[:, 1]
    eval_results = {
        "model_name": "Random Forest (Defect Prediction)",
        "accuracy":   round(accuracy_score(y_te, y_pred), 4),
        "precision":  round(precision_score(y_te, y_pred, zero_division=0), 4),
        "recall":     round(recall_score(y_te, y_pred, zero_division=0), 4),
        "f1":         round(f1_score(y_te, y_pred, zero_division=0), 4),
        "roc_auc":    round(roc_auc_score(y_te, y_prob), 4),
        "feature_names": FEATURE_NAMES,
        "note": "Evaluated on held-out 20% of synthetic training data only.",
    }

    model_path = os.path.join(MODELS_DIR, DEFECT_MODEL_FILE)
    eval_path  = os.path.join(MODELS_DIR, "model_evaluation.joblib")
    joblib.dump(rf, model_path)
    joblib.dump(eval_results, eval_path)
    log.info(f"Defect model saved: {model_path}  (F1={eval_results['f1']})")

    # Also persist eval to DB
    try:
        from database.analysis_repository import insert_model_evaluation
        from datetime import datetime
        eval_results["evaluated_at"] = datetime.now().isoformat()
        insert_model_evaluation(eval_results)
    except Exception:
        pass

    return rf, eval_results


# ─────────────────────────────────────────────────────────────────────────────
# 2. Root-cause classifier (TF-IDF + Logistic Regression)
# ─────────────────────────────────────────────────────────────────────────────

LOG_TEMPLATES = {
    "Null Reference": [
        "NullPointerException at line {n}",
        "AttributeError: 'NoneType' object has no attribute '{attr}'",
        "TypeError: cannot unpack non-sequence NoneType",
        "null reference dereference in module {m}",
        "object reference not set to an instance of an object",
        "NullReferenceException: Object reference not set",
        "attempting to call method on null object",
        "null pointer exception during initialization",
        "uninitialized variable access detected",
        "dereferencing null pointer at address 0x0",
    ],
    "Resource Exhaustion": [
        "OutOfMemoryError: Java heap space",
        "MemoryError: unable to allocate {n} bytes",
        "StackOverflowError: stack depth exceeded",
        "too many open files: ulimit reached",
        "ResourceWarning: unclosed file <{f}>",
        "maximum recursion depth exceeded",
        "heap exhausted after {n} allocations",
        "disk quota exceeded writing to {f}",
        "connection pool exhausted: no available connections",
        "out of memory killing process {pid}",
    ],
    "Concurrency Fault": [
        "deadlock detected on thread {t}",
        "race condition in concurrent access to {r}",
        "ConcurrentModificationException in thread main",
        "threading.Lock acquired but not released",
        "thread {t} waiting on lock held by {t2}",
        "atomic operation failed: dirty read",
        "synchronized block timeout exceeded",
        "InterruptedException in thread pool worker",
        "data race detected by thread sanitizer",
        "mutex deadlock: thread {t} waiting",
    ],
    "Configuration Error": [
        "FileNotFoundError: config.yaml not found",
        "KeyError: required key '{k}' missing in config",
        "ValueError: invalid configuration value '{v}'",
        "environment variable {var} is not set",
        "ConfigurationException: invalid database URL",
        "missing required property in settings.json",
        "invalid port number in configuration: {n}",
        "ssl certificate path not configured",
        "authentication credentials not provided",
        "config parse error: unexpected token at line {n}",
    ],
    "Index / Boundary Error": [
        "IndexError: list index {n} out of range",
        "ArrayIndexOutOfBoundsException: index {n}, length {l}",
        "StringIndexOutOfBoundsException: index {n}",
        "BufferOverflowException writing at offset {n}",
        "off-by-one error: accessed index {n} of size {l}",
        "negative index not allowed",
        "slice [{a}:{b}] exceeds sequence length {l}",
        "heap buffer overflow at byte {n}",
        "out of bounds access in array of size {n}",
        "index {n} exceeds maximum allowed bound",
    ],
    "Database / I/O Failure": [
        "SQLException: connection refused to {host}:{port}",
        "OperationalError: database is locked",
        "IOError: broken pipe writing to socket",
        "TimeoutError: database query exceeded {n}s",
        "IntegrityError: UNIQUE constraint failed: {col}",
        "disk I/O error reading block {n}",
        "connection reset by peer during query execution",
        "transaction rolled back due to serialization failure",
        "ProgrammingError: relation {t} does not exist",
        "FileNotFoundError: database file missing at {path}",
    ],
}


def _generate_log_dataset(n_per_class: int = 300):
    """Generate n_per_class log messages per root-cause category."""
    import re
    rng  = np.random.default_rng(RF_RANDOM_STATE)
    texts, labels = [], []

    for cat, templates in LOG_TEMPLATES.items():
        for _ in range(n_per_class):
            tpl = templates[rng.integers(0, len(templates))]
            # Fill placeholders with random values
            msg = re.sub(r'\{n\}',    str(rng.integers(0, 999)),   tpl)
            msg = re.sub(r'\{l\}',    str(rng.integers(1, 100)),    msg)
            msg = re.sub(r'\{m\}',    f"module_{rng.integers(1,50)}", msg)
            msg = re.sub(r'\{attr\}', f"attr_{rng.integers(1,20)}",  msg)
            msg = re.sub(r'\{f\}',    f"file_{rng.integers(1,99)}.txt", msg)
            msg = re.sub(r'relation \{t\}', f"relation table_{rng.integers(1,20)}", msg)
            msg = re.sub(r'\{t\}',    f"Thread-{rng.integers(1,20)}", msg)
            msg = re.sub(r'\{t2\}',   f"Thread-{rng.integers(1,20)}", msg)
            msg = re.sub(r'\{r\}',    f"resource_{rng.integers(1,10)}", msg)
            msg = re.sub(r'\{k\}',    f"key_{rng.integers(1,20)}",   msg)
            msg = re.sub(r'\{v\}',    f"val_{rng.integers(1,99)}",   msg)
            msg = re.sub(r'\{var\}',  f"ENV_VAR_{rng.integers(1,10)}", msg)
            msg = re.sub(r'\{a\}',    str(rng.integers(0, 50)),     msg)
            msg = re.sub(r'\{b\}',    str(rng.integers(50, 200)),    msg)
            msg = re.sub(r'\{host\}', f"db-host-{rng.integers(1,5)}", msg)
            msg = re.sub(r'\{port\}', str(rng.integers(3000, 9999)), msg)
            msg = re.sub(r'\{col\}',  f"table.col_{rng.integers(1,10)}", msg)
            msg = re.sub(r'\{path\}', f"/data/db_{rng.integers(1,5)}.db", msg)
            msg = re.sub(r'\{pid\}',  str(rng.integers(1000, 9999)), msg)
            texts.append(msg.lower())
            labels.append(cat)

    return texts, labels


def train_log_classifier():
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import train_test_split
    from sklearn.metrics import accuracy_score, f1_score

    log.info("Generating synthetic log dataset (1800 messages) …")
    texts, labels = _generate_log_dataset(300)   # 300 × 6 = 1800

    X_tr, X_te, y_tr, y_te = train_test_split(
        texts, labels, test_size=0.2, random_state=RF_RANDOM_STATE, stratify=labels
    )

    tfidf = TfidfVectorizer(
        ngram_range=(1, 2),
        max_features=5000,
        sublinear_tf=True,
    )
    X_tr_vec = tfidf.fit_transform(X_tr)
    X_te_vec = tfidf.transform(X_te)

    clf = LogisticRegression(
        max_iter=1000,
        class_weight="balanced",
        random_state=RF_RANDOM_STATE,
        C=1.0,
    )
    clf.fit(X_tr_vec, y_tr)

    y_pred = clf.predict(X_te_vec)
    log.info(f"Log classifier  acc={accuracy_score(y_te, y_pred):.3f}  "
             f"f1={f1_score(y_te, y_pred, average='weighted'):.3f}")

    clf_path   = os.path.join(MODELS_DIR, LOG_CLASSIFIER_FILE)
    tfidf_path = os.path.join(MODELS_DIR, TFIDF_VECTORIZER_FILE)
    joblib.dump(clf,   clf_path)
    joblib.dump(tfidf, tfidf_path)
    log.info(f"Log classifier saved: {clf_path}")
    return clf, tfidf


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────

def train_all(force: bool = False):
    """Train all models. If force=False, skip if models already exist."""
    # A file that exists but cannot be loaded (another library version, or a
    # damaged file) is treated as missing and trained again.
    from ml.model_loader import load_model
    files = [DEFECT_MODEL_FILE, LOG_CLASSIFIER_FILE, TFIDF_VECTORIZER_FILE]
    if not force and all(load_model(f) is not None for f in files):
        log.info("All models already exist. Skipping training (use force=True to retrain).")
        return

    log.info("=== Starting model training ===")
    train_defect_model()
    train_log_classifier()
    log.info("=== Training complete ===")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="Retrain even if models exist")
    args = parser.parse_args()
    train_all(force=args.force)
