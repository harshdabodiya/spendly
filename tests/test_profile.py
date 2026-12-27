"""Tests for .claude/specs/04-profile-page-design.md, with the real figures added in Step 5."""

import re
from contextlib import closing
from pathlib import Path

import pytest

from database import db
from htmltree import by_class, parse, text_of

EXPENSES = [
    ("2026-12-24", 250.00, "Food", "Lunch"),
    ("2026-12-22", 120.00, "Transport", "Auto rickshaw"),
    ("2026-12-20", 1450.00, "Bills", "Electricity bill"),
    ("2026-12-17", 640.00, "Health", "Pharmacy"),
    ("2026-12-14", 499.00, "Entertainment", "Movie tickets"),
    ("2026-12-11", 1899.00, "Shopping", "T-shirt and jeans"),
    ("2026-12-08", 860.50, "Food", "Groceries"),
    ("2026-12-04", 300.00, "Other", "Birthday gift"),
]

# Largest first: the totals of the expenses above.
CATEGORIES = [
    ("Shopping", "₹1,899.00", 32),
    ("Bills", "₹1,450.00", 24),
    ("Food", "₹1,110.50", 18),
    ("Health", "₹640.00", 11),
    ("Entertainment", "₹499.00", 8),
    ("Other", "₹300.00", 5),
    ("Transport", "₹120.00", 2),
]

RECENT = [
    ["24 Dec 2026", "Lunch", "Food", "₹250.00"],
    ["22 Dec 2026", "Auto rickshaw", "Transport", "₹120.00"],
    ["20 Dec 2026", "Electricity bill", "Bills", "₹1,450.00"],
    ["17 Dec 2026", "Pharmacy", "Health", "₹640.00"],
    ["14 Dec 2026", "Movie tickets", "Entertainment", "₹499.00"],
    ["11 Dec 2026", "T-shirt and jeans", "Shopping", "₹1,899.00"],
    ["8 Dec 2026", "Groceries", "Food", "₹860.50"],
    ["4 Dec 2026", "Birthday gift", "Other", "₹300.00"],
]


@pytest.fixture
def expenses(user):
    """The expenses above, belonging to `user`."""
    with closing(db.get_db()) as conn, conn:
        conn.executemany(
            "INSERT INTO expenses (user_id, date, amount, category, description) VALUES (?, ?, ?, ?, ?)",
            [(user["id"], *expense) for expense in EXPENSES],
        )


@pytest.fixture
def profile_page(auth_client, expenses):
    """The parsed profile page of a user with the expenses above."""
    response = auth_client.get("/profile")
    assert response.status_code == 200
    return parse(response)


def sign_in_as(client, name, email="someone@example.com"):
    user_id = db.create_user(name, email, "password123")
    client.post("/login", data={"email": email, "password": "password123"})
    return user_id


def category_section_text(page):
    return (
        text_of(page)
        .partition("Spending by category")[2]
        .partition("Recent expenses")[0]
    )


# Access and redirects


def test_profile_redirects_signed_out_visitor_to_login(client):
    response = client.get("/profile")

    assert response.status_code == 302
    assert response.location == "/login"


def test_login_redirects_to_profile(client, user):
    response = client.post(
        "/login", data={"email": user["email"], "password": "password123"}
    )

    assert response.status_code == 302
    assert response.location == "/profile"


@pytest.mark.parametrize("url", ["/login", "/register"])
def test_auth_pages_redirect_signed_in_user_to_profile(auth_client, url):
    response = auth_client.get(url)

    assert response.status_code == 302
    assert response.location == "/profile"


def test_register_post_redirects_signed_in_user_without_creating_account(auth_client):
    response = auth_client.post(
        "/register",
        data={"name": "New User", "email": "new@example.com", "password": "secret-8"},
    )

    assert response.status_code == 302
    assert response.location == "/profile"
    assert db.get_user_by_email("new@example.com") is None


def test_profile_redirects_to_login_after_logout(auth_client):
    auth_client.get("/logout")

    assert auth_client.get("/profile").location == "/login"


def test_profile_redirects_to_login_when_user_was_deleted(auth_client, user):
    with closing(db.get_db()) as conn, conn:
        conn.execute("DELETE FROM users WHERE id = ?", (user["id"],))

    response = auth_client.get("/profile")

    assert response.status_code == 302
    assert response.location == "/login"


def test_profile_is_not_stored_by_the_browser(auth_client):
    # Otherwise the Back button could show the page after signing out.
    assert "no-store" in auth_client.get("/profile").headers.get("Cache-Control", "")


# Account header


def test_profile_shows_name_as_heading_and_email(profile_page):
    assert [text_of(heading) for heading in profile_page.iter("h1")] == ["Test User"]
    assert "test@example.com" in text_of(profile_page)


