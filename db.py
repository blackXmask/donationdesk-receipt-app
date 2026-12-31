"""Database helpers, schema and seed data for the donation receipt app."""
from __future__ import annotations

import os
import sqlite3
from datetime import datetime

from flask import current_app, g
from werkzeug.security import generate_password_hash

DEFAULT_SETTINGS = {
    "org_name": "Sample Charitable Trust",
    "org_address": "12, Seva Marg, Andheri East, Mumbai, Maharashtra 400069",
    "org_pan": "AAATS1234A",
    "org_email": "donations@sampletrust.org",
    "org_phone": "+91 22 4000 1234",
    "org_80g_number": "AAATS1234AF20231",
    "org_80g_valid_until": "31-03-2028",
    "signatory_name": "A. K. Sharma",
    "signatory_designation": "Managing Trustee",
    "receipt_title": "Donation Receipt",
    "declaration_text": (
        "Donation made to {org_name} is exempt from tax under Section 80G of the "
        "Income Tax Act, 1961."
    ),
    "footer_note": (
        "This is a computer-generated receipt and does not require a physical "
        "signature. Thank you for your generous contribution."
    ),
    "primary_color": "#0f5c5a",
    "accent_color": "#c8963e",
    "template_style": "classic",
    "logo_filename": "",
}

DEFAULT_MODES = [
    ("AB", "Axis Bank", 1),
    ("IB", "IDFC Bank", 2),
    ("CH", "Cash", 3),
]

DEFAULT_CATEGORIES = [
    ("DN", "General Donation", 1),
    ("CP", "Corpus Donation", 2),
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'staff' CHECK (role IN ('admin', 'staff')),
    active INTEGER NOT NULL DEFAULT 1,
    avatar_filename TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    last_login TEXT
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS receipt_modes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS donation_categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS counters (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    last_serial INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS receipts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    receipt_no TEXT NOT NULL UNIQUE,
    serial INTEGER NOT NULL UNIQUE,
    mode_id INTEGER NOT NULL REFERENCES receipt_modes(id),
    category_id INTEGER NOT NULL REFERENCES donation_categories(id),
    mode_code TEXT NOT NULL,
    mode_name TEXT NOT NULL,
    category_code TEXT NOT NULL,
    category_name TEXT NOT NULL,
    donor_name TEXT NOT NULL,
    donor_address TEXT NOT NULL,
    pan TEXT NOT NULL,
    mobile TEXT NOT NULL,
    email TEXT NOT NULL,
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    donation_date TEXT NOT NULL,
    txn_ref TEXT NOT NULL DEFAULT '',
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL,
    pdf_path TEXT
);

CREATE INDEX IF NOT EXISTS idx_receipts_donation_date ON receipts(donation_date);
CREATE INDEX IF NOT EXISTS idx_receipts_mode ON receipts(mode_id);
CREATE INDEX IF NOT EXISTS idx_receipts_category ON receipts(category_id);
CREATE INDEX IF NOT EXISTS idx_receipts_pan ON receipts(pan);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    action TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
"""


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def connect_db(path: str | os.PathLike) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = connect_db(current_app.config["DATABASE"])
    return g.db


def close_db(_exc=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def ensure_schema(conn: sqlite3.Connection) -> None:
    """Apply small additive migrations so older databases/backups keep working."""
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(users)")}
    if "avatar_filename" not in columns:
        conn.execute(
            "ALTER TABLE users ADD COLUMN avatar_filename TEXT NOT NULL DEFAULT ''"
        )


def ensure_schema_at(db_path: str) -> None:
    """Open a short connection and make sure the latest columns exist."""
    conn = connect_db(db_path)
    try:
        ensure_schema(conn)
    finally:
        conn.close()


def init_db(db_path: str, admin_username: str = "admin",
            admin_password: str = "Admin@12345") -> None:
    """Create schema, seed defaults and the first admin user if needed."""
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    conn = connect_db(db_path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        ensure_schema(conn)
        ts = now_str()
        for key, value in DEFAULT_SETTINGS.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)",
                (key, value),
            )
        conn.execute(
            "INSERT OR IGNORE INTO counters(id, last_serial) VALUES (1, 0)"
        )
        for code, name, order in DEFAULT_MODES:
            conn.execute(
                "INSERT OR IGNORE INTO receipt_modes(code, name, sort_order, created_at) "
                "VALUES (?, ?, ?, ?)",
                (code, name, order, ts),
            )
        for code, name, order in DEFAULT_CATEGORIES:
            conn.execute(
                "INSERT OR IGNORE INTO donation_categories(code, name, sort_order, created_at) "
                "VALUES (?, ?, ?, ?)",
                (code, name, order, ts),
            )
        user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if user_count == 0:
            conn.execute(
                "INSERT INTO users(username, display_name, password_hash, role, active, created_at) "
                "VALUES (?, ?, ?, 'admin', 1, ?)",
                (admin_username, "Administrator",
                 generate_password_hash(admin_password), ts),
            )
    finally:
        conn.close()


def get_settings(db: sqlite3.Connection | None = None) -> dict:
    db = db or get_db()
    values = dict(DEFAULT_SETTINGS)
    for row in db.execute("SELECT key, value FROM settings"):
        values[row["key"]] = row["value"]
    return values


def log_action(db: sqlite3.Connection, action: str, detail: str = "",
               user_id: int | None = None) -> None:
    db.execute(
        "INSERT INTO audit_log(user_id, action, detail, created_at) VALUES (?, ?, ?, ?)",
        (user_id, action, detail[:500], now_str()),
    )
