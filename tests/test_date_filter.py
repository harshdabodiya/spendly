"""Tests for .claude/specs/06-date-filter-for-profile-page.md."""

from contextlib import closing
from datetime import date
from urllib.parse import parse_qs, urlsplit

import pytest

import app as app_module
from database import db, queries
from htmltree import by_class, field, parse, text_of, texts_by_class

EMPTY_STATS = {"total_spent": 0, "transaction_count": 0, "top_category": "—"}
INVALID = "Please enter valid dates."
REVERSED = "The start date must be on or before the end date."

# One expense on each edge of 10–19 December, and one a day outside each edge.
EXPENSES = [
    ("2026-12-09", 1000, "Bills", "Day before"),
    ("2026-12-10", 30, "Food", "First day"),
    ("2026-12-19", 70, "Transport", "Last day"),
    ("2026-12-20", 2000, "Health", "Day after"),
]

PERIODS = [
    (None, None, ["Day after", "Last day", "First day", "Day before"]),
    ("2026-12-10", None, ["Day after", "Last day", "First day"]),
    (None, "2026-12-19", ["Last day", "First day", "Day before"]),
    ("2026-12-10", "2026-12-19", ["Last day", "First day"]),
    ("2026-12-10", "2026-12-10", ["First day"]),
]


def add_expense(user_id, day, amount, category, description):
    with closing(db.get_db()) as conn, conn:
        conn.execute(
            "INSERT INTO expenses (user_id, date, amount, category, description) VALUES (?, ?, ?, ?, ?)",
            (user_id, day, amount, category, description),
        )


@pytest.fixture
def expenses(user):
    """The expenses above, plus another user's expense inside the period."""
    for expense in EXPENSES:
        add_expense(user["id"], *expense)
    other_id = db.create_user("Other User", "other@example.com", "password123")
    add_expense(other_id, "2026-12-15", 9999, "Shopping", "Not yours")


@pytest.fixture
def set_today(monkeypatch):
    def set_today(day):
        class FixedDate(date):
            @classmethod
            def today(cls):
                return cls.fromisoformat(day)

        monkeypatch.setattr(app_module, "date", FixedDate)

    return set_today


def get_page(client, status=200, **params):
    response = client.get("/profile", query_string=params)
    assert response.status_code == status
    return parse(response)


def input_dates(page):
    return [field(page, name).get("value") for name in ("start_date", "end_date")]


def active_presets(page):
    return [text_of(link) for link in by_class(page, "pf-preset") if link.get("aria-current") == "true"]


# Queries


@pytest.mark.parametrize("start, end, expected", PERIODS)
def test_queries_only_cover_the_period(user, expenses, start, end, expected):
    period = {"start_date": start, "end_date": end}
    matching = [expense for expense in EXPENSES if expense[3] in expected]
    by_amount = sorted(matching, key=lambda expense: -expense[1])

    transactions = queries.get_recent_transactions(user["id"], **period)
    stats = queries.get_summary_stats(user["id"], **period)
    categories = queries.get_category_breakdown(user["id"], **period)

    assert [t["description"] for t in transactions] == expected
    assert stats == {
        "total_spent": sum(expense[1] for expense in matching),
        "transaction_count": len(matching),
        "top_category": by_amount[0][2],
    }
    assert [(c["name"], c["amount"]) for c in categories] == [(e[2], e[1]) for e in by_amount]
    assert sum(c["pct"] for c in categories) == 100


def test_queries_for_a_period_without_expenses(user, expenses):
    period = {"start_date": "2020-01-01", "end_date": "2020-12-31"}

    assert queries.get_recent_transactions(user["id"], **period) == []
    assert queries.get_summary_stats(user["id"], **period) == EMPTY_STATS
    assert queries.get_category_breakdown(user["id"], **period) == []


def test_recent_transactions_limit_applies_within_the_period(user, expenses):
    transactions = queries.get_recent_transactions(user["id"], 1, "2026-12-10", "2026-12-19")

    assert [t["description"] for t in transactions] == ["Last day"]


# Route


def test_summary_breakdown_and_table_follow_the_period(auth_client, expenses):
    page = get_page(auth_client, start_date="2026-12-10", end_date="2026-12-19")

    assert texts_by_class(page, "pf-stat-value") == ["₹100.00", "2", "Transport"]
    assert texts_by_class(page, "pf-category-name") == ["Transport", "Food"]
    assert texts_by_class(page, "pf-category-percent") == ["70%", "30%"]
    assert texts_by_class(page, "pf-td-description") == ["Last day", "First day"]
    assert input_dates(page) == ["2026-12-10", "2026-12-19"]


