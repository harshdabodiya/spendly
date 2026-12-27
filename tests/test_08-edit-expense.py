"""Tests for .claude/specs/08-edit-expense.md.

The validation rules, their order and the messages come from
.claude/specs/07-add-expense.md.
"""

import re
from contextlib import closing
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from flask import url_for

import app as app_module
from database import db, queries
from htmltree import by_class, field, parse, text_of, texts_by_class

UPDATED_URL = "/profile?updated=1"

TODAY = "2026-03-15"
YESTERDAY = "2026-03-14"
TOMORROW = "2026-03-16"
SAVED_DATE = "2026-03-10"
CREATED_AT = "2020-01-02 08:30:00"

MISSING_ID = 999_999
LARGEST_SQLITE_ID = 9223372036854775807
TOO_LARGE_ID = 9223372036854775808

REQUIRED = "Amount, category and date are required."
BAD_AMOUNT = "Enter an amount from ₹0.01 to ₹10,000,000, with up to two decimals."
BAD_CATEGORY = "Please choose a category from the list."
BAD_DATE = "Please enter a valid date."
FUTURE_DATE = "The date can't be in the future."
LONG_DESCRIPTION = "Description must be 200 characters or fewer."

# Every value differs from the saved expense, so each change can be seen.
CHANGES = {
    "amount": "300",
    "category": "Transport",
    "date": YESTERDAY,
    "description": "Taxi home",
}
HTML_PAYLOADS = ["<b>hi</b>", '"><script>alert(1)</script>']

PROFILE_CSS = Path(__file__).resolve().parent.parent / "static" / "css" / "profile.css"


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    """Fix the app's idea of today, so nothing here can fail around midnight."""

    class FixedDate(date):
        @classmethod
        def today(cls):
            return cls.fromisoformat(TODAY)

    monkeypatch.setattr(app_module, "date", FixedDate)


def insert_expense(
    user_id, amount=250.0, category="Food", day=SAVED_DATE, description="Lunch"
):
    """Set up existing data without going through the code under test."""
    with closing(db.get_db()) as conn, conn:
        return conn.execute(
            "INSERT INTO expenses "
            "(user_id, amount, category, date, description, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, amount, category, day, description, CREATED_AT),
        ).lastrowid


def saved_expenses():
    """Return every expense in the database, oldest first."""
    with closing(db.get_db()) as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM expenses ORDER BY id")]


def saved_expense(expense_id):
    return next(row for row in saved_expenses() if row["id"] == expense_id)


def delete_row(expense_id):
    with closing(db.get_db()) as conn, conn:
        conn.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))


@pytest.fixture
def expense(user):
    """The signed-in user's saved expense, as a dict."""
    return saved_expense(insert_expense(user["id"]))


@pytest.fixture
def other_expense(temp_db):
    """An expense that belongs to a second user."""
    other_id = db.create_user("Other User", "other@example.com", "password123")
    return saved_expense(insert_expense(other_id, description="Private dinner"))


def edit_url(expense_id):
    return f"/expenses/{expense_id}/edit"


def submit(client, expense_id, **changes):
    """Post a valid edit with some fields replaced or added."""
    return client.post(edit_url(expense_id), data={**CHANGES, **changes})


def get_page(client, url):
    response = client.get(url)
    assert (
        response.status_code == 200
    ), f"Expected 200 from {url}, got {response.status_code}"
    return parse(response)


def assert_redirects_to(response, expected):
    assert (
        response.status_code == 302
    ), f"Expected a 302 redirect, got {response.status_code}"
    target = urlsplit(response.location)
    actual = target.path + (f"?{target.query}" if target.query else "")
    assert actual == expected, f"Expected a redirect to {expected}, got {actual}"


def selected_categories(page):
    """Return the values of the category options marked as selected."""
    select = page.find(".//select[@name='category']")
    assert select is not None, "Expected a <select name='category'>"
    return [
        option.get("value", text_of(option))
        for option in select.iter("option")
        if option.get("selected") is not None
    ]


