# database/db_connection.py - SQLite connection and schema initialisation

import sqlite3
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from config import DB_PATH


def get_connection() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    """Create all tables if they do not exist."""
    conn = get_connection()
    cur  = conn.cursor()

    cur.executescript("""
    CREATE TABLE IF NOT EXISTS analyses (
        id              TEXT PRIMARY KEY,
        filename        TEXT NOT NULL,
        language        TEXT NOT NULL,
        code_text       TEXT,
        status          TEXT NOT NULL DEFAULT 'Completed',
        bugs_detected   INTEGER NOT NULL DEFAULT 0,
        analysis_date   TEXT NOT NULL,
        error_logs      TEXT,
        stack_trace     TEXT,
        app_logs        TEXT,
        coverage_data   TEXT,
        report_path     TEXT,
        detail_json     TEXT   -- model outputs and notes shown in reports
    );

    CREATE TABLE IF NOT EXISTS diagnostic_findings (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        analysis_id     TEXT NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
        bug_type        TEXT,
        severity        TEXT,
        line_number     INTEGER,
        message         TEXT,
        description     TEXT,
        source          TEXT   -- 'static', 'ml', 'compiler', 'coverage'
    );

    CREATE TABLE IF NOT EXISTS root_cause_predictions (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        analysis_id     TEXT NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
        category        TEXT,
        probability     REAL,
        rank            INTEGER,
        evidence        TEXT
    );

    CREATE TABLE IF NOT EXISTS module_metrics (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        analysis_id     TEXT NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
        loc             INTEGER,
        cyclomatic      REAL,
        halstead_volume REAL,
        nesting_depth   INTEGER,
        fan_out         INTEGER,
        code_churn      REAL,
        num_authors     INTEGER,
        past_defects    INTEGER,
        test_coverage   REAL,
        defect_prob     REAL
    );

    CREATE TABLE IF NOT EXISTS coverage_results (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        analysis_id     TEXT NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
        statement       TEXT,
        line_number     INTEGER,
        ochiai_score    REAL,
        ef              INTEGER,
        ep              INTEGER,
        total_failing   INTEGER,
        rank            INTEGER
    );

    CREATE TABLE IF NOT EXISTS suggested_fixes (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        analysis_id     TEXT NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
        original_code   TEXT,
        fixed_code      TEXT,
        explanation     TEXT,
        line_number     INTEGER,
        fix_type        TEXT
    );

    CREATE TABLE IF NOT EXISTS model_evaluations (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        model_name      TEXT,
        accuracy        REAL,
        precision_score REAL,
        recall_score    REAL,
        f1_score        REAL,
        roc_auc         REAL,
        evaluated_at    TEXT
    );
    """)

    # Upgrade databases created before detail_json existed.
    columns = {r["name"] for r in cur.execute("PRAGMA table_info(analyses)")}
    if "detail_json" not in columns:
        cur.execute("ALTER TABLE analyses ADD COLUMN detail_json TEXT")

    conn.commit()
    conn.close()
