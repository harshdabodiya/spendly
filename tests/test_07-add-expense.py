"""Tests for .claude/specs/07-add-expense.md."""

import re
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from flask import url_for

import app as app_module
from database import db
from htmltree import by_class, field, parse, text_of, texts_by_class

URL = "/expenses/add"
ADDED_URL = "/profile?added=1"

TODAY = "2026-03-15"
YESTERDAY = "2026-03-14"
TOMORROW = "2026-03-16"

CATEGORIES = [
    "Food",
    "Transport",
    "Bills",
    "Health",
    "Entertainment",
    "Shopping",
    "Other",
]
FIELDS = ("amount", "category", "date", "description")

REQUIRED = "Amount, category and date are required."
BAD_AMOUNT = "Enter an amount from ₹0.01 to ₹10,000,000, with up to two decimals."
BAD_CATEGORY = "Please choose a category from the list."
BAD_DATE = "Please enter a valid date."
FUTURE_DATE = "The date can't be in the future."
LONG_DESCRIPTION = "Description must be 200 characters or fewer."

VALID = {
    "amount": "100.50",
    "category": "Food",
    "date": TODAY,
    "description": "Test lunch",
}

PROFILE_CSS = Path(__file__).resolve().parent.parent / "static" / "css" / "profile.css"


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    """Fix the app's idea of today, so nothing here can fail around midnight."""

    class FixedDate(date):
        @classmethod
        def today(cls):
            return cls.fromisoformat(TODAY)

    monkeypatch.setattr(app_module, "date", FixedDate)


@pytest.fixture
def other_user(temp_db):
    """A second registered user's id."""
    return db.create_user("Other User", "other@example.com", "password123")


def saved_expenses():
    """Return every expense in the database, oldest first."""
    with closing(db.get_db()) as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM expenses ORDER BY id")]


def insert_expense(user_id, day, amount, category, description):
    """Set up existing data without going through the code under test."""
    with closing(db.get_db()) as conn, conn:
        conn.execute(
            "INSERT INTO expenses (user_id, date, amount, category, description) VALUES (?, ?, ?, ?, ?)",
            (user_id, day, amount, category, description),
        )


def submit(client, **changes):
    """Post a valid expense with some fields replaced."""
    return client.post(URL, data={**VALID, **changes})


def get_page(client, url):
    response = client.get(url)
    assert (
        response.status_code == 200
    ), f"Expected 200 from {url}, got {response.status_code}"
    return parse(response)


def category_select(page):
    select = page.find(".//select[@name='category']")
    assert select is not None, "Expected a <select name='category'>"
    return select


def option_value(option):
    return option.get("value", text_of(option))


def selected_categories(page):
    """Return the values of the options marked as selected."""
    return [
        option_value(o)
        for o in category_select(page).iter("option")
        if o.get("selected") is not None
    ]


def assert_redirects_to(response, expected):
    assert (
        response.status_code == 302
    ), f"Expected a 302 redirect, got {response.status_code}"
    target = urlsplit(response.location)
    actual = target.path + (f"?{target.query}" if target.query else "")
    assert actual == expected, f"Expected a redirect to {expected}, got {actual}"


def assert_saved_one(response):
    assert_redirects_to(response, ADDED_URL)
    rows = saved_expenses()
    assert len(rows) == 1, f"Expected exactly one saved expense, got {len(rows)}"
    return rows[0]


def assert_rejected(response, message):
    """Check for a 400 with this error and nothing saved, and return the page."""
    assert response.status_code == 400, f"Expected 400, got {response.status_code}"
    page = parse(response)
    assert texts_by_class(page, "auth-error") == [message]
    assert saved_expenses() == [], "A rejected expense must not be saved"
    return page


def links_to(element, path):
    return [a for a in element.iter("a") if urlsplit(a.get("href", "")).path == path]


class TestRouteAndAccess:
    def test_endpoint_name_is_add_expense(self, app):
        with app.test_request_context():
            assert url_for("add_expense") == URL

    def test_get_signed_out_redirects_to_login(self, client):
        assert_redirects_to(client.get(URL), "/login")

    @pytest.mark.parametrize(
        "data",
        [VALID, {}, {**VALID, "amount": "abc"}],
        ids=["valid", "empty", "invalid"],
    )
    def test_post_signed_out_redirects_to_login_and_saves_nothing(
        self, client, user, data
    ):
        response = client.post(URL, data={**data, "user_id": user["id"]})

        assert_redirects_to(response, "/login")
        assert saved_expenses() == []

    def test_get_with_values_in_the_query_string_saves_nothing(self, auth_client):
        response = auth_client.get(URL, query_string=VALID)

        assert response.status_code == 200
        assert saved_expenses() == []

    def test_session_cookie_stays_samesite_lax(self, app):
        assert app.config["SESSION_COOKIE_SAMESITE"] == "Lax"


