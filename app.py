import os
import re
import sqlite3
from datetime import date, timedelta

from flask import Flask, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from database import queries
from database.db import (
    create_expense,
    create_user,
    get_user_by_email,
    get_user_by_id,
    init_db,
    seed_db,
)

EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
MIN_PASSWORD_LENGTH = 8

CATEGORIES = (
    "Food",
    "Transport",
    "Bills",
    "Health",
    "Entertainment",
    "Shopping",
    "Other",
)
# [0-9] rather than \d, which also matches digits from other scripts.
AMOUNT_PATTERN = re.compile(r"[0-9]+(\.[0-9]{1,2})?")
MIN_AMOUNT = 0.01
MAX_AMOUNT = 10_000_000
MAX_DESCRIPTION_LENGTH = 200

app = Flask(__name__)
# The fallback is public, so set a real SECRET_KEY anywhere but local development.
app.secret_key = os.environ.get("SECRET_KEY") or "dev-only-insecure-key"
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

init_db()
seed_db()


@app.before_request
def load_user():
    """Set g.user to the signed-in user's row, or None when signed out."""
    g.user = None
    if request.endpoint == "static" or "user_id" not in session:
        return

    g.user = get_user_by_id(session["user_id"])
    if g.user is None:
        # The account no longer exists, so the session is useless.
        session.clear()


@app.after_request
def prevent_page_caching(response):
    """Stop the Back button showing pages from before a sign-in or sign-out."""
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store"
    return response


@app.template_filter("display_date")
def display_date(value):
    """Format '2026-12-24' or '2026-12-24 10:23:00' as '24 Dec 2026'."""
    day = date.fromisoformat(value[:10])
    # %d would pad single-digit days with a zero, and %-d fails on Windows.
    return f"{day.day} {day:%b %Y}"


def parse_date(value):
    """Return the date as 'YYYY-MM-DD', or None if value is empty.

    Raises ValueError if value isn't a real date.
    """
    # fromisoformat also accepts forms like '20261210', which wouldn't compare correctly in SQL.
    return date.fromisoformat(value).isoformat() if value else None


def date_presets(today):
    """Return the profile page's ready-made periods."""
    return [
        {
            "label": label,
            "dates": {
                "start_date": start and start.isoformat(),
                "end_date": end and end.isoformat(),
            },
        }
        for label, start, end in [
            ("All time", None, None),
            ("This month", today.replace(day=1), today),
            ("Last 30 days", today - timedelta(days=29), today),
        ]
    ]


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #


@app.route("/")
def landing():
    if g.user:
        return redirect(url_for("profile"))

    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("profile"))

    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    # SQLite's UNIQUE is case-sensitive, so store every email in lowercase.
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    error = None
    if not name or not email or not password:
        error = "All fields are required."
    elif not EMAIL_PATTERN.fullmatch(email):
        error = "Please enter a valid email address."
    elif len(password) < MIN_PASSWORD_LENGTH:
        error = f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
    else:
        try:
            create_user(name, email, password)
        except sqlite3.IntegrityError:
            error = "An account with this email already exists."

    if error:
        return (
            render_template("register.html", error=error, name=name, email=email),
            400,
        )

    return redirect(url_for("login", registered=1))


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("profile"))

    if request.method == "GET":
        return render_template(
            "login.html", registered=request.args.get("registered") == "1"
        )

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    if not email or not password:
        return (
            render_template(
                "login.html", error="All fields are required.", email=email
            ),
            400,
        )

    user = get_user_by_email(email)
    if user is None or not check_password_hash(user["password_hash"], password):
        return (
            render_template(
                "login.html", error="Invalid email or password.", email=email
            ),
            401,
        )

    session.clear()
    session["user_id"] = user["id"]
    return redirect(url_for("profile"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("landing"))


@app.route("/profile")
def profile():
    if g.user is None:
        return redirect(url_for("login"))

    error = None
    dates = {}
    for name in ("start_date", "end_date"):
        typed = request.args.get(name, "").strip()
        try:
            dates[name] = parse_date(typed)
        except ValueError:
            dates[name] = typed
            error = "Please enter valid dates."

    if (
        not error
        and dates["start_date"]
        and dates["end_date"]
        and dates["start_date"] > dates["end_date"]
    ):
        error = "The start date must be on or before the end date."

    # After an error, the form keeps the dates but the figures cover all time.
    period = {"start_date": None, "end_date": None} if error else dates
    presets = date_presets(date.today())
    # Two presets can cover the same period, so highlight only the first match.
    active_preset = (
        None
        if error
        else next((p["label"] for p in presets if p["dates"] == period), None)
    )

    user_id = g.user["id"]
    page = render_template(
        "profile.html",
        user=queries.get_user_by_id(user_id),
        stats=queries.get_summary_stats(user_id, **period),
        transactions=queries.get_recent_transactions(user_id, **period),
        categories=queries.get_category_breakdown(user_id, **period),
        error=error,
        dates=dates,
        period=period,
        presets=presets,
        active_preset=active_preset,
        added=request.args.get("added") == "1",
    )
    return page, 400 if error else 200


def expense_error(expense, today):
    """Return what is wrong with a submitted expense, or None if it can be saved."""
    if not expense["amount"] or not expense["category"] or not expense["date"]:
        return "Amount, category and date are required."

    # Check the format first, because float() also accepts "nan", "inf" and "1e5".
    if (
        not AMOUNT_PATTERN.fullmatch(expense["amount"])
        or not MIN_AMOUNT <= float(expense["amount"]) <= MAX_AMOUNT
    ):
        return f"Enter an amount from ₹{MIN_AMOUNT} to ₹{MAX_AMOUNT:,}, with up to two decimals."

    if expense["category"] not in CATEGORIES:
        return "Please choose a category from the list."

    try:
        day = parse_date(expense["date"])
    except ValueError:
        return "Please enter a valid date."
    if day > today:
        return "The date can't be in the future."

    if len(expense["description"]) > MAX_DESCRIPTION_LENGTH:
        return f"Description must be {MAX_DESCRIPTION_LENGTH} characters or fewer."

    return None


@app.route("/expenses/add", methods=["GET", "POST"])
def add_expense():
    if g.user is None:
        return redirect(url_for("login"))

    today = date.today().isoformat()
    error = None
    if request.method == "GET":
        expense = {"amount": "", "category": "", "date": today, "description": ""}
    else:
        expense = {
            name: request.form.get(name, "").strip()
            for name in ("amount", "category", "date", "description")
        }
        error = expense_error(expense, today)
        if error is None:
            create_expense(
                g.user["id"],
                float(expense["amount"]),
                expense["category"],
                parse_date(expense["date"]),
                expense["description"] or None,
            )
            return redirect(url_for("profile", added=1))

    page = render_template(
        "add_expense.html",
        error=error,
        expense=expense,
        today=today,
        categories=CATEGORIES,
        max_amount=MAX_AMOUNT,
        max_description_length=MAX_DESCRIPTION_LENGTH,
    )
    return page, 400 if error else 200


@app.route("/analytics")
def analytics():
    if g.user is None:
        return redirect(url_for("login"))

    return render_template("analytics.html")


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #


@app.route("/expenses/<int:id>/edit")
def edit_expense(id):
    return "Edit expense — coming in Step 8"


@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


if __name__ == "__main__":
    app.run(debug=True, port=5001)