def form_values(page):
    """Return what the four form fields hold."""
    amount, day, description = (
        field(page, name) for name in ("amount", "date", "description")
    )
    assert None not in (amount, day, description), "A form field is missing"
    selected = selected_categories(page)
    return {
        "amount": amount.get("value", ""),
        "category": selected[0] if selected else "",
        "date": day.get("value", ""),
        "description": description.get("value", ""),
    }


def edit_form(page, expense_id):
    forms = [f for f in page.iter("form") if f.get("action") == edit_url(expense_id)]
    assert len(forms) == 1, f"Expected one form posting to {edit_url(expense_id)}"
    return forms[0]


def expense_rows(page):
    """Return the rows of the recent expenses table, without the header."""
    return [row for row in page.iter("tr") if by_class(row, "pf-td-description")]


def edit_link(row):
    links = [a for a in row.iter("a") if text_of(a) == "Edit"]
    assert len(links) == 1, "Expected one 'Edit' link in the row"
    return links[0]


def row_description(row):
    return text_of(by_class(row, "pf-td-description")[0])


def links_by_description(page):
    """Map each row's description to its Edit link."""
    return {row_description(row): edit_link(row) for row in expense_rows(page)}


class TestRouteAndAccess:
    def test_endpoint_keeps_its_name_and_id_argument(self, app):
        with app.test_request_context():
            assert url_for("edit_expense", id=5) == edit_url(5)

    def test_signed_out_get_redirects_to_login(self, client, expense):
        assert_redirects_to(client.get(edit_url(expense["id"])), "/login")

    @pytest.mark.parametrize(
        "data", [CHANGES, {**CHANGES, "amount": "abc"}], ids=["valid", "invalid"]
    )
    def test_signed_out_post_redirects_to_login_and_changes_nothing(
        self, client, expense, data
    ):
        response = client.post(
            edit_url(expense["id"]), data={**data, "user_id": expense["user_id"]}
        )

        assert_redirects_to(response, "/login")
        assert saved_expenses() == [expense]

    def test_signed_out_request_for_a_missing_id_redirects_to_login(self, client):
        assert_redirects_to(client.get(edit_url(MISSING_ID)), "/login")
        assert_redirects_to(submit(client, MISSING_ID), "/login")


class TestOwnership:
    @pytest.mark.parametrize(
        "expense_id",
        [0, MISSING_ID, LARGEST_SQLITE_ID, TOO_LARGE_ID],
        ids=["zero", "missing", "largest-sqlite-id", "too-large-for-sqlite"],
    )
    def test_id_without_an_expense_returns_404(self, auth_client, expense, expense_id):
        get_response = auth_client.get(edit_url(expense_id))
        post_response = submit(auth_client, expense_id)

        assert get_response.status_code == 404
        assert post_response.status_code == 404
        assert saved_expenses() == [expense]

    def test_get_of_another_users_expense_looks_like_a_missing_one(
        self, auth_client, other_expense
    ):
        theirs = auth_client.get(edit_url(other_expense["id"]))
        missing = auth_client.get(edit_url(MISSING_ID))

        assert theirs.status_code == 404, "Must be 404, not 403 or 200"
        assert missing.status_code == 404
        assert theirs.data == missing.data, "The two 404 pages must be the same"
        assert "Private dinner" not in theirs.get_data(as_text=True)

    @pytest.mark.parametrize(
        "changes",
        [{}, {"amount": "abc"}, {"amount": "", "category": "", "date": ""}],
        ids=["valid", "bad-amount", "blank"],
    )
    def test_post_to_another_users_expense_returns_404_and_changes_nothing(
        self, auth_client, other_expense, changes
    ):
        response = submit(
            auth_client,
            other_expense["id"],
            user_id=str(other_expense["user_id"]),
            **changes,
        )

        assert response.status_code == 404, "Ownership is checked before validation"
        assert saved_expenses() == [other_expense]