class TestForm:
    def test_form_has_title_and_heading(self, auth_client):
        page = get_page(auth_client, URL)

        assert text_of(page.find(".//title")) == "Add expense — Spendly"
        headings = [text_of(e) for e in page.iter() if re.fullmatch(r"h[1-6]", e.tag)]
        assert "Add an expense" in headings

    def test_form_posts_to_add_expense(self, auth_client):
        forms = [
            f for f in get_page(auth_client, URL).iter("form") if f.get("action") == URL
        ]

        assert len(forms) == 1, "Expected one form posting to /expenses/add"
        assert forms[0].get("method", "").upper() == "POST"

    def test_every_field_has_a_visible_label(self, auth_client):
        page = get_page(auth_client, URL)
        labels = {label.get("for"): text_of(label) for label in page.iter("label")}
        controls = [
            field(page, "amount"),
            category_select(page),
            field(page, "date"),
            field(page, "description"),
        ]

        assert all(
            control is not None for control in controls
        ), "A form field is missing"
        assert [labels.get(control.get("id")) for control in controls] == [
            "Amount (₹)",
            "Category",
            "Date",
            "Description (optional)",
        ]

    def test_amount_input_attributes(self, auth_client):
        amount = field(get_page(auth_client, URL), "amount")

        assert amount.get("type") == "number"
        assert float(amount.get("min")) == 0.01
        assert float(amount.get("max")) == 10_000_000
        assert amount.get("step") == "0.01"
        assert amount.get("required") is not None
        assert amount.get("autofocus") is not None

    def test_date_and_description_input_attributes(self, auth_client):
        page = get_page(auth_client, URL)
        day = field(page, "date")
        description = field(page, "description")

        assert day.get("type") == "date"
        assert day.get("max") == TODAY
        assert day.get("required") is not None
        assert description.get("type") == "text"
        assert description.get("maxlength") == "200"
        assert description.get("required") is None, "The description is optional"

    def test_category_lists_placeholder_then_categories_in_order(self, auth_client):
        select = category_select(get_page(auth_client, URL))
        options = [(option_value(o), text_of(o)) for o in select.iter("option")]

        assert options == [("", "Choose a category")] + [
            (name, name) for name in CATEGORIES
        ]
        assert select.get("required") is not None

    def test_new_form_starts_with_today_and_nothing_else(self, auth_client):
        page = get_page(auth_client, URL)

        assert field(page, "date").get("value") == TODAY
        assert field(page, "amount").get("value", "") == ""
        assert field(page, "description").get("value", "") == ""
        assert selected_categories(page) in ([], [""]), "No category should be chosen"
        assert by_class(page, "auth-error") == []

    def test_form_has_submit_button_and_back_link_below(self, auth_client):
        page = get_page(auth_client, URL)
        form = next(f for f in page.iter("form") if f.get("action") == URL)
        buttons = [
            text_of(b)
            for b in form.iter("button")
            if b.get("type", "submit") == "submit"
        ]
        buttons += [
            i.get("value") for i in form.iter("input") if i.get("type") == "submit"
        ]
        elements = list(page.iter())
        back = [
            a for a in links_to(page, "/profile") if text_of(a) == "Back to profile"
        ]

        assert buttons == ["Add expense"]
        assert len(back) == 1, "Expected a 'Back to profile' link"
        assert elements.index(back[0]) > elements.index(form)

    def test_error_is_shown_above_the_form(self, auth_client):
        page = assert_rejected(submit(auth_client, amount=""), REQUIRED)
        elements = list(page.iter())
        form = next(f for f in page.iter("form") if f.get("action") == URL)

        assert elements.index(by_class(page, "auth-error")[0]) < elements.index(form)

    def test_form_has_no_inline_javascript_or_styles(self, auth_client):
        page = get_page(auth_client, URL)

        assert [e.tag for e in page.iter() if e.get("style") is not None] == []
        assert [
            e.tag
            for e in page.iter()
            if any(name.startswith("on") for name in e.keys())
        ] == []
        assert [s for s in page.iter("script") if text_of(s)] == []


