"""Tests for .claude/specs/03-login-and-logout.md.

Spec 04 changed where signing in leads, so redirects that spec 03 sends to `/`
are tested against `/profile` in test_profile.py.
"""

from contextlib import closing

import pytest

from database import db
from htmltree import by_class, field, parse, text_of, texts_by_class

EMPTY = "All fields are required."
INVALID = "Invalid email or password."


def sign_in(client, email="test@example.com", password="password123"):
    return client.post("/login", data={"email": email, "password": password})


def session_data(client):
    with client.session_transaction() as session:
        return dict(session)


def nav_links(page):
    return [text_of(link) for link in by_class(page, "nav-links")[0].iter("a")]


def assert_rejected(client, response, status, message):
    assert response.status_code == status
    assert texts_by_class(parse(response), "auth-error") == [message]
    assert "user_id" not in session_data(client)


# Signing in


def test_login_form_posts_to_login(client):
    response = client.get("/login")
    page = parse(response)

    assert response.status_code == 200
    assert page.find(".//form").get("action") == "/login"
    assert texts_by_class(page, "auth-error") == []


def test_login_stores_only_the_user_id_in_the_session(client, user):
    response = sign_in(client)

    assert response.status_code == 302
    assert session_data(client) == {"user_id": user["id"]}


def test_login_clears_earlier_session_data(client, user):
    with client.session_transaction() as session:
        session["stale"] = "value"

    sign_in(client)

    assert session_data(client) == {"user_id": user["id"]}


def test_login_signs_in_the_matching_user(client, user):
    other_id = db.create_user("Other User", "other@example.com", "different456")

    sign_in(client, "other@example.com", "different456")

    assert session_data(client) == {"user_id": other_id}


def test_login_trims_and_lowercases_email(client, user):
    sign_in(client, email=" TEST@Example.com ")

    assert session_data(client) == {"user_id": user["id"]}


def test_demo_user_can_sign_in_with_seven_character_password(client):
    db.seed_db()

    sign_in(client, "demo@spendly.com", "demo123")

    assert session_data(client) == {"user_id": db.get_user_by_email("demo@spendly.com")["id"]}


def test_newly_registered_user_can_sign_in(client):
    client.post("/register", data={"name": "New User", "email": "New@Example.com", "password": "secret-8"})

    sign_in(client, "new@example.com", "secret-8")

    assert session_data(client) == {"user_id": db.get_user_by_email("new@example.com")["id"]}


def test_session_cookie_is_http_only_and_same_site_lax(client, user):
    attributes = sign_in(client).headers["Set-Cookie"].split("; ")

    assert "HttpOnly" in attributes
    assert "SameSite=Lax" in attributes


# Validation


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"email": "test@example.com"},
        {"password": "password123"},
        {"email": "", "password": "password123"},
        {"email": "   ", "password": "password123"},
        {"email": "test@example.com", "password": ""},
    ],
    ids=["nothing", "no-password", "no-email", "empty-email", "blank-email", "empty-password"],
)
def test_login_rejects_empty_fields(client, user, data):
    assert_rejected(client, client.post("/login", data=data), 400, EMPTY)


@pytest.mark.parametrize(
    "email, password",
    [
        ("test@example.com", "wrong-password"),
        ("test@example.com", "PASSWORD123"),
        ("test@example.com", " password123 "),
        ("nobody@example.com", "password123"),
        ("' OR 1=1 --", "password123"),
    ],
    ids=["wrong-password", "wrong-case", "padded-password", "unknown-email", "sql-injection"],
)
def test_login_rejects_bad_credentials_with_one_message(client, user, email, password):
    assert_rejected(client, sign_in(client, email, password), 401, INVALID)


@pytest.mark.parametrize(
    "email, password",
    [
        ("test@example.com", ""),
        ("test@example.com", "wrong-password"),
        ("nobody@example.com", "wrong-password"),
    ],
    ids=["empty-password", "wrong-password", "unknown-email"],
)
def test_login_error_keeps_email(client, user, email, password):
    page = parse(sign_in(client, email, password))

    assert texts_by_class(page, "auth-error") != []
    assert field(page, "email").get("value") == email


