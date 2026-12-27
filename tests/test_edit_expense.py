"""Tests for .claude/specs/08-edit-expense.md."""

from contextlib import closing
from datetime import date

import pytest

import app as app_module
from database import db
from htmltree import by_class, field, parse, text_of, texts_by_class

TODAY = "2026-12-26"
TOO_LARGE_FOR_SQLITE = 2**63
SAVED = {
    "amount": 250.0,
    "category": "Food",
    "date": "2026-12-20",
    "description": "Lunch",
}
CHANGED = {
    "amount": "300.75",
    "category": "Bills",
    "date": "2026-12-01",
    "description": "Rent",
}


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    class FixedDate(date):
        @classmethod
        def today(cls):
            return cls.fromisoformat(TODAY)

    monkeypatch.setattr(app_module, "date", FixedDate)


@pytest.fixture
def expense_id(user):
    """An expense belonging to `user`, with an old created_at so changes to it show."""
    new_id = db.create_expense(user["id"], **SAVED)
    with closing(db.get_db()) as conn, conn:
        conn.execute(
            "UPDATE expenses SET created_at = '2025-01-01 10:00:00' WHERE id = ?",
            (new_id,),
        )
    return new_id


@pytest.fixture
def other_user_id(temp_db):
    return db.create_user("Other User", "other@example.com", "password123")


@pytest.fixture
def other_expense_id(other_user_id):
    return db.create_expense(other_user_id, 75, "Health", "2026-12-10", "Private")


def edit_url(expense_id):
    return f"/expenses/{expense_id}/edit"


def edit(client, expense_id, **changes):
    return client.post(edit_url(expense_id), data={**CHANGED, **changes})


def all_expenses():
    with closing(db.get_db()) as conn:
        rows = conn.execute("SELECT * FROM expenses ORDER BY id")
        return [dict(row) for row in rows]


def selected_category(page):
    options = page.find(".//select[@name='category']").iter("option")
    [option] = [option for option in options if "selected" in option.attrib]
    return option.get("value")


# Access


@pytest.mark.parametrize("method", ["get", "post"])
def test_signed_out_visitor_goes_to_login(client, expense_id, method):
    before = all_expenses()
    response = getattr(client, method)(edit_url(expense_id), data=CHANGED)

    assert response.status_code == 302
    assert response.location == "/login"
    assert all_expenses() == before


# Ownership


@pytest.mark.parametrize("method", ["get", "post"])
@pytest.mark.parametrize("missing_id", [0, 999999, 2**63 - 1, TOO_LARGE_FOR_SQLITE])
def test_missing_expense_is_not_found(auth_client, expense_id, method, missing_id):
    before = all_expenses()
    response = getattr(auth_client, method)(edit_url(missing_id), data=CHANGED)

    assert response.status_code == 404
    assert all_expenses() == before


@pytest.mark.parametrize("amount", ["300.75", "not a number"])
def test_another_users_expense_looks_missing(auth_client, other_expense_id, amount):
    before = all_expenses()
    missing = auth_client.get(edit_url(999999))
    opened = auth_client.get(edit_url(other_expense_id))
    submitted = edit(auth_client, other_expense_id, amount=amount)

    assert opened.status_code == submitted.status_code == 404
    assert opened.data == submitted.data == missing.data
    assert all_expenses() == before


def test_expense_that_disappears_before_saving_is_not_found(
    auth_client, expense_id, monkeypatch
):
    monkeypatch.setattr(app_module, "update_expense", lambda *args, **kwargs: False)

    assert edit(auth_client, expense_id).status_code == 404


# Form


def test_form_shows_saved_values(auth_client, expense_id):
    response = auth_client.get(edit_url(expense_id))
    page = parse(response)

    assert response.status_code == 200
    assert field(page, "amount").get("value") == "250.00"
    assert selected_category(page) == "Food"
    assert field(page, "date").get("value") == "2026-12-20"
    assert field(page, "date").get("max") == TODAY
    assert field(page, "description").get("value") == "Lunch"
    assert by_class(page, "auth-error") == []