class TestSuccess:
    def test_valid_expense_is_saved_for_the_signed_in_user(self, auth_client, user):
        row = assert_saved_one(submit(auth_client))

        assert row["user_id"] == user["id"]
        assert row["amount"] == 100.50
        assert row["category"] == "Food"
        assert row["date"] == TODAY
        assert row["description"] == "Test lunch"
        assert row["created_at"], "created_at should be filled by its default"

    def test_profile_shows_message_expense_and_new_total(self, auth_client, user):
        insert_expense(user["id"], YESTERDAY, 250, "Bills", "Earlier")
        response = submit(auth_client)
        assert_redirects_to(response, ADDED_URL)

        page = get_page(auth_client, response.location)

        assert texts_by_class(page, "auth-success") == ["Expense added."]
        assert texts_by_class(page, "pf-stat-value") == ["₹350.50", "2", "Bills"]
        assert texts_by_class(page, "pf-td-description") == ["Test lunch", "Earlier"]

    def test_refreshing_the_profile_does_not_save_again(self, auth_client):
        response = submit(auth_client)
        assert_redirects_to(response, ADDED_URL)

        get_page(auth_client, response.location)
        get_page(auth_client, response.location)

        assert len(saved_expenses()) == 1

    def test_newly_registered_user_can_add_a_first_expense(self, client):
        client.post(
            "/register",
            data={"name": "New", "email": "new@example.com", "password": "password123"},
        )
        client.post(
            "/login", data={"email": "new@example.com", "password": "password123"}
        )
        assert "No expenses yet." in text_of(get_page(client, "/profile"))

        row = assert_saved_one(submit(client))
        page = get_page(client, ADDED_URL)

        assert row["user_id"] == db.get_user_by_email("new@example.com")["id"]
        assert "No expenses yet." not in text_of(page)
        assert texts_by_class(page, "pf-stat-value") == ["₹100.50", "1", "Food"]

    def test_last_months_expense_follows_the_date_filter(self, auth_client):
        assert_saved_one(submit(auth_client, date="2026-02-10"))

        that_day = get_page(
            auth_client, "/profile?start_date=2026-02-10&end_date=2026-02-10"
        )
        this_month = get_page(
            auth_client, f"/profile?start_date=2026-03-01&end_date={TODAY}"
        )

        assert texts_by_class(that_day, "pf-td-description") == ["Test lunch"]
        assert texts_by_class(this_month, "pf-td-description") == []


class TestAcceptedValues:
    @pytest.mark.parametrize(
        "typed, stored",
        [
            ("0.01", 0.01),
            ("10000000", 10_000_000),
            ("10000000.00", 10_000_000),
            ("99.5", 99.5),
            ("1", 1),
        ],
    )
    def test_amount_is_accepted(self, auth_client, typed, stored):
        assert assert_saved_one(submit(auth_client, amount=typed))["amount"] == stored

    @pytest.mark.parametrize("category", CATEGORIES)
    def test_every_listed_category_is_accepted(self, auth_client, category):
        assert (
            assert_saved_one(submit(auth_client, category=category))["category"]
            == category
        )

    @pytest.mark.parametrize("day", [TODAY, YESTERDAY, "2024-02-29"])
    def test_today_and_past_dates_are_accepted(self, auth_client, day):
        assert assert_saved_one(submit(auth_client, date=day))["date"] == day

    def test_date_is_saved_normalised(self, auth_client):
        assert (
            assert_saved_one(submit(auth_client, date="20260314"))["date"] == YESTERDAY
        )

    @pytest.mark.parametrize(
        "description", ["x" * 200, "₹" * 200], ids=["ascii", "non-ascii"]
    )
    def test_200_character_description_is_accepted(self, auth_client, description):
        assert (
            assert_saved_one(submit(auth_client, description=description))[
                "description"
            ]
            == description
        )

    @pytest.mark.parametrize("description", ["", "   "], ids=["empty", "spaces"])
    def test_empty_description_is_stored_as_null_and_shown_blank(
        self, auth_client, description
    ):
        assert (
            assert_saved_one(submit(auth_client, description=description))[
                "description"
            ]
            is None
        )

        assert texts_by_class(
            get_page(auth_client, "/profile"), "pf-td-description"
        ) == [""]

    def test_omitted_description_is_stored_as_null(self, auth_client):
        data = {name: VALID[name] for name in ("amount", "category", "date")}

        assert assert_saved_one(auth_client.post(URL, data=data))["description"] is None

    def test_spaces_around_values_are_trimmed(self, auth_client):
        padded = {name: f"  {value}\t " for name, value in VALID.items()}

        row = assert_saved_one(auth_client.post(URL, data=padded))

        assert (row["amount"], row["category"], row["date"], row["description"]) == (
            100.50,
            "Food",
            TODAY,
            "Test lunch",
        )

    def test_description_is_trimmed_before_its_length_is_checked(self, auth_client):
        row = assert_saved_one(submit(auth_client, description=f"   {'x' * 200}   "))

        assert row["description"] == "x" * 200