@pytest.mark.parametrize("email", ["", "test@example.com"], ids=["empty-email", "wrong-password"])
def test_login_error_never_sends_password_back(client, user, email):
    response = sign_in(client, email, "wrong-password")

    assert response.status_code in (400, 401)
    assert "wrong-password" not in response.get_data(as_text=True)
    assert field(parse(response), "password").get("value", "") == ""


def test_login_error_shows_html_in_email_literally(client):
    response = sign_in(client, '"><b>x</b>', "password123")

    assert "<b>x</b>" not in response.get_data(as_text=True)
    assert field(parse(response), "email").get("value") == '"><b>x</b>'


# While signed in


@pytest.mark.parametrize("url", ["/terms", "/privacy"])
def test_navbar_shows_name_and_sign_out_when_signed_in(auth_client, url):
    for _ in range(2):  # The second request is a page refresh.
        page = parse(auth_client.get(url))

        assert texts_by_class(page, "nav-user") == ["Test User"]
        assert "Sign out" in nav_links(page)
        assert not {"Sign in", "Get started"} & set(nav_links(page))


def test_sign_out_link_has_nav_cta_class(auth_client):
    # style.css hides navbar links without this class on phones.
    links = by_class(parse(auth_client.get("/terms")), "nav-cta")

    assert [(text_of(link), link.get("href")) for link in links] == [("Sign out", "/logout")]


@pytest.mark.parametrize("url", ["/", "/terms", "/privacy"])
def test_navbar_shows_sign_in_and_get_started_when_signed_out(client, url):
    response = client.get(url)
    page = parse(response)

    assert response.status_code == 200
    assert nav_links(page) == ["Sign in", "Get started"]
    assert by_class(page, "nav-user") == []


def test_landing_page_offers_sign_up_when_signed_out(client):
    page = parse(client.get("/"))

    assert "Create free account" in text_of(page)
    assert len(by_class(page, "cta-section")) == 1


def test_landing_page_hides_sign_up_but_keeps_video_when_signed_in(auth_client):
    response = auth_client.get("/")
    assert response.status_code == 200, "signed-in users should be able to open the landing page"

    page = parse(response)
    assert "Create free account" not in text_of(page)
    assert by_class(page, "cta-section") == []
    assert "See how it works" in [text_of(button) for button in page.iter("button")]


def test_login_while_signed_in_ignores_the_form(auth_client, user):
    db.create_user("Other User", "other@example.com", "different456")

    response = sign_in(auth_client, "other@example.com", "different456")

    assert response.status_code == 302
    assert session_data(auth_client) == {"user_id": user["id"]}


def test_deleted_user_is_treated_as_signed_out(auth_client, user):
    with closing(db.get_db()) as conn, conn:
        conn.execute("DELETE FROM users WHERE id = ?", (user["id"],))

    response = auth_client.get("/")

    assert response.status_code == 200
    assert nav_links(parse(response)) == ["Sign in", "Get started"]
    assert session_data(auth_client) == {}


def test_static_files_do_not_look_up_the_user(auth_client, tmp_path, monkeypatch):
    # Any lookup would fail, because this database can't be opened.
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "missing" / "test.db")

    assert auth_client.get("/static/css/style.css").status_code == 200


# Signing out


def test_logout_clears_session_and_redirects_to_landing(auth_client):
    response = auth_client.get("/logout")

    assert response.status_code == 302
    assert response.location == "/"
    assert session_data(auth_client) == {}


def test_user_stays_signed_out_after_logout(auth_client):
    auth_client.get("/logout")

    for _ in range(2):  # The second request is a page refresh.
        assert nav_links(parse(auth_client.get("/"))) == ["Sign in", "Get started"]


def test_logout_when_signed_out_redirects_to_landing(client):
    response = client.get("/logout")

    assert response.status_code == 302
    assert response.location == "/"


# Lookup helpers


def test_get_user_by_email_returns_matching_row(user):
    assert tuple(db.get_user_by_email("test@example.com")) == tuple(user)


def test_get_user_by_id_returns_matching_row(app):
    db.create_user("First User", "first@example.com", "password123")
    user_id = db.create_user("Second User", "second@example.com", "password123")

    assert db.get_user_by_id(user_id)["email"] == "second@example.com"


def test_user_lookups_return_none_when_missing(user):
    assert db.get_user_by_email("nobody@example.com") is None
    assert db.get_user_by_id(user["id"] + 1) is None
