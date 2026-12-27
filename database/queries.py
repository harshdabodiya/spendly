"""Read-only queries behind the profile page. Nothing here depends on Flask.

start_date and end_date are inclusive "YYYY-MM-DD" text. None means no limit on that side.
"""

from contextlib import closing
from datetime import date

from database.db import get_db


def get_user_by_id(user_id):
    """Return the user's name, email and member_since ("January 2026"), or None."""
    with closing(get_db()) as conn:
        row = conn.execute(
            "SELECT name, email, created_at FROM users WHERE id = ?", (user_id,)
        ).fetchone()

    if row is None:
        return None

    joined = date.fromisoformat(row["created_at"][:10])
    return {
        "name": row["name"],
        "email": row["email"],
        "member_since": f"{joined:%B %Y}",
    }


def get_recent_transactions(user_id, limit=10, start_date=None, end_date=None):
    """Return the user's latest expenses as dicts, newest first."""
    with closing(get_db()) as conn:
        rows = conn.execute(
            """
            SELECT id, date, COALESCE(description, '') AS description, category, amount
            FROM expenses
            WHERE user_id = :user_id
              AND (:start_date IS NULL OR date >= :start_date)
              AND (:end_date IS NULL OR date <= :end_date)
            ORDER BY date DESC, id DESC
            LIMIT :limit
            """,
            {
                "user_id": user_id,
                "limit": limit,
                "start_date": start_date,
                "end_date": end_date,
            },
        ).fetchall()

    return [dict(row) for row in rows]


def get_summary_stats(user_id, start_date=None, end_date=None):
    """Return the user's total_spent, transaction_count and top_category."""
    with closing(get_db()) as conn:
        rows = conn.execute(
            """
            SELECT category, SUM(amount) AS total, COUNT(*) AS expense_count
            FROM expenses
            WHERE user_id = :user_id
              AND (:start_date IS NULL OR date >= :start_date)
              AND (:end_date IS NULL OR date <= :end_date)
            GROUP BY category
            ORDER BY ROUND(SUM(amount), 2) DESC, category
            """,
            {"user_id": user_id, "start_date": start_date, "end_date": end_date},
        ).fetchall()

    if not rows:
        return {"total_spent": 0, "transaction_count": 0, "top_category": "—"}

    return {
        "total_spent": round(sum(row["total"] for row in rows), 2),
        "transaction_count": sum(row["expense_count"] for row in rows),
        "top_category": rows[0]["category"],
    }


def get_category_breakdown(user_id, start_date=None, end_date=None):
    """Return the user's spending per category as dicts, largest first."""
    with closing(get_db()) as conn:
        rows = conn.execute(
            """
            SELECT category, ROUND(SUM(amount), 2) AS total
            FROM expenses
            WHERE user_id = :user_id
              AND (:start_date IS NULL OR date >= :start_date)
              AND (:end_date IS NULL OR date <= :end_date)
            GROUP BY category
            ORDER BY total DESC, category ASC
            """,
            {"user_id": user_id, "start_date": start_date, "end_date": end_date},
        ).fetchall()

    overall = sum(row["total"] for row in rows)
    categories = [
        {
            "name": row["category"],
            "amount": row["total"],
            "pct": round(row["total"] / overall * 100) if overall else 0,
        }
        for row in rows
    ]
    if overall:
        # Rounding can miss 100 by a little, so the largest category absorbs the difference.
        categories[0]["pct"] += 100 - sum(category["pct"] for category in categories)
    return categories