class TestRejectedValues:
    @pytest.mark.parametrize("name", ["amount", "category", "date"])
    @pytest.mark.parametrize("value", ["", "   "], ids=["empty", "spaces"])
    def test_blank_required_field_is_rejected(self, auth_client, name, value):
        assert_rejected(submit(auth_client, **{name: value}), REQUIRED)

    @pytest.mark.parametrize("name", ["amount", "category", "date"])
    def test_omitted_required_field_is_rejected(self, auth_client, name):
        data = {key: value for key, value in VALID.items() if key != name}

        assert_rejected(auth_client.post(URL, data=data), REQUIRED)

    @pytest.mark.parametrize(
        "amount",
        [
            "0",
            "0.00",
            "-5",
            "+5",
            "abc",
            "nan",
            "inf",
            "Infinity",
            "1e5",
            "1,000",
            "1 000",
            "1_000",
            "₹100",
            "1.2.3",
            "1.234",
            "10000000.01",
            "10000001",
            "١٢",  # Arabic-Indic digits
            "१२",  # Devanagari digits
        ],
    )
    def test_bad_amount_is_rejected_and_kept(self, auth_client, amount):
        page = assert_rejected(submit(auth_client, amount=amount), BAD_AMOUNT)

        assert field(page, "amount").get("value") == amount
        assert selected_categories(page) == ["Food"]
        assert field(page, "date").get("value") == TODAY
        assert field(page, "description").get("value") == "Test lunch"

    @pytest.mark.parametrize("category", ["food", "FOOD", "Groceries", "Food, Bills"])
    def test_unlisted_category_is_rejected_and_other_values_kept(
        self, auth_client, category
    ):
        page = assert_rejected(submit(auth_client, category=category), BAD_CATEGORY)

        assert field(page, "amount").get("value") == "100.50"
        assert field(page, "date").get("value") == TODAY
        assert field(page, "description").get("value") == "Test lunch"

    @pytest.mark.parametrize(
        "day, message",
        [
            ("2026-02-30", BAD_DATE),
            ("2025-02-29", BAD_DATE),
            ("2026-13-01", BAD_DATE),
            ("abc", BAD_DATE),
            (TOMORROW, FUTURE_DATE),
            ("2099-01-01", FUTURE_DATE),
        ],
    )
    def test_bad_date_is_rejected_and_kept(self, auth_client, day, message):
        page = assert_rejected(submit(auth_client, date=day), message)

        assert field(page, "date").get("value") == day
        assert field(page, "amount").get("value") == "100.50"
        assert selected_categories(page) == ["Food"]
        assert field(page, "description").get("value") == "Test lunch"

    @pytest.mark.parametrize("length", [201, 1000])
    def test_long_description_is_rejected_and_kept(self, auth_client, length):
        description = "x" * length

        page = assert_rejected(
            submit(auth_client, description=description), LONG_DESCRIPTION
        )

        assert field(page, "description").get("value") == description
        assert field(page, "amount").get("value") == "100.50"
        assert selected_categories(page) == ["Food"]
        assert field(page, "date").get("value") == TODAY

    @pytest.mark.parametrize(
        "changes, message",
        [
            ({"amount": "", "category": "food", "date": "abc"}, REQUIRED),
            ({"amount": "abc", "date": ""}, REQUIRED),
            ({"amount": "abc", "category": "food"}, BAD_AMOUNT),
            ({"category": "food", "date": "abc"}, BAD_CATEGORY),
            ({"date": "abc", "description": "x" * 201}, BAD_DATE),
            ({"date": TOMORROW, "description": "x" * 201}, FUTURE_DATE),
        ],
    )
    def test_only_the_first_failure_is_reported(self, auth_client, changes, message):
        assert_rejected(submit(auth_client, **changes), message)