def test_form_has_edit_texts_and_action(auth_client, expense_id):
    page = parse(auth_client.get(edit_url(expense_id)))
    form = page.find(".//form")

    assert text_of(page.find(".//title")) == "Edit expense — Spendly"
    assert text_of(page.find(".//h1")) == "Edit expense"
    assert text_of(form.find(".//button")) == "Save changes"
    assert form.get("method").upper() == "POST"
    assert form.get("action") == edit_url(expense_id)


def test_add_form_keeps_its_own_texts_and_action(auth_client):
    page = parse(auth_client.get("/expenses/add"))
    form = page.find(".//form")

    assert text_of(page.find(".//title")) == "Add expense — Spendly"
    assert text_of(page.find(".//h1")) == "Add an expense"
    assert text_of(form.find(".//button")) == "Add expense"
    assert form.get("action") == "/expenses/add"


def test_large_amount_has_no_thousands_separator(auth_client, user):
    new_id = db.create_expense(user["id"], 10_000_000, "Bills", "2026-12-01", None)
    page = parse(auth_client.get(edit_url(new_id)))

    assert field(page, "amount").get("value") == "10000000.00"


def test_missing_description_is_an_empty_box(auth_client, user):
    new_id = db.create_expense(user["id"], 10, "Food", "2026-12-01", None)
    page = parse(auth_client.get(edit_url(new_id)))

    assert field(page, "description").get("value") == ""


# Success


def test_changes_are_saved_and_shown_on_profile(auth_client, expense_id):
    response = edit(auth_client, expense_id)

    assert response.status_code == 302
    assert response.location == "/profile?updated=1"

    page = parse(auth_client.get(response.location))
    assert texts_by_class(page, "auth-success") == ["Expense updated."]
    assert texts_by_class(page, "pf-stat-value") == ["₹300.75", "1", "Bills"]
    assert texts_by_class(page, "pf-td") == [
        "1 Dec 2026",
        "Rent",
        "Bills",
        "₹300.75",
        "Edit Delete",
    ]


def test_only_the_four_fields_of_that_expense_change(
    auth_client, user, expense_id, other_expense_id
):
    db.create_expense(user["id"], 40, "Transport", "2026-12-21", "Bus")
    [before, *others] = all_expenses()

    edit(auth_client, expense_id)

    assert all_expenses() == [{**before, **CHANGED, "amount": 300.75}, *others]


def test_saving_without_changes_succeeds(auth_client, expense_id):
    before = all_expenses()
    page = parse(auth_client.get(edit_url(expense_id)))
    shown = {
        name: field(page, name).get("value")
        for name in ("amount", "date", "description")
    }

    response = auth_client.post(
        edit_url(expense_id), data={**shown, "category": selected_category(page)}
    )

    assert response.location == "/profile?updated=1"
    assert all_expenses() == before


@pytest.mark.parametrize(
    "name, typed, saved",
    [
        ("amount", " 42 ", 42),
        ("date", TODAY, TODAY),
        ("date", "20261201", "2026-12-01"),
        ("description", "", None),
        ("description", "   ", None),
        ("description", "'; DROP TABLE expenses; --", "'; DROP TABLE expenses; --"),
    ],
)
def test_accepted_values(auth_client, expense_id, name, typed, saved):
    assert edit(auth_client, expense_id, **{name: typed}).status_code == 302
    [expense] = all_expenses()
    assert expense[name] == saved


# Errors