class TestForm:
    def test_get_shows_the_saved_values(self, auth_client, user):
        expense_id = insert_expense(
            user["id"], 250.0, "Health", SAVED_DATE, "Pharmacy run"
        )

        page = get_page(auth_client, edit_url(expense_id))

        assert form_values(page) == {
            "amount": "250.00",
            "category": "Health",
            "date": SAVED_DATE,
            "description": "Pharmacy run",
        }
        assert selected_categories(page) == ["Health"]
        assert by_class(page, "auth-error") == []

    def test_amount_has_two_decimals_and_no_thousands_separator(
        self, auth_client, user
    ):
        cases = {
            99.5: "99.50",
            0.01: "0.01",
            1450.0: "1450.00",
            10_000_000: "10000000.00",
        }
        for stored, shown in cases.items():
            expense_id = insert_expense(user["id"], amount=stored)

            page = get_page(auth_client, edit_url(expense_id))

            assert field(page, "amount").get("value") == shown, f"Saved {stored}"

    def test_null_description_is_an_empty_box(self, auth_client, user):
        expense_id = insert_expense(user["id"], description=None)

        page = get_page(auth_client, edit_url(expense_id))

        assert field(page, "description").get("value", "") == ""

    def test_title_heading_button_and_action_are_the_edit_versions(
        self, auth_client, expense
    ):
        page = get_page(auth_client, edit_url(expense["id"]))
        form = edit_form(page, expense["id"])
        headings = [text_of(e) for e in page.iter() if re.fullmatch(r"h[1-6]", e.tag)]

        assert text_of(page.find(".//title")) == "Edit expense — Spendly"
        assert "Edit expense" in headings
        assert "Add an expense" not in headings
        assert "Change the details and save" in text_of(page)
        assert form.get("method", "").upper() == "POST"
        assert [text_of(b) for b in form.iter("button")] == ["Save changes"]

    def test_fields_are_the_same_as_on_the_add_form(self, auth_client, expense):
        page = get_page(auth_client, edit_url(expense["id"]))
        labels = [text_of(label) for label in page.iter("label")]
        amount = field(page, "amount")

        assert labels == [
            "Amount (₹)",
            "Category",
            "Date",
            "Description (optional)",
        ]
        assert amount.get("type") == "number"
        assert amount.get("required") is not None
        assert field(page, "date").get("max") == TODAY
        assert field(page, "description").get("maxlength") == "200"

    def test_form_has_no_inline_javascript_or_styles(self, auth_client, expense):
        page = get_page(auth_client, edit_url(expense["id"]))

        assert [e.tag for e in page.iter() if e.get("style") is not None] == []
        assert [
            e.tag
            for e in page.iter()
            if any(name.startswith("on") for name in e.keys())
        ] == []
        assert [s for s in page.iter("script") if text_of(s)] == []

    def test_add_form_keeps_its_own_heading_button_and_action(
        self, auth_client, expense
    ):
        page = get_page(auth_client, "/expenses/add")
        forms = [f for f in page.iter("form") if f.get("action") == "/expenses/add"]
        headings = [text_of(e) for e in page.iter() if re.fullmatch(r"h[1-6]", e.tag)]

        assert text_of(page.find(".//title")) == "Add expense — Spendly"
        assert "Add an expense" in headings
        assert "Record what you spent and when" in text_of(page)
        assert len(forms) == 1
        assert [text_of(b) for b in forms[0].iter("button")] == ["Add expense"]
        assert form_values(page) == {
            "amount": "",
            "category": "",
            "date": TODAY,
            "description": "",
        }


