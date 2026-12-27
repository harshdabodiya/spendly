# Spec: Edit Expense

## Overview

This step lets a signed-in user correct an expense they have already saved. `/expenses/<id>/edit` is currently a placeholder that returns text, so a mistyped amount or a wrong category stays in the user's figures for good. This step replaces the placeholder with the same form used to add an expense, filled in with the saved values, and adds an `Edit` link to each row under recent expenses on the profile. It comes after Step 7 because it reuses that step's form, category list and validation. It is also the first route that takes an expense id from the URL, so it sets the ownership rule that Step 9 (delete) will follow: users can only reach their own expenses.

Out of scope: deleting expenses, editing several at once, an edit history or "last edited" date, a page listing every expense, and returning to the date filter that was active before editing. The profile lists only the 10 newest expenses, so older ones are reached by filtering to their dates first.

## Depends on

- Step 1, Database setup: the `expenses` table and `get_db()`.
- Step 3, Login and Logout: the session and `g.user`.
- Step 5, Backend Connection: `get_recent_transactions()`, which fills the table that gets the links.
- Step 6, Date Filter: `parse_date()`, and the way to reach older expenses.
- Step 7, Add Expense: the form, `CATEGORIES`, the limits and `expense_error()`.

## Routes

- `POST /expenses/<id>/edit` — validate the form and update the expense — logged-in, owner only

Changes to existing routes:

- `GET /expenses/<id>/edit` — shows the filled-in form instead of the placeholder text — logged-in, owner only
- `GET /profile` — links each recent expense to its edit form, and shows a success message when the URL has `?updated=1` — logged-in

Keep the endpoint name `edit_expense` and its `id` argument.

### Both methods

1. If `g.user` is `None`, redirect (302) to `/login`.
2. If no expense has this id, or it belongs to another user, return 404. The two cases must look the same, so nobody can find out which ids exist.
3. An id too large for SQLite (above 9223372036854775807) also returns 404. Without a limit, `sqlite3` raises `OverflowError` and the page returns 500. Setting `max` on the route's `int` converter is enough.

### `GET /expenses/<id>/edit` behaviour

Show the form with the saved values: the amount with two decimals and no thousands separator (`250.00`), the category selected, the date, and the description, or an empty box if it is `NULL`.

### `POST /expenses/<id>/edit` behaviour

Form fields: `amount`, `category`, `date`, `description`.

1. Check sign-in and ownership as above, before validating anything.
2. Trim and validate the fields with the same code as `POST /expenses/add`. The rules, their order and the messages are the ones in `.claude/specs/07-add-expense.md`.
3. On failure, show the form again with status 400, the error, and all four values as typed. Change nothing.
4. On success, update the expense and redirect (302) to `/profile?updated=1`. Saving without changing anything also counts as success.
5. If the expense disappeared between the check and the update, return 404.

Only `amount`, `category`, `date` and `description` change. `id`, `user_id` and `created_at` stay as they were.

## Database changes

No database changes. In `database/db.py`, `expenses` already has every column this step needs.

Two new helpers are needed in `database/db.py`:

- `get_expense(expense_id, user_id)` — returns the row, or `None` if it doesn't exist or belongs to another user.
- `update_expense(expense_id, user_id, amount, category, date, description)` — updates the row and returns `True`, or `False` if it doesn't exist or belongs to another user. The caller passes `None` for an empty description, which is stored as `NULL`.

Both filter by `id` and `user_id` in the SQL itself.

One existing helper changes: `get_recent_transactions()` in `database/queries.py` also returns each expense's `id`, which the profile needs to build the links.

## Templates

- **Create:** none.
- **Rename and modify:** `templates/add_expense.html` becomes `templates/expense_form.html`, used by both routes so that the fields exist only once. It still extends `base.html`. The fields don't change. Only these differ:

  | | Add | Edit |
  |---|---|---|
  | Title | `Add expense — Spendly` | `Edit expense — Spendly` |
  | Heading | `Add an expense` | `Edit expense` |
  | Subtitle | `Record what you spent and when` | `Change the details and save` |
  | Form action | `url_for('add_expense')` | `url_for('edit_expense', id=...)` |
  | Button | `Add expense` | `Save changes` |

- **Modify:** `templates/profile.html`
  - Add a last column to the recent expenses table, headed `Actions`, with an `Edit` link in each row. Give the new cells the same explicit `role` attributes as the others.
  - Give each link an `aria-label` that starts with `Edit` and identifies the expense by its description, or by its category if it has no description. Otherwise a screen reader reads out a list of identical links.
  - Show `Expense updated.` in `.auth-success` at the top of the page when `updated` is true, in the same place as `Expense added.`

## Files to change

- `app.py` — replace the `edit_expense()` placeholder and move it out of the placeholder section, share the form reading and rendering with `add_expense()`, and pass `updated` to `profile.html`
- `database/db.py` — add `get_expense()` and `update_expense()`
- `database/queries.py` — return `id` from `get_recent_transactions()`
- `templates/add_expense.html` — rename to `templates/expense_form.html` with `git mv`
- `templates/profile.html`
- `static/css/profile.css` — style the new column with `pf-` prefixed classes, including the two-line row layout below 600px
- `tests/test_add_expense.py` — in `test_other_expense_routes_are_still_placeholders`, keep only the delete case. In `test_valid_expense_is_saved_and_shown_on_profile`, allow for the new cell if it uses the `pf-td` class
- `tests/test_07-add-expense.py` — `test_no_links_to_edit_or_delete` should check only for delete links
- `CLAUDE.md` — describe the new route, helpers and shared template, and remove Step 8 from the placeholder routes