@pytest.mark.parametrize(
    "changes, error",
    [
        ({"amount": ""}, "Amount, category and date are required."),
        (
            {"amount": "1e5"},
            "Enter an amount from ₹0.01 to ₹10,000,000, with up to two decimals.",
        ),
        ({"category": "food"}, "Please choose a category from the list."),
        ({"date": "2026-02-30"}, "Please enter a valid date."),
        ({"date": "2026-12-27"}, "The date can't be in the future."),
        (
            {"description": "x" * 201},
            "Description must be 200 characters or fewer.",
        ),
    ],
)
def test_rejected_values(auth_client, expense_id, changes, error):
    before = all_expenses()
    response = edit(auth_client, expense_id, **changes)
    page = parse(response)

    assert response.status_code == 400
    assert texts_by_class(page, "auth-error") == [error]
    assert all_expenses() == before

    # Still the edit form, with what was typed rather than what is saved.
    assert page.find(".//form").get("action") == edit_url(expense_id)
    typed = {**CHANGED, **changes}
    for name in ("amount", "date", "description"):
        assert field(page, name).get("value") == typed[name]
    if "category" not in changes:
        assert selected_category(page) == typed["category"]


# Safety


def test_submitted_ids_are_ignored(
    auth_client, user, expense_id, other_user_id, other_expense_id
):
    before = all_expenses()
    edit(auth_client, expense_id, id=other_expense_id, user_id=other_user_id)
    after = all_expenses()

    assert after[0]["user_id"] == user["id"]
    assert after[0]["description"] == "Rent"
    assert after[1] == before[1]


def test_get_never_saves(auth_client, expense_id):
    before = all_expenses()
    auth_client.get(edit_url(expense_id), query_string=CHANGED)

    assert all_expenses() == before


@pytest.mark.parametrize("data", [None, CHANGED], ids=["empty", "with form data"])
def test_head_request_to_edit_never_saves(auth_client, expense_id, data):
    before = all_expenses()
    response = auth_client.head(edit_url(expense_id), data=data)

    assert response.status_code == 200
    assert all_expenses() == before


@pytest.mark.parametrize("data", [None, CHANGED], ids=["empty", "with form data"])
def test_head_request_to_add_never_saves(auth_client, data):
    response = auth_client.head("/expenses/add", data=data)

    assert response.status_code == 200
    assert all_expenses() == []


def test_html_in_description_is_escaped(auth_client, expense_id):
    description = '"><b>hi</b>'
    edit(auth_client, expense_id, description=description)

    form = auth_client.get(edit_url(expense_id))
    assert "<b>hi</b>" not in form.get_data(as_text=True)
    assert field(parse(form), "description").get("value") == description

    profile = auth_client.get("/profile")
    assert "<b>hi</b>" not in profile.get_data(as_text=True)
    [link] = by_class(parse(profile), "pf-edit")
    assert link.get("aria-label") == f"Edit {description}"


# Helpers


def test_get_expense_checks_the_owner(user, expense_id, other_user_id):
    assert dict(db.get_expense(expense_id, user["id"])) == all_expenses()[0]
    assert db.get_expense(expense_id, other_user_id) is None
    assert db.get_expense(999999, user["id"]) is None


def test_update_expense_checks_the_owner(user, expense_id, other_user_id):
    before = all_expenses()
    values = (300.75, "Bills", "2026-12-01", None)

    assert db.update_expense(expense_id, other_user_id, *values) is False
    assert db.update_expense(999999, user["id"], *values) is False
    assert all_expenses() == before

    assert db.update_expense(expense_id, user["id"], *values) is True
    assert all_expenses()[0]["description"] is None


# Profile


def test_each_row_links_to_its_own_expense(auth_client, user):
    lunch = db.create_expense(user["id"], 10, "Food", "2026-12-20", "Lunch")
    unnamed = db.create_expense(user["id"], 20, "Transport", "2026-12-19", None)
    rent = db.create_expense(user["id"], 30, "Bills", "2026-12-21", "Rent")

    links = by_class(parse(auth_client.get("/profile")), "pf-edit")

    assert [(link.get("href"), link.get("aria-label")) for link in links] == [
        (edit_url(rent), "Edit Rent"),
        (edit_url(lunch), "Edit Lunch"),
        (edit_url(unnamed), "Edit Transport"),
    ]


@pytest.mark.parametrize("url", ["/profile", "/profile?updated=0", "/profile?added=1"])
def test_profile_has_no_updated_message_without_updated(auth_client, url):
    page = parse(auth_client.get(url))

    assert "Expense updated." not in text_of(page)