class TestSuccess:
    def test_all_four_values_change_and_redirect_to_profile(self, auth_client, expense):
        response = submit(auth_client, expense["id"])

        assert_redirects_to(response, UPDATED_URL)
        assert saved_expenses() == [
            {
                **expense,
                "amount": 300.0,
                "category": "Transport",
                "date": YESTERDAY,
                "description": "Taxi home",
            }
        ]

    def test_profile_shows_message_new_values_and_new_total(
        self, auth_client, user, expense
    ):
        insert_expense(user["id"], 50, "Bills", "2026-03-01", "Water")

        response = submit(auth_client, expense["id"])
        assert_redirects_to(response, UPDATED_URL)
        page = get_page(auth_client, response.location)

        assert texts_by_class(page, "auth-success") == ["Expense updated."]
        assert texts_by_class(page, "pf-stat-value") == ["₹350.00", "2", "Transport"]
        rows = {row_description(row): text_of(row) for row in expense_rows(page)}
        assert sorted(rows) == ["Taxi home", "Water"]
        for value in ("₹300.00", "Transport", "14 Mar 2026"):
            assert value in rows["Taxi home"], f"Expected {value} in the edited row"

    def test_other_expenses_and_fixed_columns_stay_the_same(
        self, auth_client, user, expense
    ):
        untouched_id = insert_expense(user["id"], 75, "Bills", "2026-03-01", "Water")
        untouched = saved_expense(untouched_id)

        assert_redirects_to(submit(auth_client, expense["id"]), UPDATED_URL)

        updated = saved_expense(expense["id"])
        assert len(saved_expenses()) == 2, "Editing must not add or remove expenses"
        assert saved_expense(untouched_id) == untouched
        assert (updated["id"], updated["user_id"], updated["created_at"]) == (
            expense["id"],
            user["id"],
            CREATED_AT,
        )

    def test_saving_the_form_unchanged_counts_as_success(self, auth_client, expense):
        shown = form_values(get_page(auth_client, edit_url(expense["id"])))

        response = auth_client.post(edit_url(expense["id"]), data=shown)

        assert_redirects_to(response, UPDATED_URL)
        assert saved_expenses() == [expense]

    @pytest.mark.parametrize("description", ["", "   "], ids=["empty", "spaces"])
    def test_clearing_the_description_stores_null(
        self, auth_client, expense, description
    ):
        response = submit(auth_client, expense["id"], description=description)

        assert_redirects_to(response, UPDATED_URL)
        assert saved_expense(expense["id"])["description"] is None
        page = get_page(auth_client, "/profile")
        assert [row_description(row) for row in expense_rows(page)] == [""]
        form = get_page(auth_client, edit_url(expense["id"]))
        assert field(form, "description").get("value", "") == ""

    def test_values_are_trimmed_and_the_date_is_normalised(self, auth_client, expense):
        response = submit(
            auth_client,
            expense["id"],
            amount="  99.5 ",
            category=" Bills\t",
            date=" 20260315 ",
            description=f"   {'x' * 200}   ",
        )

        assert_redirects_to(response, UPDATED_URL)
        row = saved_expense(expense["id"])
        assert (row["amount"], row["category"], row["date"], row["description"]) == (
            99.5,
            "Bills",
            TODAY,
            "x" * 200,
        )


class TestRejectedValues:
    @pytest.mark.parametrize(
        "changes, message",
        [
            ({"amount": ""}, REQUIRED),
            ({"amount": "1e5"}, BAD_AMOUNT),
            ({"category": "food"}, BAD_CATEGORY),
            ({"date": "2026-02-30"}, BAD_DATE),
            ({"date": TOMORROW}, FUTURE_DATE),
            ({"description": "x" * 201}, LONG_DESCRIPTION),
        ],
        ids=["required", "amount", "category", "date", "future", "description"],
    )
    def test_bad_value_returns_400_keeps_typed_values_and_changes_nothing(
        self, auth_client, expense, changes, message
    ):
        typed = {**CHANGES, **changes}

        response = auth_client.post(edit_url(expense["id"]), data=typed)

        assert response.status_code == 400
        page = parse(response)
        assert texts_by_class(page, "auth-error") == [message]
        shown = form_values(page)
        # A dropdown can't show a category it doesn't list.
        if message == BAD_CATEGORY:
            del shown["category"], typed["category"]
        assert shown == typed
        assert saved_expenses() == [expense]

    def test_failed_form_is_still_the_edit_form(self, auth_client, expense):
        response = submit(auth_client, expense["id"], amount="abc")

        assert response.status_code == 400
        page = parse(response)
        form = edit_form(page, expense["id"])
        assert text_of(page.find(".//title")) == "Edit expense — Spendly"
        assert [text_of(b) for b in form.iter("button")] == ["Save changes"]

    def test_only_the_first_failure_is_reported(self, auth_client, expense):
        response = submit(
            auth_client, expense["id"], amount="abc", category="food", date="abc"
        )

        assert response.status_code == 400
        assert texts_by_class(parse(response), "auth-error") == [BAD_AMOUNT]
        assert saved_expenses() == [expense]

    def test_expense_deleted_before_the_update_returns_404(
        self, auth_client, expense, monkeypatch
    ):
        real_expense_error = app_module.expense_error

        def delete_then_validate(*args, **kwargs):
            # Validation runs after the ownership check and before the update.
            delete_row(expense["id"])
            return real_expense_error(*args, **kwargs)

        monkeypatch.setattr(app_module, "expense_error", delete_then_validate)

        response = submit(auth_client, expense["id"])

        assert response.status_code == 404
        assert saved_expenses() == []


