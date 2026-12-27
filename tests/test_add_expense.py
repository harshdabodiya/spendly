"""Tests for .claude/specs/07-add-expense.md."""

from contextlib import closing
from datetime import date

import pytest

import app as app_module
from database import db
from htmltree import by_class, field, parse, text_of, texts_by_class

TODAY = "2026-12-26"
CATEGORIES = [
    "Food",
    "Transport",
    "Bills",
    "Health",
    "Entertainment",
    "Shopping",
    "Other",
]
VALID = {
    "amount": "100.50",
    "category": "Food",
    "date": "2026-12-20",
    "description": "Test lunch",
}

REQUIRED = "Amount, category and date are required."
AMOUNT = "Enter an amount from ₹0.01 to ₹10,000,000, with up to two decimals."
CATEGORY = "Please choose a category from the list."
INVALID_DATE = "Please enter a valid date."
FUTURE_DATE = "The date can't be in the future."
DESCRIPTION = "Description must be 200 characters or fewer."


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    class FixedDate(date):
        @classmethod
        def today(cls):
            return cls.fromisoformat(TODAY)

    monkeypatch.setattr(app_module, "date", FixedDate)


def add(client, **changes):
    return client.post("/expenses/add", data={**VALID, **changes})


def saved_expenses():
    with closing(db.get_db()) as conn:
        rows = conn.execute(
            "SELECT user_id, amount, category, date, description FROM expenses ORDER BY id"
        )
        return [dict(row) for row in rows]


def selected_category(page):
    [option] = [
        o
        for o in page.find(".//select[@name='category']").iter("option")
        if "selected" in o.attrib
    ]
    return option.get("value")


# Access


def test_signed_out_visitor_cannot_open_form(client):
    response = client.get("/expenses/add")

    assert response.status_code == 302
    assert response.location == "/login"


def test_signed_out_visitor_cannot_save(client):
    response = add(client)

    assert response.status_code == 302
    assert response.location == "/login"
    assert saved_expenses() == []


# Form


def test_form_starts_with_todays_date(auth_client):
    response = auth_client.get("/expenses/add")
    page = parse(response)

    assert response.status_code == 200
    assert text_of(page.find(".//h1")) == "Add an expense"
    assert field(page, "date").get("value") == TODAY
    assert field(page, "date").get("max") == TODAY
    assert field(page, "amount").get("value") == ""
    assert field(page, "description").get("value") == ""
    assert by_class(page, "auth-error") == []


def test_form_labels_every_field(auth_client):
    page = parse(auth_client.get("/expenses/add"))
    form = page.find(".//form")

    assert {label.get("for"): text_of(label) for label in form.iter("label")} == {
        "amount": "Amount (₹)",
        "category": "Category",
        "date": "Date",
        "description": "Description (optional)",
    }
    ids = {
        element.get("id") for tag in ("input", "select") for element in form.iter(tag)
    }
    assert ids == {"amount", "category", "date", "description"}


def test_form_lists_categories_in_order(auth_client):
    options = list(
        parse(auth_client.get("/expenses/add")).find(".//select").iter("option")
    )

    assert [(o.get("value"), text_of(o)) for o in options] == [
        ("", "Choose a category")
    ] + [(c, c) for c in CATEGORIES]
    assert not any("selected" in o.attrib for o in options)


def test_get_never_saves(auth_client):
    auth_client.get("/expenses/add", query_string=VALID)

    assert saved_expenses() == []


# Success


def test_valid_expense_is_saved_and_shown_on_profile(auth_client, user):
    response = add(auth_client)

    assert response.status_code == 302
    assert response.location == "/profile?added=1"
    assert saved_expenses() == [
        {
            "user_id": user["id"],
            "amount": 100.5,
            "category": "Food",
            "date": "2026-12-20",
            "description": "Test lunch",
        }
    ]

    page = parse(auth_client.get(response.location))
    assert texts_by_class(page, "auth-success") == ["Expense added."]
    assert texts_by_class(page, "pf-stat-value") == ["₹100.50", "1", "Food"]
    assert texts_by_class(page, "pf-td") == [
        "20 Dec 2026",
        "Test lunch",
        "Food",
        "₹100.50",
    ]


def test_create_expense_returns_new_id(user):
    first = db.create_expense(user["id"], 10, "Food", "2026-12-20", None)
    second = db.create_expense(user["id"], 20, "Bills", "2026-12-21", "Rent")

    with closing(db.get_db()) as conn:
        assert [
            row["id"] for row in conn.execute("SELECT id FROM expenses ORDER BY id")
        ] == [first, second]


