# Spec: Add Expense

## Overview

This step lets a signed-in user record an expense. `/expenses/add` is currently a placeholder that returns text, so the only expenses in Spendly are the demo user's sample data and anything seeded by a developer. A newly registered user sees an empty profile with no way to fill it. This step replaces the placeholder with a form for the amount, category, date and an optional description, saves the expense to the signed-in user's account and returns them to their profile, where the figures already come from the database. It comes after the profile page and date filter because those give new expenses somewhere to appear, and before editing and deleting because those steps need expenses that users created themselves.

Out of scope: editing or deleting expenses, custom categories, recurring expenses, receipts, importing, other currencies, and changes to the summary, breakdown or date filter.

## Depends on

- Step 1, Database setup: the `expenses` table and `get_db()`.
- Step 3, Login and Logout: the session and `g.user`.
- Step 4, Profile Page Design: `profile.html` and `profile.css`.
- Step 5, Backend Connection: the profile figures come from the `expenses` table.
- Step 6, Date Filter: `parse_date()` in `app.py`.

## Routes

- `POST /expenses/add` — validate the form and save the expense — logged-in

Changes to existing routes:

- `GET /expenses/add` — shows the form instead of the placeholder text — logged-in
- `GET /profile` — also shows a success message when the URL has `?added=1` — logged-in

Keep the endpoint name `add_expense`.

### `GET /expenses/add` behaviour

1. If `g.user` is `None`, redirect (302) to `/login`.
2. Otherwise show the form with today's date filled in, no category chosen, and the amount and description empty.

### `POST /expenses/add` behaviour

Form fields: `amount`, `category`, `date`, `description`.

1. If `g.user` is `None`, redirect (302) to `/login` and save nothing.
2. Trim every field.
3. Validate in this order and stop at the first failure:

| Check | Error message |
|---|---|
| Amount, category or date is empty | `Amount, category and date are required.` |
| Amount is not plain digits with an optional decimal point and one or two decimals, or is outside 0.01 to 10,000,000 | `Enter an amount from ₹0.01 to ₹10,000,000, with up to two decimals.` |
| Category is not in the list below | `Please choose a category from the list.` |
| Date is not a real date | `Please enter a valid date.` |
| Date is after today | `The date can't be in the future.` |
| Description is longer than 200 characters | `Description must be 200 characters or fewer.` |

4. On failure, show the form again with status 400, the error, and all four values as typed. Save nothing.
5. On success, save the expense for `g.user["id"]` and redirect (302) to `/profile?added=1`, so refreshing the page can't save it twice.

### Categories

In this order: `Food`, `Transport`, `Bills`, `Health`, `Entertainment`, `Shopping`, `Other`. These are the names already used by `seed_db()` and by existing data. The match is exact, because a different spelling or case would show up as a separate category on the profile.

## Database changes

No database changes. In `database/db.py`, `expenses` already has `user_id`, `amount` (`REAL NOT NULL`), `category` (`TEXT NOT NULL`), `date` (`TEXT NOT NULL`, stored as `YYYY-MM-DD`), a nullable `description`, and `created_at` with a default.

One new helper is needed in `database/db.py`:

- `create_expense(user_id, amount, category, date, description)` — inserts the expense and returns its new id. The caller passes `None` for an empty description, which is stored as `NULL`.

## Templates

- **Create:** `templates/add_expense.html`
  - Title `Add expense — Spendly`, heading `Add an expense`.
  - The error, if any, in `.auth-error` above the form.
  - A form with `method="POST"` and `action="{{ url_for('add_expense') }}"`, with a visible label for each field:

    | Label | Input |
    |---|---|
    | `Amount (₹)` | `type="number"`, `min="0.01"`, `max="10000000"`, `step="0.01"`, required, focused on load |
    | `Category` | `<select>`, required, starting on an empty `Choose a category` option |
    | `Date` | `type="date"`, `max` set to today, required |
    | `Description (optional)` | `type="text"`, `maxlength="200"` |

  - An `Add expense` submit button, and a `Back to profile` link below the form.
- **Modify:** `templates/profile.html`
  - Add an `Add expense` link to `/expenses/add` in the account header, so it is visible without scrolling.
  - Show `Expense added.` in `.auth-success` at the top of the page when `added` is true.

## Files to change

- `app.py` — replace the `add_expense()` placeholder and move it out of the placeholder section, add the category list and limits as constants, and pass `added` to `profile.html`
- `database/db.py` — add `create_expense()`
- `templates/profile.html`
- `static/css/profile.css` — style the header link with a `pf-` prefixed class, including the layout below 600px
- `CLAUDE.md` — describe the new route and helper, and remove Step 7 from the placeholder routes

