# database/settings_repository.py - Lightweight persistence for settings and profile

import os
import sqlite3
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from config import DB_PATH


def _get_conn() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def _ensure_tables():
    """Create user_settings and user_profile tables if they do not yet exist."""
    conn = _get_conn()
    cur = conn.cursor()
    cur.executescript("""
    CREATE TABLE IF NOT EXISTS user_settings (
        key   TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS user_profile (
        id            INTEGER PRIMARY KEY CHECK (id = 1),
        display_name  TEXT NOT NULL DEFAULT 'User',
        email         TEXT NOT NULL DEFAULT '',
        avatar_emoji  TEXT NOT NULL DEFAULT '🧑‍💻',
        bio           TEXT NOT NULL DEFAULT '',
        created_at    TEXT NOT NULL
    );
    """)
    conn.commit()
    conn.close()


def get_setting(key: str, default=None):
    """Return the stored value for *key*, or *default* if not found."""
    _ensure_tables()
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT value FROM user_settings WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row else default
    finally:
        conn.close()


def set_setting(key: str, value) -> None:
    """Upsert a key/value pair into user_settings."""
    _ensure_tables()
    conn = _get_conn()
    try:
        conn.execute(
            "INSERT INTO user_settings (key, value) VALUES (?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)),
        )
        conn.commit()
    finally:
        conn.close()


def get_profile() -> dict:
    """Return the user profile row as a dict. Creates a default row on first call."""
    _ensure_tables()
    conn = _get_conn()
    try:
        row = conn.execute("SELECT * FROM user_profile WHERE id = 1").fetchone()
        if row is None:
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            conn.execute(
                "INSERT INTO user_profile (id, display_name, email, avatar_emoji, bio, created_at)"
                " VALUES (1, 'User', '', '🧑‍💻', '', ?)",
                (now,),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM user_profile WHERE id = 1").fetchone()
        return dict(row)
    finally:
        conn.close()


def save_profile(display_name: str, email: str, avatar_emoji: str, bio: str) -> None:
    """Update the single user profile row (upsert — creates it if missing)."""
    _ensure_tables()
    conn = _get_conn()
    try:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        # Upsert: preserve created_at when the row already exists
        existing = conn.execute(
            "SELECT created_at FROM user_profile WHERE id = 1"
        ).fetchone()
        if existing:
            conn.execute(
                "UPDATE user_profile SET display_name=?, email=?, avatar_emoji=?, bio=?"
                " WHERE id = 1",
                (display_name, email, avatar_emoji, bio),
            )
        else:
            conn.execute(
                "INSERT INTO user_profile (id, display_name, email, avatar_emoji, bio, created_at)"
                " VALUES (1, ?, ?, ?, ?, ?)",
                (display_name, email, avatar_emoji, bio, now),
            )
        conn.commit()
    finally:
        conn.close()
