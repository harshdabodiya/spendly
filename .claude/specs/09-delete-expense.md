# Spec: Delete Expense

## Overview

This step lets a signed-in user remove an expense they no longer want. `/expenses/<id>/delete` is currently a placeholder that returns text, so a duplicate or an expense added by mistake stays in the user's figures for good, even though the terms and the privacy policy already say that expenses can be deleted at any time. This step replaces the placeholder with a confirmation page that shows the expense and deletes it only when the user presses a button, and adds a `Delete` link to each row under recent expenses on the profile. It comes after Step 8 because it follows the ownership rule set there: users can only reach their own expenses. It is the last placeholder route, so it completes adding, viewing, editing and deleting expenses.

Out of scope: undo or a recycle bin, deleting several expenses at once, deleting an account, a delete link on the edit form, a page listing every expense, and returning to the date filter that was active before deleting. The profile lists only the 10 newest expenses, so older ones are reached by filtering to their dates first.

## Depends on

- Step 1, Database setup: the `expenses` table and `get_db()`.
- Step 3, Login and Logout: the session and `g.user`.
- Step 5, Backend Connection: `get_recent_transactions()`, which fills the table that gets the links.
- Step 6, Date Filter: the `display_date` filter, and the way to reach older expenses.
- Step 8, Edit Expense: `get_expense()`, the `id` in `get_recent_transactions()`, the `Actions` column, and the limit on ids in the URL.

## Routes

- `POST /expenses/<id>/delete` — delete the expense — logged-in, owner only

Changes to existing routes:

- `GET /expenses/<id>/delete` — shows a confirmation page instead of the placeholder text — logged-in, owner only
- `GET /profile` — links each recent expense to its confirmation page, and shows a success message when the URL has `?deleted=1` — logged-in

Keep the endpoint name `delete_expense` and its `id` argument.

### Both methods

1. If `g.user` is `None`, redirect (302) to `/login`.
2. If no expense has this id, or it belongs to another user, return 404. The two cases must look the same, so nobody can find out which ids exist.
3. An id above 9223372036854775807 also returns 404. Use the same `int(max=...)` converter as the edit route.

### `GET /expenses/<id>/delete` behaviour

Show the confirmation page. Delete nothing. `HEAD` requests also delete nothing.

### `POST /expenses/<id>/delete` behaviour

1. Check sign-in and ownership as above.
2. Delete the expense and redirect (302) to `/profile?deleted=1`, so refreshing the page doesn't send the request again.
3. If the expense is already gone, for example because it was deleted in another tab, return 404.

The form has no fields, so ignore anything sent with it.

## Database changes

No database changes. In `database/db.py`, no other table refers to `expenses`, so deleting a row affects nothing else. The `id` column is `AUTOINCREMENT`, so the id of a deleted expense is never given to a new one, and an old delete link can't reach a different expense.

One new helper is needed in `database/db.py`:

- `delete_expense(expense_id, user_id)` — deletes the row and returns `True`, or `False` if it doesn't exist or belongs to another user. It filters by `id` and `user_id` in the SQL itself.

The route function is also called `delete_expense`, so importing the helper by name into `app.py` would clash: the route would replace it and then call itself. Import it as `from database.db import delete_expense as delete_saved_expense`, or call it through the module.

## Templates

- **Create:** `templates/delete_expense.html`
  - Title `Delete expense — Spendly`, heading `Delete this expense?`, subtitle `This can't be undone`.
  - The expense's amount, category, date and description in a `<dl>`, so the user can check it is the right one. Format the amount like the profile (`₹1,450.00`) and the date with `display_date`. Leave out the description if there isn't one.
  - A form with `method="POST"` and `action="{{ url_for('delete_expense', id=expense.id) }}"`, containing only a `Delete expense` submit button in the danger colour.
  - A `Cancel` link to `/profile` below the form.
- **Modify:** `templates/profile.html`
  - Add a `Delete` link after `Edit` in the `Actions` cell of each row. It goes to the confirmation page. The number of columns doesn't change.
  - Give each link an `aria-label` that starts with `Delete` and identifies the expense by its description, or by its category if it has no description, like the `Edit` links.
  - Show `Expense deleted.` in `.auth-success` at the top of the page when `deleted` is true, in the same place as `Expense added.` and `Expense updated.`

## Files to change

- `app.py` — replace the `delete_expense()` placeholder, move it next to `edit_expense()`, remove the empty placeholder section, and pass `deleted` to `profile.html`
- `database/db.py` — add `delete_expense()`
- `templates/profile.html`
- `static/css/profile.css` — style the `Delete` link with a `pf-` prefixed class, including the layout below 600px. The `Edit` link uses negative margins to enlarge its click area, so make sure the two areas don't overlap
- `tests/test_add_expense.py` — remove `test_delete_route_is_still_a_placeholder`, and allow for the second link in the last cell in `test_valid_expense_is_saved_and_shown_on_profile`
- `tests/test_edit_expense.py` — allow for the second link in the last cell where the test compares every `pf-td`
- `tests/test_07-add-expense.py` — remove `test_no_links_to_delete`
- `tests/test_08-edit-expense.py` — remove `test_profile_does_not_link_to_delete`
- `CLAUDE.md` — describe the new route, helper, template and stylesheet, and remove the statements that a placeholder route is left