class TestSafety:
    def test_id_and_user_id_in_the_form_are_ignored(
        self, auth_client, expense, other_expense
    ):
        response = submit(
            auth_client,
            expense["id"],
            id=str(other_expense["id"]),
            user_id=str(other_expense["user_id"]),
        )

        assert_redirects_to(response, UPDATED_URL)
        updated = saved_expense(expense["id"])
        assert updated["user_id"] == expense["user_id"]
        assert updated["description"] == "Taxi home"
        assert saved_expense(other_expense["id"]) == other_expense

    def test_get_with_values_in_the_query_string_changes_nothing(
        self, auth_client, expense
    ):
        response = auth_client.get(edit_url(expense["id"]), query_string=CHANGES)

        assert response.status_code == 200
        assert saved_expenses() == [expense]

    @pytest.mark.parametrize("typed", HTML_PAYLOADS)
    def test_html_in_description_is_escaped_on_the_form_and_in_the_label(
        self, auth_client, expense, typed
    ):
        response = submit(auth_client, expense["id"], description=typed)
        assert_redirects_to(response, UPDATED_URL)
        assert saved_expense(expense["id"])["description"] == typed

        form = auth_client.get(edit_url(expense["id"]))
        profile = auth_client.get("/profile")

        assert typed not in form.get_data(as_text=True)
        assert field(parse(form), "description").get("value") == typed
        assert typed not in profile.get_data(as_text=True)
        label = links_by_description(parse(profile))[typed].get("aria-label", "")
        assert label.startswith("Edit")
        assert typed in label

    def test_sql_in_description_is_saved_as_plain_text(self, auth_client, expense):
        typed = "x'); DROP TABLE expenses; --"

        response = submit(auth_client, expense["id"], description=typed)

        assert_redirects_to(response, UPDATED_URL)
        assert saved_expense(expense["id"])["description"] == typed
        assert len(saved_expenses()) == 1