class TestSafety:
    def test_user_id_in_the_form_is_ignored(self, auth_client, user, other_user):
        row = assert_saved_one(submit(auth_client, user_id=str(other_user)))

        assert row["user_id"] == user["id"]

    def test_another_users_profile_does_not_show_the_expense(
        self, app, auth_client, other_user
    ):
        assert_saved_one(submit(auth_client))
        other_client = app.test_client()
        other_client.post(
            "/login", data={"email": "other@example.com", "password": "password123"}
        )

        page = get_page(other_client, "/profile")

        assert "Test lunch" not in text_of(page)
        assert texts_by_class(page, "pf-td-description") == []

    @pytest.mark.parametrize("typed", ["<b>hi</b>", '"><script>alert(1)</script>'])
    def test_html_in_description_is_escaped_on_the_form(self, auth_client, typed):
        response = submit(auth_client, amount="abc", description=typed)

        assert typed not in response.get_data(as_text=True)
        page = assert_rejected(response, BAD_AMOUNT)
        assert field(page, "description").get("value") == typed

    @pytest.mark.parametrize("typed", ["<b>hi</b>", '"><script>alert(1)</script>'])
    def test_html_in_description_is_escaped_on_the_profile(self, auth_client, typed):
        assert (
            assert_saved_one(submit(auth_client, description=typed))["description"]
            == typed
        )

        response = auth_client.get("/profile")

        assert typed not in response.get_data(as_text=True)
        assert texts_by_class(parse(response), "pf-td-description") == [typed]

    def test_sql_in_description_is_saved_as_plain_text(self, auth_client):
        typed = "x'); DROP TABLE expenses; --"

        assert (
            assert_saved_one(submit(auth_client, description=typed))["description"]
            == typed
        )


class TestProfile:
    def test_header_link_goes_to_add_expense(self, auth_client):
        page = get_page(auth_client, "/profile")
        elements = list(page.iter())
        links = [a for a in links_to(page, URL) if text_of(a) == "Add expense"]

        assert len(links) == 1, "Expected one 'Add expense' link on the profile"
        assert any(name.startswith("pf-") for name in links[0].get("class", "").split())
        # In the account header, so it comes before the figures.
        assert elements.index(links[0]) < elements.index(
            by_class(page, "pf-stat-value")[0]
        )

    def test_navbar_does_not_link_to_add_expense(self, auth_client):
        navs = list(get_page(auth_client, "/profile").iter("nav"))

        assert navs, "Expected a navbar"
        assert [link for nav in navs for link in links_to(nav, URL)] == []

    @pytest.mark.parametrize("url", ["/profile", "/profile?added=", "/profile?added=0"])
    def test_success_message_is_hidden_without_added_1(self, auth_client, url):
        page = get_page(auth_client, url)

        assert "Expense added." not in text_of(page)

    def test_success_message_is_at_the_top_of_the_page(self, auth_client, user):
        insert_expense(user["id"], TODAY, 10, "Food", "Snack")
        page = get_page(auth_client, ADDED_URL)
        elements = list(page.iter())
        messages = by_class(page, "auth-success")

        assert [text_of(m) for m in messages] == ["Expense added."]
        assert elements.index(messages[0]) < elements.index(
            by_class(page, "pf-stat-value")[0]
        )

    def test_no_links_to_edit_or_delete(self, auth_client):
        assert_saved_one(submit(auth_client))
        page = get_page(auth_client, "/profile")

        hrefs = [a.get("href", "") for a in page.iter("a")]
        assert [h for h in hrefs if re.search(r"/expenses/\d+/(edit|delete)", h)] == []

    def test_profile_css_has_no_hex_colours(self):
        css = re.sub(
            r"/\*.*?\*/", "", PROFILE_CSS.read_text(encoding="utf-8"), flags=re.DOTALL
        )

        assert re.findall(r":[^;{}]*#[0-9a-fA-F]{3,8}\b[^;{}]*;", css) == []


class TestCreateExpense:
    def test_inserts_the_expense_and_returns_its_id(self, user):
        first = db.create_expense(user["id"], 12.5, "Food", YESTERDAY, "First")
        second = db.create_expense(user["id"], 20, "Bills", TODAY, None)

        rows = saved_expenses()

        assert [row["id"] for row in rows] == [first, second]
        assert [
            (
                row["user_id"],
                row["amount"],
                row["category"],
                row["date"],
                row["description"],
            )
            for row in rows
        ] == [
            (user["id"], 12.5, "Food", YESTERDAY, "First"),
            (user["id"], 20, "Bills", TODAY, None),
        ]

    def test_unknown_user_raises_and_saves_nothing(self):
        with pytest.raises(sqlite3.IntegrityError):
            db.create_expense(9999, 10, "Food", TODAY, None)

        assert saved_expenses() == []
