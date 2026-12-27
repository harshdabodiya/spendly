import os
import re
import sqlite3
from datetime import date, timedelta

from flask import (
    Flask,
    abort,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash

from database import queries
from database.db import (
    create_expense,
    create_user,
    get_expense,
    get_user_by_email,
    get_user_by_id,
    init_db,
    seed_db,
    update_expense,
)

# Renamed because the delete_expense() route below would replace it.
from database.db import delete_expense as delete_saved_expense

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
# Larger ids make sqlite3 raise OverflowError.
MAX_SQLITE_INTEGER = 2**63 - 1

# Railway sets this variable on every deployment.
IN_PRODUCTION = "RAILWAY_ENVIRONMENT_NAME" in os.environ

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY")
if not app.secret_key:
    # The fallback is public, so anyone could forge a sign-in with it.
    if IN_PRODUCTION:
        raise RuntimeError("Set SECRET_KEY to a long random value.")
    app.secret_key = "dev-only-insecure-key"
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
# Browsers may not send Secure cookies over http, which local development uses.
app.config["SESSION_COOKIE_SECURE"] = IN_PRODUCTION

init_db()
if not IN_PRODUCTION:
    # The demo user's password is public.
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
        updated=request.args.get("updated") == "1",
        deleted=request.args.get("deleted") == "1",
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


def submitted_expense():
    """Return the expense form's fields as typed, without surrounding spaces."""
    return {
        name: request.form.get(name, "").strip()
        for name in ("amount", "category", "date", "description")
    }


def expense_values(expense):
    """Convert an expense that passed expense_error() to the values to save."""
    return {
        "amount": float(expense["amount"]),
        "category": expense["category"],
        "date": parse_date(expense["date"]),
        "description": expense["description"] or None,
    }


def expense_form(expense, today, error=None, expense_id=None):
    """Return the add form, or the edit form if expense_id is given, and its status."""
    page = render_template(
        "expense_form.html",
        error=error,
        expense=expense,
        expense_id=expense_id,
        today=today,
        categories=CATEGORIES,
        max_amount=MAX_AMOUNT,
        max_description_length=MAX_DESCRIPTION_LENGTH,
    )
    return page, 400 if error else 200


@app.route("/expenses/add", methods=["GET", "POST"])
def add_expense():
    if g.user is None:
        return redirect(url_for("login"))

    today = date.today().isoformat()
    if request.method != "POST":  # HEAD must only read, like GET
        blank = {"amount": "", "category": "", "date": today, "description": ""}
        return expense_form(blank, today)

    expense = submitted_expense()
    error = expense_error(expense, today)
    if error:
        return expense_form(expense, today, error)

    create_expense(g.user["id"], **expense_values(expense))
    return redirect(url_for("profile", added=1))


@app.route(
    f"/expenses/<int(max={MAX_SQLITE_INTEGER}):id>/edit", methods=["GET", "POST"]
)
def edit_expense(id):
    if g.user is None:
        return redirect(url_for("login"))

    # Another user's expense looks the same as a missing one, so ids can't be probed.
    saved = get_expense(id, g.user["id"])
    if saved is None:
        abort(404)

    today = date.today().isoformat()
    if request.method != "POST":  # HEAD must only read, like GET
        expense = {
            "amount": f"{saved['amount']:.2f}",
            "category": saved["category"],
            "date": saved["date"],
            "description": saved["description"] or "",
        }
        return expense_form(expense, today, expense_id=id)

    expense = submitted_expense()
    error = expense_error(expense, today)
    if error:
        return expense_form(expense, today, error, expense_id=id)

    if not update_expense(id, g.user["id"], **expense_values(expense)):
        abort(404)
    return redirect(url_for("profile", updated=1))


@app.route(
    f"/expenses/<int(max={MAX_SQLITE_INTEGER}):id>/delete", methods=["GET", "POST"]
)
def delete_expense(id):
    if g.user is None:
        return redirect(url_for("login"))

    # As in edit_expense(), another user's expense looks the same as a missing one.
    if request.method == "POST":
        if not delete_saved_expense(id, g.user["id"]):
            abort(404)
        return redirect(url_for("profile", deleted=1))

    expense = get_expense(id, g.user["id"])
    if expense is None:
        abort(404)
    return render_template("delete_expense.html", expense=expense)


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


if __name__ == "__main__":
    app.run(debug=True, port=5001)
