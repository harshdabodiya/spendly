import re
import tempfile
from contextlib import closing
from pathlib import Path

import pytest

from database import db, queries

# Importing app creates and seeds the database, so point it away from the real one first.
db.DB_PATH = Path(tempfile.mkdtemp()) / "import.db"

from app import app as flask_app  # noqa: E402

DEMO_ID = 1  # seed_db() inserts the demo user first
EMPTY_STATS = {"total_spent": 0, "transaction_count": 0, "top_category": "—"}


@pytest.fixture(autouse=True)
def seeded_db(tmp_path, monkeypatch):
    """Give every test its own freshly seeded database."""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    db.seed_db()


@pytest.fixture
def new_user():
    return db.create_user("New User", "new@example.com", "password123")


@pytest.fixture
def client():
    return flask_app.test_client()


def add_expense(user_id, amount, category, date="2026-01-15", description="Test"):
    with closing(db.get_db()) as conn, conn:
        conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) VALUES (?, ?, ?, ?, ?)",
            (user_id, amount, category, date, description),
        )


def sign_in(client, email, password):
    response = client.post("/login", data={"email": email, "password": password})
    assert response.status_code == 302


def profile_html(client, email="demo@spendly.com", password="demo123"):
    sign_in(client, email, password)
    response = client.get("/profile")
    assert response.status_code == 200
    return response.get_data(as_text=True)


# ---------------------------- get_user_by_id ---------------------------- #


def test_user_by_id():
    with closing(db.get_db()) as conn, conn:
        conn.execute(
            "UPDATE users SET created_at = '2026-01-05 10:23:00' WHERE id = ?",
            (DEMO_ID,),
        )

    # Exact equality also proves the password hash isn't returned.
    assert queries.get_user_by_id(DEMO_ID) == {
        "name": "Demo User",
        "email": "demo@spendly.com",
        "member_since": "January 2026",
    }


def test_user_by_id_unknown():
    assert queries.get_user_by_id(9999) is None


# --------------------------- get_summary_stats --------------------------- #


def test_summary_stats():
    assert queries.get_summary_stats(DEMO_ID) == {
        "total_spent": 6018.50,
        "transaction_count": 8,
        "top_category": "Shopping",
    }


def test_summary_stats_without_expenses(new_user):
    assert queries.get_summary_stats(new_user) == EMPTY_STATS


def test_top_category_uses_total_not_count(new_user):
    for _ in range(3):
        add_expense(new_user, 10, "Food")
    add_expense(new_user, 500, "Bills")
    assert queries.get_summary_stats(new_user)["top_category"] == "Bills"


# ------------------------ get_recent_transactions ------------------------ #


def test_recent_transactions():
    transactions = queries.get_recent_transactions(DEMO_ID)
    dates = [t["date"] for t in transactions]
    assert len(transactions) == 8
    assert dates == sorted(dates, reverse=True)
    assert all(
        set(t) == {"id", "date", "description", "category", "amount"}
        for t in transactions
    )
    assert (transactions[0]["description"], transactions[0]["amount"]) == (
        "Lunch",
        250.00,
    )


def test_recent_transactions_without_expenses(new_user):
    assert queries.get_recent_transactions(new_user) == []


def test_recent_transactions_limit_and_same_day_order(new_user):
    for number in range(12):
        add_expense(new_user, 10, "Food", description=f"Expense {number}")
    descriptions = [t["description"] for t in queries.get_recent_transactions(new_user)]
    assert descriptions == [f"Expense {number}" for number in range(11, 1, -1)]
    assert len(queries.get_recent_transactions(new_user, limit=3)) == 3


def test_recent_transactions_missing_description(new_user):
    add_expense(new_user, 10, "Food", description=None)
    assert queries.get_recent_transactions(new_user)[0]["description"] == ""


# ------------------------ get_category_breakdown ------------------------- #


def test_category_breakdown():
    assert queries.get_category_breakdown(DEMO_ID) == [
        {"name": "Shopping", "amount": 1899.00, "pct": 32},
        {"name": "Bills", "amount": 1450.00, "pct": 24},
        {"name": "Food", "amount": 1110.50, "pct": 18},
        {"name": "Health", "amount": 640.00, "pct": 11},
        {"name": "Entertainment", "amount": 499.00, "pct": 8},
        {"name": "Other", "amount": 300.00, "pct": 5},
        {"name": "Transport", "amount": 120.00, "pct": 2},
    ]


def test_category_breakdown_without_expenses(new_user):
    assert queries.get_category_breakdown(new_user) == []


@pytest.mark.parametrize(
    ("amounts", "expected"),
    [
        ([100, 100, 100], [34, 33, 33]),  # rounds to 99
        ([400, 176, 176, 248], [39, 25, 18, 18]),  # rounds to 101
    ],
)
def test_percentages_sum_to_100(new_user, amounts, expected):
    for amount, category in zip(amounts, ["Bills", "Food", "Health", "Other"]):
        add_expense(new_user, amount, category)
    percentages = [c["pct"] for c in queries.get_category_breakdown(new_user)]
    assert percentages == expected
    assert sum(percentages) == 100


def test_tied_categories_agree_with_top_category(new_user):
    add_expense(new_user, 100, "Shopping")
    add_expense(new_user, 100, "Bills")
    assert queries.get_category_breakdown(new_user)[0]["name"] == "Bills"
    assert queries.get_summary_stats(new_user)["top_category"] == "Bills"


# ------------------------------ GET /profile ------------------------------ #


def test_profile_requires_sign_in(client):
    response = client.get("/profile")
    assert response.status_code == 302
    assert response.headers["Location"] == "/login"


def test_profile_shows_seeded_data(client):
    html = profile_html(client)
    assert "Demo User" in html
    assert "demo@spendly.com" in html
    values = re.findall(r'class="pf-stat-value">([^<]*)<', html)
    assert values == ["₹6,018.50", "8", "Shopping"]

    descriptions = re.findall(r'pf-td-description" role="cell">([^<]*)<', html)
    assert descriptions == [
        "Lunch",
        "Auto rickshaw",
        "Electricity bill",
        "Pharmacy",
        "Movie tickets",
        "T-shirt and jeans",
        "Groceries",
        "Birthday gift",
    ]

    percentages = re.findall(r'class="pf-category-percent">(\d+)%<', html)
    assert len(percentages) == 7
    assert sum(map(int, percentages)) == 100
    amounts = re.findall(r'(?:pf-category-amount|pf-td-amount)"[^>]*>([^<]*)<', html)
    assert len(amounts) == 15
    assert all(amount.startswith("₹") for amount in amounts)


def test_profile_without_expenses(client, new_user):
    html = profile_html(client, "new@example.com", "password123")
    values = re.findall(r'class="pf-stat-value">([^<]*)<', html)
    assert values == ["₹0.00", "0", "—"]
    assert html.count("No expenses yet.") == 2


def test_profile_shows_only_own_expenses(client, new_user):
    add_expense(new_user, 75, "Food", description="Private snack")

    html = profile_html(client, "new@example.com", "password123")
    assert re.findall(r'class="pf-stat-value">([^<]*)<', html) == [
        "₹75.00",
        "1",
        "Food",
    ]
    assert re.findall(r'pf-td-description" role="cell">([^<]*)<', html) == [
        "Private snack"
    ]
    assert re.findall(r'class="pf-category-percent">(\d+)%<', html) == ["100"]

    assert "Private snack" not in profile_html(flask_app.test_client())