## Files to create

- `tests/test_edit_expense.py` — uses the fixtures in `tests/conftest.py`

## New dependencies

No new dependencies.

## Rules for implementation

- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug; this step doesn't touch passwords
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- Take the user id only from `g.user` and the expense id only from the URL. Ignore any `id` or `user_id` sent with the form
- Put the ownership check in the `WHERE` clause of both helpers, including the `UPDATE`. Don't fetch the row and compare the user afterwards
- Return 404 for another user's expense, not 403, which would confirm that it exists
- Never change data on a GET request. `SESSION_COOKIE_SAMESITE = "Lax"` is what stops other sites submitting this form for a signed-in user, so don't loosen it
- Reuse `expense_error()`, `CATEGORIES`, `parse_date()` and the limits. Don't copy any validation
- Save the normalised date from `parse_date()`, never the raw text
- `database/queries.py` stays read-only, so `update_expense()` belongs in `database/db.py`
- Open connections the way `create_expense()` does, so they commit on success and always close
- Leave Jinja autoescaping on; never use `|safe` on anything the user typed, including in the `aria-label`
- `/expenses/add` must look and behave exactly as before
- No JavaScript and no inline styles
- Don't implement or link to the delete route
- A hook runs `black` on the whole file after each edit, and `app.py`, `database/db.py`, `database/queries.py` and the existing tests aren't formatted with it yet. Format them in a separate commit before starting, so the changes for this step stay readable

## Tests to write

In `tests/test_edit_expense.py`:

- **Access:** signed-out GET and POST both redirect to `/login`, and the POST changes nothing
- **Ownership:** GET and POST return 404 for an id that doesn't exist, for another user's expense, and for `9223372036854775808`. Another user's expense is unchanged after the POST, even if the submitted values are invalid
- **Form:** GET shows the saved values, with `250.0` as `250.00`, the right category selected, and a `NULL` description as an empty box, not `None`. The heading, button and form action are the edit versions
- **Success:** all four values change, the response redirects to `/profile?updated=1`, and the profile then shows the message, the new values and the new total
- **Unchanged data:** `id`, `user_id`, `created_at`, the number of expenses and the user's other expenses stay the same
- **Accepted values:** saving without changes, and clearing the description, which stores `NULL`
- **Rejected values:** one case for each error message returns 400, keeps the typed values and leaves the saved expense as it was. The full list of bad values is already tested for the add route, which uses the same code
- **Safety:** `id` and `user_id` in the form are ignored, a GET with values in the query string changes nothing, HTML in the description is escaped on the form and in the profile's `aria-label`, and a description containing SQL is saved as plain text
- **Helpers:** `get_expense()` returns `None` and `update_expense()` returns `False` for a missing id and for the wrong user
- **Profile:** every row links to its own expense, the links have distinct labels when the descriptions differ, an expense without a description is labelled by its category, and `Expense updated.` doesn't appear without `?updated=1`

Before this step, all 374 tests in the suite pass.

## Definition of done

Run the app with `.venv/Scripts/python app.py`, open `http://127.0.0.1:5001/login` and sign in as `demo@spendly.com` with password `demo123`. The figures marked * assume the 13 demo expenses, totalling `₹11,642.50`, in the local database when this spec was written. With different data, compare against the figures before editing.

- [ ] Every row under recent expenses on `/profile` has an `Edit` link
- [ ] The link on the `Lunch` row dated 23 Dec 2026 * opens a form showing `250.00`, `Food`, that date and `Lunch`
- [ ] Changing the amount to `300` and saving returns to `/profile` with `Expense updated.`
- [ ] The row then shows `₹300.00`, and the summary shows `₹11,692.50` and still `13` expenses *
- [ ] Refreshing that page changes nothing
- [ ] Changing the category moves the amount to the new category under `Spending by category`
- [ ] Clearing the description and saving leaves it blank on the profile, not `None`, and the form opens with an empty box
- [ ] Opening the form and saving without changes shows `Expense updated.` and the same figures
- [ ] After removing the `max` attribute from the date input in the browser's developer tools, submitting tomorrow's date shows `The date can't be in the future.`, all four fields keep their values, and the profile still shows the old ones
- [ ] An expense older than the 10 newest can be edited after filtering the profile to its date
- [ ] Signed in as a newly registered user, opening the edit URL of a demo expense shows a 404 page, the same as `/expenses/999999/edit`
- [ ] `/expenses/9223372036854775808/edit` shows a 404 page, not a server error
- [ ] Opening an edit URL while signed out goes to `/login`
- [ ] `/expenses/add` still shows its own heading and button, and still adds an expense
- [ ] The `Edit` links can be reached with the keyboard, and the focused link is clearly visible
- [ ] At a window width of 375px, the recent expenses and the form fit without sideways scrolling, and each `Edit` link is easy to tap
- [ ] `static/css/profile.css` contains no hex colour values
- [ ] `/expenses/1/delete` still shows its placeholder text
- [ ] `tests/test_edit_expense.py` passes, and the full test suite has no failures