class TestProfile:
    def test_every_row_links_to_its_own_expense(self, auth_client, user, other_expense):
        ids = {
            name: insert_expense(user["id"], day=day, description=name)
            for name, day in [
                ("Oldest", "2026-03-01"),
                ("Newest", "2026-03-12"),
                ("Middle", "2026-03-05"),
            ]
        }

        links = links_by_description(get_page(auth_client, "/profile"))

        assert {name: link.get("href") for name, link in links.items()} == {
            name: edit_url(expense_id) for name, expense_id in ids.items()
        }

    def test_link_labels_identify_each_expense(self, auth_client, user):
        insert_expense(user["id"], description="Breakfast")
        insert_expense(user["id"], description="Dinner")
        insert_expense(user["id"], category="Shopping", description=None)

        links = links_by_description(get_page(auth_client, "/profile"))
        labels = {name: link.get("aria-label", "") for name, link in links.items()}

        assert all(label.startswith("Edit") for label in labels.values()), labels
        assert "Breakfast" in labels["Breakfast"]
        assert "Dinner" in labels["Dinner"]
        assert "Shopping" in labels[""], "Label it by category without a description"
        assert "None" not in labels[""]
        assert len(set(labels.values())) == 3, "Each link needs its own label"

    def test_actions_is_the_last_column_with_matching_roles(self, auth_client, expense):
        page = get_page(auth_client, "/profile")
        table = next(t for t in page.iter("table") if expense_rows(t))
        headers = list(table.iter("th"))
        (row,) = expense_rows(table)
        cells = list(row.iter("td"))

        assert text_of(headers[-1]) == "Actions"
        assert edit_link(row) in list(cells[-1].iter("a"))
        assert len(cells) == len(headers)
        assert headers[0].get("role") and cells[0].get("role")
        assert headers[-1].get("role") == headers[0].get("role")
        assert cells[-1].get("role") == cells[0].get("role")

    def test_older_expense_can_be_reached_through_the_date_filter(
        self, auth_client, user
    ):
        old_id = insert_expense(user["id"], day="2026-01-05", description="Old one")
        for number in range(10):
            insert_expense(user["id"], description=f"Recent {number}")

        unfiltered = links_by_description(get_page(auth_client, "/profile"))
        filtered = links_by_description(
            get_page(auth_client, "/profile?start_date=2026-01-05&end_date=2026-01-05")
        )

        assert "Old one" not in unfiltered
        assert filtered["Old one"].get("href") == edit_url(old_id)
        assert get_page(auth_client, filtered["Old one"].get("href")) is not None

    def test_updated_message_needs_updated_1(self, auth_client, expense):
        for url in (
            "/profile",
            "/profile?updated=",
            "/profile?updated=0",
            "/profile?added=1",
        ):
            assert "Expense updated." not in text_of(get_page(auth_client, url)), url

    def test_updated_message_is_at_the_top_of_the_page(self, auth_client, expense):
        page = get_page(auth_client, UPDATED_URL)
        elements = list(page.iter())
        messages = by_class(page, "auth-success")

        assert [text_of(m) for m in messages] == ["Expense updated."]
        assert elements.index(messages[0]) < elements.index(
            by_class(page, "pf-stat-value")[0]
        )

    def test_profile_does_not_link_to_delete(self, auth_client, expense):
        page = get_page(auth_client, "/profile")
        hrefs = [a.get("href", "") for a in page.iter("a")]

        assert [h for h in hrefs if re.search(r"/expenses/\d+/delete", h)] == []

    def test_profile_css_has_no_hex_colours(self):
        css = re.sub(
            r"/\*.*?\*/", "", PROFILE_CSS.read_text(encoding="utf-8"), flags=re.DOTALL
        )

        assert re.findall(r":[^;{}]*#[0-9a-fA-F]{3,8}\b[^;{}]*;", css) == []


class TestHelpers:
    def test_get_expense_returns_the_owners_row(self, expense):
        row = db.get_expense(expense["id"], expense["user_id"])

        assert dict(row) == expense

    def test_get_expense_returns_none_for_missing_id_or_wrong_user(
        self, expense, other_expense
    ):
        assert db.get_expense(MISSING_ID, expense["user_id"]) is None
        assert db.get_expense(other_expense["id"], expense["user_id"]) is None
        assert db.get_expense(expense["id"], other_expense["user_id"]) is None

    def test_update_expense_updates_the_row_and_returns_true(self, expense):
        args = (expense["id"], expense["user_id"], 12.5, "Bills", TODAY, None)

        assert db.update_expense(*args) is True
        assert db.update_expense(*args) is True, "Unchanged values still succeed"
        assert saved_expenses() == [
            {
                **expense,
                "amount": 12.5,
                "category": "Bills",
                "date": TODAY,
                "description": None,
            }
        ]

    def test_update_expense_returns_false_for_missing_id_or_wrong_user(
        self, expense, other_expense
    ):
        values = (12.5, "Bills", TODAY, "Changed")

        assert db.update_expense(MISSING_ID, expense["user_id"], *values) is False
        assert (
            db.update_expense(other_expense["id"], expense["user_id"], *values) is False
        )
        assert saved_expenses() == [expense, other_expense]

    def test_recent_transactions_include_each_expense_id(self, expense):
        rows = queries.get_recent_transactions(expense["user_id"])

        assert [row["id"] for row in rows] == [expense["id"]]
