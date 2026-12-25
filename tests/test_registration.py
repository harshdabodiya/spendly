"""Tests for .claude/specs/02-registration.md."""

import sqlite3
from contextlib import closing

import pytest
from werkzeug.security import check_password_hash

from database import db
from htmltree import field, parse, texts_by_class

EMPTY = "All fields are required."
BAD_EMAIL = "Please enter a valid email address."
SHORT_PASSWORD = "Password must be at least 8 characters."
DUPLICATE = "An account with this email already exists."

VALID = {"name": "New User", "email": "new.user@example.com", "password": "secret-8"}


def all_users():
    with closing(db.get_db()) as conn:
        return conn.execute("SELECT * FROM users ORDER BY id").fetchall()


def register(client, **changes):
    return client.post("/register", data=VALID | changes)


def assert_rejected(response, message):
    assert response.status_code == 400
    assert texts_by_class(parse(response), "auth-error") == [message]


# Form


def test_register_page_shows_empty_form_without_error(client):
    response = client.get("/register")
    page = parse(response)

    assert response.status_code == 200
    assert texts_by_class(page, "auth-error") == []
    assert [field(page, name).get("value", "") for name in ("name", "email", "password")] == ["", "", ""]


def test_register_form_posts_to_register_with_password_minlength(client):
    page = parse(client.get("/register"))

    assert page.find(".//form").get("action") == "/register"
    assert field(page, "password").get("minlength") == "8"


# Success


def test_register_redirects_to_login_with_success_flag(client):
    response = register(client)

    assert response.status_code == 302
    assert response.location == "/login?registered=1"


def test_login_page_shows_success_message_after_registering(client):
    page = parse(client.post("/register", data=VALID, follow_redirects=True))

    assert texts_by_class(page, "auth-success") == ["Account created. Please sign in."]


@pytest.mark.parametrize("url", ["/login", "/login?registered=0"])
def test_login_page_has_no_success_message_without_flag(client, url):
    response = client.get(url)

    assert response.status_code == 200
    assert "Account created" not in response.get_data(as_text=True)


def test_register_stores_name_and_email(client):
    register(client)

    assert [(row["name"], row["email"]) for row in all_users()] == [("New User", "new.user@example.com")]


def test_register_stores_password_as_werkzeug_hash(client):
    register(client)
    stored = all_users()[0]["password_hash"]

    assert VALID["password"] not in stored
    assert check_password_hash(stored, VALID["password"])


def test_register_trims_name_and_normalises_email(client):
    register(client, name="  New User  ", email=" New.User@Example.com ")

    assert [(row["name"], row["email"]) for row in all_users()] == [("New User", "new.user@example.com")]


def test_register_keeps_password_exactly_as_typed(client):
    # Eight characters only when the outer spaces are counted.
    response = register(client, password=" Abc 12 ")

    assert response.status_code == 302
    assert check_password_hash(all_users()[0]["password_hash"], " Abc 12 ")


@pytest.mark.parametrize("name", ["Robert'); DROP TABLE users;--", "आशा राव"])
def test_register_stores_unusual_names_unchanged(client, name):
    register(client, name=name)

    assert [row["name"] for row in all_users()] == [name]


def test_register_does_not_sign_the_user_in(client):
    register(client)

    with client.session_transaction() as session:
        assert "user_id" not in session


# Validation


@pytest.mark.parametrize("missing", ["name", "email", "password"])
def test_register_rejects_missing_field(client, missing):
    data = {name: value for name, value in VALID.items() if name != missing}

    assert_rejected(client.post("/register", data=data), EMPTY)
    assert all_users() == []


@pytest.mark.parametrize(
    "changes",
    [{"name": ""}, {"name": "   "}, {"email": ""}, {"email": "   "}, {"password": ""}],
)
def test_register_rejects_blank_field(client, changes):
    assert_rejected(register(client, **changes), EMPTY)
    assert all_users() == []


@pytest.mark.parametrize(
    "email",
    ["abc", "abc@", "@example.com", "abc@example", "abc@.com", "abc@example.", "a bc@example.com", "abc@exam ple.com"],
)
def test_register_rejects_malformed_email(client, email):
    assert_rejected(register(client, email=email), BAD_EMAIL)
    assert all_users() == []


def test_register_rejects_seven_character_password(client):
    assert_rejected(register(client, password="1234567"), SHORT_PASSWORD)
    assert all_users() == []


def test_register_accepts_eight_character_password(client):
    assert register(client, password="12345678").status_code == 302
    assert len(all_users()) == 1


@pytest.mark.parametrize("email", ["test@example.com", "TEST@example.com", " Test@Example.com "])
def test_register_rejects_email_already_registered(client, user, email):
    assert_rejected(register(client, email=email), DUPLICATE)
    assert [tuple(row) for row in all_users()] == [tuple(user)]


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"email": "abc", "password": ""}, EMPTY),
        ({"email": "abc", "password": "short"}, BAD_EMAIL),
        ({"email": "test@example.com", "password": "short"}, SHORT_PASSWORD),
    ],
    ids=["empty-before-email", "email-before-password", "password-before-duplicate"],
)
def test_register_reports_first_failed_check(client, user, changes, message):
    assert_rejected(register(client, **changes), message)


# The form after an error


@pytest.mark.parametrize(
    "changes",
    [
        {"name": ""},
        {"email": ""},
        {"password": ""},
        {"email": "abc"},
        {"password": "hunter2"},
        {"email": "test@example.com"},
    ],
    ids=["empty-name", "empty-email", "empty-password", "bad-email", "short-password", "duplicate"],
)
def test_register_error_keeps_name_and_email(client, user, changes):
    submitted = VALID | changes
    page = parse(register(client, **changes))

    assert field(page, "name").get("value") == submitted["name"]
    assert field(page, "email").get("value") == submitted["email"]


@pytest.mark.parametrize(
    "changes",
    [{"name": ""}, {"email": "abc"}, {"password": "hunter2"}, {"email": "test@example.com"}],
    ids=["empty-name", "bad-email", "short-password", "duplicate"],
)
def test_register_error_never_sends_password_back(client, user, changes):
    response = register(client, **changes)

    assert response.status_code == 400
    assert (VALID | changes)["password"] not in response.get_data(as_text=True)
    assert field(parse(response), "password").get("value", "") == ""


def test_register_error_shows_html_in_name_literally(client):
    response = register(client, name="<b>Test</b>", password="short")

    assert "<b>Test</b>" not in response.get_data(as_text=True)
    assert field(parse(response), "name").get("value") == "<b>Test</b>"


# create_user()


def test_create_user_returns_new_id(app):
    user_id = db.create_user("New User", "new.user@example.com", "secret-8")

    assert [row["id"] for row in all_users()] == [user_id]


def test_create_user_raises_integrity_error_for_duplicate_email(user):
    with pytest.raises(sqlite3.IntegrityError):
        db.create_user("Someone Else", user["email"], "secret-8")