@pytest.mark.parametrize(
    "params, label",
    [
        ({}, "Showing all time"),
        ({"start_date": "", "end_date": " "}, "Showing all time"),
        ({"start_date": "2026-12-10", "end_date": "2026-12-19"}, "Showing 10 Dec 2026 – 19 Dec 2026"),
        ({"start_date": "2026-12-10"}, "Showing from 10 Dec 2026"),
        ({"end_date": "2026-12-19"}, "Showing up to 19 Dec 2026"),
        ({"start_date": "2099-01-01"}, "Showing from 1 Jan 2099"),
        ({"start_date": "0001-01-01"}, "Showing from 1 Jan 0001"),
    ],
)
def test_period_label(auth_client, params, label):
    assert texts_by_class(get_page(auth_client, **params), "pf-period") == [label]


def test_empty_parameters_show_all_expenses(auth_client, expenses):
    page = get_page(auth_client, start_date="", end_date="")

    assert texts_by_class(page, "pf-stat-value") == ["₹3,100.00", "4", "Health"]


@pytest.mark.parametrize("typed", ["20261210", " 2026-12-10 "])
def test_other_ways_of_writing_a_date_are_normalised(auth_client, expenses, typed):
    page = get_page(auth_client, start_date=typed)

    assert input_dates(page) == ["2026-12-10", ""]
    assert texts_by_class(page, "pf-td-description") == ["Day after", "Last day", "First day"]


@pytest.mark.parametrize(
    "start, end, error",
    [
        ("abc", "", INVALID),
        ("", "2026-02-30", INVALID),
        ("2026-12-19", "abc", INVALID),
        ("2026-12-10 10:00", "", INVALID),
        ("2026-12-19", "2026-12-10", REVERSED),
    ],
)
def test_errors_keep_the_dates_and_show_all_time(auth_client, expenses, start, end, error):
    page = get_page(auth_client, status=400, start_date=start, end_date=end)

    assert texts_by_class(page, "auth-error") == [error]
    assert input_dates(page) == [start, end]
    assert texts_by_class(page, "pf-period") == ["Showing all time"]
    assert texts_by_class(page, "pf-stat-value") == ["₹3,100.00", "4", "Health"]
    assert active_presets(page) == []


def test_html_in_a_date_is_escaped(auth_client):
    typed = '"><script>alert(1)</script>'
    response = auth_client.get("/profile", query_string={"start_date": typed})

    assert response.status_code == 400
    assert "<script>alert(1)" not in response.get_data(as_text=True)
    assert field(parse(response), "start_date").get("value") == typed


def test_signed_out_visitor_goes_to_login(client):
    response = client.get("/profile?start_date=2026-12-10")

    assert response.status_code == 302
    assert response.location == "/login"


def test_empty_messages(auth_client):
    unfiltered = text_of(get_page(auth_client))
    filtered = text_of(get_page(auth_client, start_date="2026-12-10"))

    assert unfiltered.count("No expenses yet.") == 2
    assert "No expenses in this period." not in unfiltered
    assert filtered.count("No expenses in this period.") == 2
    assert "No expenses yet." not in filtered


def test_date_inputs_have_labels(auth_client):
    page = get_page(auth_client)
    labels = {label.get("for"): text_of(label) for label in page.iter("label")}

    assert [labels[field(page, name).get("id")] for name in ("start_date", "end_date")] == ["Start date", "End date"]


# Presets


@pytest.mark.parametrize(
    "today, month_start, thirty_days_start",
    [
        ("2026-12-25", "2026-12-01", "2026-11-26"),
        ("2026-12-30", "2026-12-01", "2026-12-01"),
        ("2026-03-01", "2026-03-01", "2026-01-31"),
    ],
)
def test_preset_links(auth_client, set_today, today, month_start, thirty_days_start):
    set_today(today)
    links = by_class(get_page(auth_client), "pf-preset")

    assert {urlsplit(link.get("href")).path for link in links} == {"/profile"}
    assert [(text_of(link), parse_qs(urlsplit(link.get("href")).query)) for link in links] == [
        ("All time", {}),
        ("This month", {"start_date": [month_start], "end_date": [today]}),
        ("Last 30 days", {"start_date": [thirty_days_start], "end_date": [today]}),
    ]


@pytest.mark.parametrize(
    "today, start, end, expected",
    [
        ("2026-12-25", "", "", ["All time"]),
        ("2026-12-25", "2026-12-01", "2026-12-25", ["This month"]),
        ("2026-12-25", "2026-11-26", "2026-12-25", ["Last 30 days"]),
        ("2026-12-25", "2026-12-10", "2026-12-19", []),
        ("2026-12-25", "2026-12-01", "", []),
        ("2026-12-30", "2026-12-01", "2026-12-30", ["This month"]),  # also the last 30 days
    ],
)
def test_highlighted_preset(auth_client, set_today, today, start, end, expected):
    set_today(today)

    assert active_presets(get_page(auth_client, start_date=start, end_date=end)) == expected