## Files to create

- `templates/delete_expense.html`
- `static/css/delete_expense.css` — the expense details and the danger button, with `de-` prefixed classes, loaded in `{% block head %}`
- `tests/test_delete_expense.py` — uses the fixtures in `tests/conftest.py`

## New dependencies

No new dependencies.

## Rules for implementation

- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug; this step doesn't touch passwords
- Use CSS variables — never hardcode hex values. Use `--danger` for the button
- All templates extend `base.html`
- Never delete on a GET request. Browsers, link previews and other sites can all trigger one without the user meaning to
- `SESSION_COOKIE_SAMESITE = "Lax"` is what stops other sites submitting this form for a signed-in user, so don't loosen it
- Take the user id only from `g.user` and the expense id only from the URL
- Put the ownership check in the `WHERE` clause of the `DELETE`. Don't rely on an earlier `get_expense()` call
- Return 404 for another user's expense, not 403, which would confirm that it exists
- `database/queries.py` stays read-only, so the helper belongs in `database/db.py`
- Open the connection the way `update_expense()` does, so it commits on success and always closes
- Reuse `.auth-section`, `.auth-container`, `.auth-header`, `.auth-card`, `.btn-submit` and `.auth-switch` from `style.css`
- Leave Jinja autoescaping on; never use `|safe` on anything the user typed, including in the `aria-label`
- No JavaScript, so no `confirm()` dialog, and no inline styles
- Adding and editing expenses must work exactly as before

## Tests to write

In `tests/test_delete_expense.py`:

- **Access:** signed-out GET and POST both redirect to `/login`, and the POST deletes nothing
- **Ownership:** GET and POST return 404 for an id that doesn't exist, for another user's expense, and for `9223372036854775808`. Another user's expense still exists after the POST
- **Confirmation page:** shows the amount, category, date and description, the form uses POST and the right action, and `Cancel` goes to `/profile`. An expense without a description doesn't show `None`
- **GET is safe:** GET and HEAD delete nothing, including with values in the query string
- **Success:** the expense is gone, the response redirects to `/profile?deleted=1`, and the profile then shows the message and the new total, without the expense
- **Unchanged data:** the user's other expenses, other users' expenses and the user's account stay the same
- **Repeated delete:** a second POST for the same id returns 404 and deletes nothing else, and so does opening its edit page
- **Last expense:** deleting the only expense shows `No expenses yet.` and a total of `₹0.00`
- **Safety:** `id` and `user_id` in the form are ignored, and HTML in the description is escaped on the confirmation page and in the profile's `aria-label`
- **Helper:** `delete_expense()` returns `True` once, then `False`, and returns `False` for the wrong user
- **Profile:** every row links to its own confirmation page, an expense without a description is labelled by its category, the `Edit` links still work, and `Expense deleted.` doesn't appear without `?deleted=1`

Before this step, all 473 tests in the suite pass.

## Definition of done

Run the app with `.venv/Scripts/python app.py`, open `http://127.0.0.1:5001/login` and sign in as `demo@spendly.com` with password `demo123`. Deleting can't be undone, so the checks use a new expense instead of the sample data. The figures marked * assume the 13 demo expenses, totalling `₹11,642.50`, in the local database when this spec was written. With different data, compare against the figures before adding.

- [ ] After adding `100.50`, `Food`, today and `Test lunch`, the summary shows `₹11,743.00` and `14` expenses *
- [ ] Every row under recent expenses on `/profile` has an `Edit` and a `Delete` link
- [ ] `Delete` on the `Test lunch` row opens a page showing `₹100.50`, `Food`, today's date and `Test lunch`
- [ ] `Cancel` returns to the profile, and `Test lunch` is still there
- [ ] Opening the confirmation page several times deletes nothing
- [ ] `Delete expense` returns to `/profile` with `Expense deleted.`, and `Test lunch` is gone
- [ ] The summary shows `₹11,642.50` and `13` expenses again *, and `Food` under `Spending by category` has gone down by `₹100.50`
- [ ] Refreshing that page deletes nothing else
- [ ] With the confirmation page open in two tabs, deleting in one and then in the other shows a 404 page in the second
- [ ] An expense with no description can be deleted, and its confirmation page doesn't show `None`
- [ ] An expense older than the 10 newest can be deleted after filtering the profile to its date
- [ ] Signed in as a newly registered user, opening the delete URL of a demo expense shows a 404 page, the same as `/expenses/999999/delete`
- [ ] When that user adds one expense and deletes it, the profile shows `No expenses yet.`
- [ ] `/expenses/9223372036854775808/delete` shows a 404 page, not a server error
- [ ] Opening a delete URL while signed out goes to `/login`
- [ ] Adding and editing an expense still work
- [ ] An expense can be deleted with the keyboard alone, and the focused link or button is always clearly visible
- [ ] At a window width of 375px, the recent expenses and the confirmation page fit without sideways scrolling, and `Edit` and `Delete` are easy to tap without hitting the other
- [ ] `static/css/profile.css` and `static/css/delete_expense.css` contain no hex colour values
- [ ] No route in `app.py` returns placeholder text
- [ ] `tests/test_delete_expense.py` passes, and the full test suite has no failures
