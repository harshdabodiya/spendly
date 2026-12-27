import os
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

from werkzeug.security import generate_password_hash

# Railway sets this variable when a volume is attached. Files elsewhere are lost on each deploy.
DB_DIR = os.environ.get("RAILWAY_VOLUME_MOUNT_PATH") or Path(__file__).parent.parent
DB_PATH = Path(DB_DIR).resolve() / "expense_tracker.db"


def get_db():
    """Return a new SQLite connection. The caller is responsible for closing it."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    # SQLite leaves foreign keys off by default, and the setting is per connection.
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create all tables if they don't exist yet."""
    with closing(get_db()) as conn, conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                name          TEXT NOT NULL,
                email         TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at    TEXT NOT NULL DEFAULT (datetime('now'))
            )
            """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS expenses (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                amount      REAL NOT NULL,
                category    TEXT NOT NULL,
                date        TEXT NOT NULL,
                description TEXT,
                created_at  TEXT NOT NULL DEFAULT (datetime('now'))
            )
            """)


def create_user(name, email, password):
    """Insert a user with a hashed password and return the new id.

    Raises sqlite3.IntegrityError if the email is already registered.
    """
    # Hashing is deliberately slow, so do it before opening the connection.
    password_hash = generate_password_hash(password)
    with closing(get_db()) as conn, conn:
        return conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            (name, email, password_hash),
        ).lastrowid


def get_user_by_email(email):
    """Return the user with this email, or None. Pass the email in lowercase."""
    with closing(get_db()) as conn:
        return conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()


def get_user_by_id(user_id):
    """Return the user with this id, or None."""
    with closing(get_db()) as conn:
        return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def create_expense(user_id, amount, category, date, description):
    """Insert an expense and return the new id.

    date is "YYYY-MM-DD" text. Pass None for an empty description.
    """
    with closing(get_db()) as conn, conn:
        return conn.execute(
            """
            INSERT INTO expenses (user_id, amount, category, date, description)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, amount, category, date, description),
        ).lastrowid


def get_expense(expense_id, user_id):
    """Return this user's expense, or None if it doesn't exist or isn't theirs."""
    with closing(get_db()) as conn:
        return conn.execute(
            "SELECT * FROM expenses WHERE id = ? AND user_id = ?", (expense_id, user_id)
        ).fetchone()


def update_expense(expense_id, user_id, amount, category, date, description):
    """Update this user's expense. Return False if it doesn't exist or isn't theirs.

    date is "YYYY-MM-DD" text. Pass None for an empty description.
    """
    with closing(get_db()) as conn, conn:
        cursor = conn.execute(
            """
            UPDATE expenses
            SET amount = ?, category = ?, date = ?, description = ?
            WHERE id = ? AND user_id = ?
            """,
            (amount, category, date, description, expense_id, user_id),
        )
        # Counts the matched row even if its values stay the same.
        return cursor.rowcount == 1


def delete_expense(expense_id, user_id):
    """Delete this user's expense. Return False if it doesn't exist or isn't theirs."""
    with closing(get_db()) as conn, conn:
        cursor = conn.execute(
            "DELETE FROM expenses WHERE id = ? AND user_id = ?", (expense_id, user_id)
        )
        return cursor.rowcount == 1


def seed_db():
    """Insert a demo user and sample expenses, unless users already exist."""
    with closing(get_db()) as conn, conn:
        if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            return

        user_id = conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            ("Demo User", "demo@spendly.com", generate_password_hash("demo123")),
        ).lastrowid

        # (days ago, amount in ₹, category, description)
        samples = [
            (0, 250.00, "Food", "Lunch"),
            (2, 120.00, "Transport", "Auto rickshaw"),
            (4, 1450.00, "Bills", "Electricity bill"),
            (7, 640.00, "Health", "Pharmacy"),
            (10, 499.00, "Entertainment", "Movie tickets"),
            (13, 1899.00, "Shopping", "T-shirt and jeans"),
            (16, 860.50, "Food", "Groceries"),
            (20, 300.00, "Other", "Birthday gift"),
        ]
        today = date.today()
        conn.executemany(
            """
            INSERT INTO expenses (user_id, amount, category, date, description)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (
                    user_id,
                    amount,
                    category,
                    (today - timedelta(days=days)).isoformat(),
                    description,
                )
                for days, amount, category, description in samples
            ],
        )