## Files to create

- `templates/add_expense.html`
- `tests/test_add_expense.py` — uses the fixtures in `tests/conftest.py`

## New dependencies

No new dependencies.

## Rules for implementation

- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug; this step doesn't touch passwords
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- Take the user id only from `g.user`. Ignore any `user_id` sent with the form
- Do all validation on the server. The input attributes are only a convenience
- Check the amount's format before converting it. `float()` and `Decimal()` accept `nan`, `inf` and `1e5`, which must be rejected. Allow only the digits 0–9, because `\d` also matches digits from other scripts
- Use `parse_date()` and save the normalised date it returns, never the raw text. On an error, show the raw text again
- Keep the category list in one place in `app.py`, and use it for both the dropdown and the validation, so Step 8 can reuse it
- `database/queries.py` stays read-only, so `create_expense()` belongs in `database/db.py`
- Open the connection the way `create_user()` does, so it commits on success and always closes
- Reuse `.auth-section`, `.auth-container`, `.auth-card`, `.form-group`, `.form-input`, `.btn-submit` and `.auth-switch` from `style.css`. The form shouldn't need a new stylesheet
- Leave Jinja autoescaping on; never use `|safe` on anything the user typed
- `SESSION_COOKIE_SAMESITE = "Lax"` is what stops other sites submitting this form for a signed-in user. Don't loosen it, and never save an expense on a GET request
- Don't change the navbar. Existing tests check its links
- No JavaScript and no inline styles
- Don't implement or link to the edit and delete routes

## Tests to write

In `tests/test_add_expense.py`:

- **Access:** signed-out GET and POST both redirect to `/login`, and the POST saves nothing
- **Form:** GET shows all four labelled fields, today's date, and the seven categories in order
- **Success:** the expense is saved with the right values and user, the response redirects to `/profile?added=1`, and the profile then shows the message, the expense and the new total
- **Accepted values:** `0.01`, `10000000`, `99.5`, today's date, a 200-character description, an empty description stored as `NULL`, and spaces around values
- **Rejected values:** each row of the error table returns 400 with its message, keeps the typed values and saves nothing. For the amount, include `0`, `-5`, `abc`, `nan`, `inf`, `1e5`, `1,000`, `1.234` and `10000000.01`. For the category, include `food`. For the date, include `2026-02-30` and tomorrow
- **Safety:** a `user_id` in the form is ignored, another user's profile doesn't show the expense, HTML in the description is escaped on the form and the profile, and a description containing SQL is saved as plain text
- **Profile:** the header links to `/expenses/add`, and `Expense added.` doesn't appear without `?added=1`

Before this step, all 194 tests in the suite pass.

## Definition of done

Run the app with `.venv/Scripts/python app.py`, open `http://127.0.0.1:5001/login` and sign in as `demo@spendly.com` with password `demo123`. The figures marked * assume the 13 demo expenses, totalling `₹11,642.50`, in the local database when this spec was written. With different data, compare against the figures before adding.

- [ ] `/profile` has an `Add expense` link in the account header, and it opens the form
- [ ] The form shows today's date, `Choose a category`, and the seven categories in the order above
- [ ] Adding `100.50`, `Food`, today and `Test lunch` returns to `/profile` with `Expense added.`
- [ ] The summary then shows `₹11,743.00` and `14` *, and `Test lunch` is the first row under recent expenses
- [ ] Refreshing that page doesn't add the expense again
- [ ] An expense with no description saves, and its description is blank on the profile, not `None`
- [ ] An expense dated last month shows up when the profile is filtered to that date, but not under `This month`
- [ ] The browser won't submit the form with an empty amount, category or date
- [ ] After removing the `max` attribute from the date input in the browser's developer tools, submitting tomorrow's date shows `The date can't be in the future.`, and all four fields keep their values
- [ ] After changing the amount input to `type="text"` in the developer tools, submitting `nan` or `1e5` shows the amount error, not a server error
- [ ] A description of `<b>hi</b>` appears as typed on the profile, not in bold
- [ ] A newly registered user can add their first expense, and `No expenses yet.` is replaced by real figures
- [ ] That user's expense doesn't appear on the demo user's profile
- [ ] Opening `/expenses/add` while signed out goes to `/login`
- [ ] The form can be filled in and submitted with the keyboard alone
- [ ] At a window width of 375px, the form and the profile header fit without sideways scrolling
- [ ] `static/css/profile.css` contains no hex colour values
- [ ] `/expenses/1/edit` and `/expenses/1/delete` still show their placeholder text
- [ ] `tests/test_add_expense.py` passes, and the full test suite has no failures
