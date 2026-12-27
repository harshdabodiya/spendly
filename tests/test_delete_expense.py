"""Tests for .claude/specs/09-delete-expense.md."""

import re
from contextlib import closing
from pathlib import Path

import pytest
from flask import url_for

from database import db
from htmltree import by_class, parse, text_of, texts_by_class

CSS_DIR = Path(__file__).resolve().parent.parent / "static" / "css"
TOO_LARGE_FOR_SQLITE = 2**63
HTML = '"><b>hi</b>'


@pytest.fixture
def expense_id(user):
    return db.create_expense(user["id"], 1450, "Bills", "2026-12-05", "Electricity")


@pytest.fixture
def second_expense_id(user):
    return db.create_expense(user["id"], 99.5, "Food", "2026-12-04", "Lunch")


@pytest.fixture
def other_user_id(temp_db):
    return db.create_user("Other User", "other@example.com", "password123")


@pytest.fixture
def other_expense_id(other_user_id):
    return db.create_expense(other_user_id, 75, "Health", "2026-12-10", "Private")


def delete_url(expense_id):
    return f"/expenses/{expense_id}/delete"


def rows_of(table):
    with closing(db.get_db()) as conn:
        return [dict(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY id")]


def expense_ids():
    return [row["id"] for row in rows_of("expenses")]


# Access


@pytest.mark.parametrize("method", ["get", "post"])
def test_signed_out_visitor_goes_to_login(client, expense_id, method):
    response = getattr(client, method)(delete_url(expense_id))

    assert response.status_code == 302
    assert response.location == "/login"
    assert expense_ids() == [expense_id]


def test_endpoint_keeps_its_name_and_id_argument(app):
    with app.test_request_context():
        assert url_for("delete_expense", id=5) == delete_url(5)


# Ownership


@pytest.mark.parametrize("method", ["get", "post"])
@pytest.mark.parametrize("missing_id", [0, 999999, 2**63 - 1, TOO_LARGE_FOR_SQLITE])
def test_missing_expense_is_not_found(auth_client, expense_id, method, missing_id):
    response = getattr(auth_client, method)(delete_url(missing_id))

    assert response.status_code == 404
    assert expense_ids() == [expense_id]


def test_another_users_expense_looks_missing(auth_client, other_expense_id):
    before = rows_of("expenses")
    missing = auth_client.get(delete_url(999999))
    opened = auth_client.get(delete_url(other_expense_id))
    submitted = auth_client.post(delete_url(other_expense_id))

    assert opened.status_code == submitted.status_code == 404
    assert opened.data == submitted.data == missing.data
    assert rows_of("expenses") == before


# Confirmation page


def test_confirmation_page_shows_the_expense(auth_client, expense_id):
    response = auth_client.get(delete_url(expense_id))
    page = parse(response)

    assert response.status_code == 200
    assert text_of(page.find(".//title")) == "Delete expense — Spendly"
    assert text_of(page.find(".//h1")) == "Delete this expense?"
    assert texts_by_class(page, "auth-subtitle") == ["This can't be undone"]
    details = page.find(".//dl")
    labels = [text_of(label) for label in details.iter("dt")]
    values = [text_of(value) for value in details.iter("dd")]
    assert dict(zip(labels, values, strict=True)) == {
        "Amount": "₹1,450.00",
        "Category": "Bills",
        "Date": "5 Dec 2026",
        "Description": "Electricity",
    }


def test_confirmation_page_form_and_cancel_link(auth_client, expense_id):
    page = parse(auth_client.get(delete_url(expense_id)))
    [form] = page.iter("form")
    [button] = form.iter("button")
    [cancel] = [link for link in page.iter("a") if text_of(link) == "Cancel"]

    assert form.get("method").upper() == "POST"
    assert form.get("action") == delete_url(expense_id)
    assert button.get("type") == "submit"
    assert text_of(button) == "Delete expense"
    assert list(form.iter("input")) == []
    assert cancel.get("href") == "/profile"


def test_confirmation_page_leaves_out_an_empty_description(auth_client, user):
    unnamed = db.create_expense(user["id"], 20, "Transport", "2026-12-19", None)
    page = parse(auth_client.get(delete_url(unnamed)))

    assert [text_of(label) for label in page.iter("dt")] == [
        "Amount",
        "Category",
        "Date",
    ]
    assert "None" not in text_of(page)


@pytest.mark.parametrize("method", ["get", "head"])
@pytest.mark.parametrize("query", ["", "?confirm=1&_method=POST&deleted=1"])
def test_opening_the_page_deletes_nothing(auth_client, expense_id, method, query):
    response = getattr(auth_client, method)(delete_url(expense_id) + query)

    assert response.status_code == 200
    assert expense_ids() == [expense_id]


# Deleting


def test_expense_is_deleted_and_gone_from_profile(
    auth_client, expense_id, second_expense_id
):
    response = auth_client.post(delete_url(expense_id))

    assert response.status_code == 302
    assert response.location == "/profile?deleted=1"
    page = parse(auth_client.get(response.location))
    assert texts_by_class(page, "auth-success") == ["Expense deleted."]
    assert texts_by_class(page, "pf-stat-value") == ["₹99.50", "1", "Food"]
    assert texts_by_class(page, "pf-td-description") == ["Lunch"]


def test_everything_else_stays_the_same(
    auth_client, expense_id, second_expense_id, other_expense_id
):
    expenses, users = rows_of("expenses"), rows_of("users")
    auth_client.post(delete_url(expense_id))

    assert rows_of("expenses") == [e for e in expenses if e["id"] != expense_id]
    assert rows_of("users") == users


def test_deleting_twice_is_not_found(auth_client, expense_id, second_expense_id):
    first = auth_client.post(delete_url(expense_id))
    second = auth_client.post(delete_url(expense_id))

    assert (first.status_code, second.status_code) == (302, 404)
    assert auth_client.get(delete_url(expense_id)).status_code == 404
    assert auth_client.get(f"/expenses/{expense_id}/edit").status_code == 404
    assert expense_ids() == [second_expense_id]


def test_deleting_the_only_expense_empties_the_profile(auth_client, expense_id):
    response = auth_client.post(delete_url(expense_id))
    page = parse(auth_client.get(response.location))

    assert "No expenses yet." in text_of(page)
    assert texts_by_class(page, "pf-stat-value")[:2] == ["₹0.00", "0"]


def test_id_of_a_deleted_expense_is_not_reused(auth_client, user, expense_id):
    auth_client.post(delete_url(expense_id))

    assert db.create_expense(user["id"], 1, "Food", "2026-12-20", None) != expense_id


# Safety


def test_ids_in_the_form_are_ignored(
    auth_client, expense_id, second_expense_id, other_user_id, other_expense_id
):
    own = auth_client.post(
        delete_url(expense_id),
        data={"id": second_expense_id, "user_id": other_user_id},
    )
    other = auth_client.post(
        delete_url(other_expense_id), data={"user_id": other_user_id}
    )

    assert (own.status_code, other.status_code) == (302, 404)
    assert expense_ids() == [second_expense_id, other_expense_id]


def test_html_in_description_is_escaped(auth_client, user):
    expense_id = db.create_expense(user["id"], 10, "Food", "2026-12-20", HTML)
    confirmation = parse(auth_client.get(delete_url(expense_id)))
    profile = parse(auth_client.get("/profile"))
    [link] = by_class(profile, "pf-delete")

    assert HTML in texts_by_class(confirmation, "de-value")
    assert link.get("aria-label") == f"Delete {HTML}"
    assert list(confirmation.iter("b")) == list(profile.iter("b")) == []


# Helper


def test_helper_deletes_once(user, expense_id):
    assert db.delete_expense(expense_id, user["id"]) is True
    assert db.delete_expense(expense_id, user["id"]) is False


def test_helper_needs_the_owner(user, other_user_id, expense_id):
    assert db.delete_expense(expense_id, other_user_id) is False
    assert db.delete_expense(999999, user["id"]) is False
    assert expense_ids() == [expense_id]


# Profile


def test_each_row_links_to_its_own_expense(auth_client, user):
    lunch = db.create_expense(user["id"], 10, "Food", "2026-12-20", "Lunch")
    unnamed = db.create_expense(user["id"], 20, "Transport", "2026-12-19", None)
    rent = db.create_expense(user["id"], 30, "Bills", "2026-12-21", "Rent")

    page = parse(auth_client.get("/profile"))
    links = by_class(page, "pf-delete")

    assert [(link.get("href"), link.get("aria-label")) for link in links] == [
        (delete_url(rent), "Delete Rent"),
        (delete_url(lunch), "Delete Lunch"),
        (delete_url(unnamed), "Delete Transport"),
    ]
    edit_links = by_class(page, "pf-edit")
    assert [auth_client.get(link.get("href")).status_code for link in edit_links] == [
        200,
        200,
        200,
    ]


def test_older_expense_can_be_deleted_through_the_date_filter(auth_client, user):
    old = db.create_expense(user["id"], 10, "Food", "2026-01-05", "Old one")
    for _ in range(10):
        db.create_expense(user["id"], 10, "Food", "2026-12-20", "Recent")

    unfiltered = by_class(parse(auth_client.get("/profile")), "pf-delete")
    filtered = parse(
        auth_client.get("/profile?start_date=2026-01-05&end_date=2026-01-05")
    )
    [link] = by_class(filtered, "pf-delete")

    assert delete_url(old) not in [link.get("href") for link in unfiltered]
    assert auth_client.post(link.get("href")).status_code == 302
    assert old not in expense_ids()


@pytest.mark.parametrize(
    "url", ["/profile", "/profile?deleted=0", "/profile?added=1", "/profile?updated=1"]
)
def test_profile_has_no_deleted_message_without_deleted(auth_client, url):
    assert "Expense deleted." not in text_of(parse(auth_client.get(url)))


@pytest.mark.parametrize("name", ["profile.css", "delete_expense.css"])
def test_stylesheet_has_no_hex_colours(name):
    css = (CSS_DIR / name).read_text(encoding="utf-8")
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)

    assert re.findall(r"#[0-9a-fA-F]{3,8}\b", css) == []
