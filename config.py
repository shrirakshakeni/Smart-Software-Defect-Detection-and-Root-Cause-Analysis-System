# config.py - Application-wide configuration constants

import os

# ── Paths ──────────────────────────────────────────────────────────────────────
BASE_DIR   = os.path.dirname(os.path.abspath(__file__))
# BUGDETECTOR_DB / BUGDETECTOR_MODELS let tests use throw-away locations.
DB_PATH    = os.environ.get("BUGDETECTOR_DB") or os.path.join(BASE_DIR, "database", "bugdetector.db")
MODELS_DIR = os.environ.get("BUGDETECTOR_MODELS") or os.path.join(BASE_DIR, "models")
LOGS_DIR   = os.path.join(BASE_DIR, "logs")
os.makedirs(LOGS_DIR,   exist_ok=True)
os.makedirs(MODELS_DIR, exist_ok=True)

# ── App identity ───────────────────────────────────────────────────────────────
APP_NAME    = "BugDetector AI"
APP_TAGLINE = "Detect • Analyze • Fix"
APP_TITLE   = "Smart Software Defect Detection and Root Cause Diagnosis Using Multi-Layer Metric, Log and Coverage Analysis"

# ── Supported languages ────────────────────────────────────────────────────────
SUPPORTED_LANGUAGES = ["Python", "Java", "JavaScript", "C"]
LANGUAGE_EXTENSIONS = {
    "Python":     [".py"],
    "Java":       [".java"],
    "JavaScript": [".js", ".jsx", ".mjs"],
    "C":          [".c", ".h"],
}

# ── Upload limits ──────────────────────────────────────────────────────────────
MAX_FILE_SIZE_MB  = 2
MAX_CODE_CHARS    = 50_000
SUBPROCESS_TIMEOUT = 15   # seconds

# ── ML model file names ────────────────────────────────────────────────────────
DEFECT_MODEL_FILE     = "defect_model.joblib"
LOG_CLASSIFIER_FILE   = "log_classifier.joblib"
TFIDF_VECTORIZER_FILE = "tfidf_vectorizer.joblib"
EVAL_RESULTS_FILE     = "model_evaluation.joblib"

# ── Random Forest hyperparameters ──────────────────────────────────────────────
RF_N_ESTIMATORS   = 300
RF_MIN_SAMPLES_LEAF = 5
RF_CLASS_WEIGHT   = "balanced"
RF_RANDOM_STATE   = 42
RF_DEFECT_THRESHOLD = 0.5

# ── Root-cause categories ──────────────────────────────────────────────────────
ROOT_CAUSE_CATEGORIES = [
    "Null Reference",
    "Resource Exhaustion",
    "Concurrency Fault",
    "Configuration Error",
    "Index / Boundary Error",
    "Database / I/O Failure",
]

# ── UI colours (kept here for reuse in Python-generated HTML) ──────────────────
COLOR_BG          = "#070B1D"
COLOR_BG2         = "#0D1330"
COLOR_SIDEBAR     = "#0A1028"
COLOR_CARD        = "#111A39"
COLOR_PURPLE      = "#8B2CFF"
COLOR_VIOLET      = "#C13BFF"
COLOR_CYAN        = "#00D9FF"
COLOR_MAGENTA     = "#FF36C9"
COLOR_GREEN       = "#00E5A0"
COLOR_AMBER       = "#FFB000"
COLOR_TEXT        = "#F5F7FF"
COLOR_TEXT2       = "#AAB4D0"
COLOR_BORDER      = "rgba(139,92,246,0.4)"