def test_profile_shows_join_month(auth_client, user):
    with closing(db.get_db()) as conn, conn:
        conn.execute(
            "UPDATE users SET created_at = ? WHERE id = ?",
            ("2025-11-18 10:23:00", user["id"]),
        )

    assert "Member since November 2025" in text_of(parse(auth_client.get("/profile")))


def test_profile_avatar_is_first_letter_in_uppercase(client):
    sign_in_as(client, "zoya khan")
    page = parse(client.get("/profile"))

    assert "Z" in [text_of(element) for element in page.iter()]


def test_profile_shows_only_the_signed_in_user(client, user):
    sign_in_as(client, "Other User", "other@example.com")
    text = text_of(parse(client.get("/profile")))

    assert "other@example.com" in text
    assert "test@example.com" not in text


def test_profile_shows_html_in_name_literally(client):
    sign_in_as(client, "<b>Test</b>")
    response = client.get("/profile")
    page = parse(response)

    assert "<b>Test</b>" not in response.get_data(as_text=True)
    assert text_of(page.find(".//h1")) == "<b>Test</b>"
    assert text_of(by_class(page, "nav-user")[0]) == "<b>Test</b>"


def test_profile_does_not_contain_password_hash(auth_client, user):
    response = auth_client.get("/profile")

    assert response.status_code == 200
    assert user["password_hash"] not in response.get_data(as_text=True)


# Spending


def test_profile_sections_are_in_order(profile_page):
    text = text_of(profile_page)
    positions = [
        text.index(label)
        for label in (
            "Member since",
            "Total spent",
            "Spending by category",
            "Recent expenses",
        )
    ]

    assert positions == sorted(positions)


@pytest.mark.parametrize(
    "card", ["Total spent ₹6,018.50", "Expenses 8", "Top category Shopping"]
)
def test_profile_summary_shows_figures(profile_page, card):
    assert card in text_of(profile_page)


def test_profile_lists_categories_from_largest_to_smallest(profile_page):
    names = "|".join(name for name, _, _ in CATEGORIES)

    assert re.findall(names, category_section_text(profile_page)) == [
        name for name, _, _ in CATEGORIES
    ]


@pytest.mark.parametrize("name, amount, percent", CATEGORIES)
def test_profile_category_shows_amount_and_percent_as_text(
    profile_page, name, amount, percent
):
    names = "|".join(other for other, _, _ in CATEGORIES)
    row = re.split(names, category_section_text(profile_page).partition(name)[2])[0]

    assert set(row.split()) == {amount, f"{percent}%"}


def test_profile_bar_widths_match_percentages(profile_page):
    # Bar widths are the only inline styles the spec allows.
    styles = [
        element.get("style") for element in profile_page.iter() if element.get("style")
    ]
    widths = [re.fullmatch(r"\s*width:\s*(\d+)%;?\s*", style)[1] for style in styles]

    assert [int(width) for width in widths] == [percent for _, _, percent in CATEGORIES]


def test_profile_recent_expenses_table(profile_page):
    table = profile_page.find(".//table")
    rows = [[text_of(cell) for cell in row.iter("td")] for row in table.iter("tr")]

    assert [text_of(cell) for cell in table.iter("th")] == [
        "Date",
        "Description",
        "Category",
        "Amount",
        "Actions",
    ]
    assert [row for row in rows if row] == [[*row, "Edit Delete"] for row in RECENT]


# Date filter


@pytest.mark.parametrize(
    "value, expected",
    [
        ("2026-12-24", "24 Dec 2026"),
        ("2026-12-24 10:23:00", "24 Dec 2026"),
        ("2025-01-31 23:59:59", "31 Jan 2025"),
    ],
)
def test_display_date_filter(app, value, expected):
    assert app.jinja_env.filters["display_date"](value) == expected


# Navbar link and styles


@pytest.mark.parametrize("url", ["/profile", "/terms", "/privacy"])
def test_navbar_name_links_to_profile(auth_client, url):
    response = auth_client.get(url)
    assert response.status_code == 200, f"signed-in users should be able to open {url}"

    links = by_class(parse(response), "nav-user")
    assert [(link.tag, link.get("href"), text_of(link)) for link in links] == [
        ("a", "/profile", "Test User")
    ]


def test_profile_loads_its_own_stylesheet(profile_page):
    assert "/static/css/profile.css" in [
        link.get("href") for link in profile_page.iter("link")
    ]


def test_profile_css_has_no_hex_colours(app):
    css = (Path(app.static_folder) / "css" / "profile.css").read_text(encoding="utf-8")

    assert re.findall(r":[^;{}]*#[0-9a-fA-F]{3,8}\b", css) == []