@pytest.mark.parametrize(
    "name, typed, saved",
    [
        ("amount", "0.01", 0.01),
        ("amount", "10000000", 10_000_000),
        ("amount", "10000000.00", 10_000_000),
        ("amount", "99.5", 99.5),
        ("amount", " 42 ", 42),
        ("date", TODAY, TODAY),
        ("date", " 2026-12-01 ", "2026-12-01"),
        ("date", "20261201", "2026-12-01"),
        ("description", "x" * 200, "x" * 200),
        ("description", "", None),
        ("description", "   ", None),
        ("description", "  Tea  ", "Tea"),
        ("description", "'); DROP TABLE expenses; --", "'); DROP TABLE expenses; --"),
        *[("category", category, category) for category in CATEGORIES],
    ],
)
def test_accepted_values(auth_client, name, typed, saved):
    assert add(auth_client, **{name: typed}).status_code == 302
    [expense] = saved_expenses()
    assert expense[name] == saved


def test_missing_description_is_not_shown_as_none(auth_client):
    add(auth_client, description="")

    assert texts_by_class(parse(auth_client.get("/profile")), "pf-td-description") == [
        ""
    ]


# Errors


@pytest.mark.parametrize(
    "changes, error",
    [
        *[
            ({name: value}, REQUIRED)
            for name in ("amount", "category", "date")
            for value in ("", "  ")
        ],
        *[
            ({"amount": amount}, AMOUNT)
            for amount in (
                "0",
                "0.00",
                "-5",
                "+5",
                "abc",
                "nan",
                "inf",
                "1e5",
                "1,000",
                "1.234",
                "5.",
                ".5",
                "1_000",
                "10000000.01",
                "9" * 400,
                "५",
            )
        ],
        ({"category": "food"}, CATEGORY),
        ({"category": "Travel"}, CATEGORY),
        ({"date": "2026-02-30"}, INVALID_DATE),
        ({"date": "yesterday"}, INVALID_DATE),
        ({"date": "2026-12-27"}, FUTURE_DATE),
        ({"date": "20261227"}, FUTURE_DATE),
        ({"description": "x" * 201}, DESCRIPTION),
        # Only the first failure is reported.
        ({"amount": "", "category": "food"}, REQUIRED),
        ({"amount": "0", "category": "food", "date": "2026-12-27"}, AMOUNT),
        ({"category": "food", "date": "2026-12-27"}, CATEGORY),
        ({"date": "2026-12-27", "description": "x" * 201}, FUTURE_DATE),
    ],
)
def test_rejected_values(auth_client, changes, error):
    response = add(auth_client, **changes)
    page = parse(response)

    assert response.status_code == 400
    assert texts_by_class(page, "auth-error") == [error]
    assert saved_expenses() == []

    typed = {name: value.strip() for name, value in {**VALID, **changes}.items()}
    for name in ("amount", "date", "description"):
        assert field(page, name).get("value") == typed[name]
    if typed["category"] in CATEGORIES:
        assert selected_category(page) == typed["category"]


def test_empty_post_is_an_error_not_a_crash(auth_client):
    response = auth_client.post("/expenses/add")

    assert response.status_code == 400
    assert texts_by_class(parse(response), "auth-error") == [REQUIRED]


# Safety


def test_submitted_user_id_is_ignored(auth_client, user):
    other_id = db.create_user("Other User", "other@example.com", "password123")
    add(auth_client, user_id=other_id)

    assert [expense["user_id"] for expense in saved_expenses()] == [user["id"]]


def test_expense_is_not_on_another_users_profile(auth_client):
    add(auth_client)
    db.create_user("Other User", "other@example.com", "password123")
    auth_client.get("/logout")
    auth_client.post(
        "/login", data={"email": "other@example.com", "password": "password123"}
    )

    response = auth_client.get("/profile")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Test lunch" not in html
    assert html.count("No expenses yet.") == 2


def test_html_in_description_is_escaped(auth_client):
    description = '"><b>hi</b>'

    form = add(auth_client, amount="0", description=description)
    assert "<b>hi</b>" not in form.get_data(as_text=True)
    assert field(parse(form), "description").get("value") == description

    add(auth_client, description=description)
    profile = auth_client.get("/profile")
    assert "<b>hi</b>" not in profile.get_data(as_text=True)
    assert texts_by_class(parse(profile), "pf-td-description") == [description]


# Profile


def test_profile_header_links_to_form(auth_client):
    [header] = by_class(parse(auth_client.get("/profile")), "pf-header")

    assert [(text_of(link), link.get("href")) for link in header.iter("a")] == [
        ("Add expense", "/expenses/add")
    ]


@pytest.mark.parametrize("url", ["/profile", "/profile?added=0", "/profile?added=yes"])
def test_profile_has_no_message_without_added(auth_client, url):
    assert by_class(parse(auth_client.get(url)), "auth-success") == []


@pytest.mark.parametrize("action, step", [("edit", 8), ("delete", 9)])
def test_other_expense_routes_are_still_placeholders(auth_client, action, step):
    assert f"coming in Step {step}" in auth_client.get(
        f"/expenses/1/{action}"
    ).get_data(as_text=True)
