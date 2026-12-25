# Spec: Date Filter for Profile Page

## Overview

The date filter lets a signed-in user limit the profile page to a period, such as this month or 10–19 December. Since Step 5, `/profile` has shown each user's real spending, but always for all time, so there is no way to answer "how much did I spend this month?". This step adds a small filter form to the page. The chosen dates go in the URL, and the summary, the category breakdown and the recent expenses all use the same period. It comes before the add, edit and delete steps because it only reads data, and those steps will make the list long enough to need it.

Out of scope: filtering by category or text, sorting, paging, charts, remembering the last filter between visits, and adding, editing or deleting expenses.

## Depends on

- Step 1, Database setup: the `expenses` table, with `date` stored as `YYYY-MM-DD` text.
- Step 3, Login and Logout: the session and `g.user`.
- Step 4, Profile Page Design: `profile.html`, `profile.css` and the `display_date` filter.
- Step 5, Backend Connection: the helpers in `database/queries.py`.

## Routes

No new routes.

Changes to existing routes:

- `GET /profile` — also accepts optional `start_date` and `end_date` query parameters — logged-in (signed-out visitors are still redirected to `/login`)

### `GET /profile` behaviour

1. If `g.user` is `None`, redirect (302) to `/login`, as now.
2. Trim `start_date` and `end_date`. A missing or empty value means no limit on that side, so either date can be used alone.
3. Validate in this order and stop at the first failure:

| Check | Error message |
|---|---|
| Either value is not a real date | `Please enter valid dates.` |
| `start_date` is after `end_date` | `The start date must be on or before the end date.` |

4. On failure, render the page with status 400, `error`, the values as typed, and the all-time figures.
5. Otherwise, render the page with the figures for that period. Both dates are included. Future dates are allowed.

With no parameters, the page shows the same figures as before this step.

### Presets

Three links next to the form, each a plain link to `/profile`:

| Label | `start_date` | `end_date` |
|---|---|---|
| All time | none | none |
| This month | first day of the current month | today |
| Last 30 days | 29 days before today | today |

The preset that matches the current period is highlighted. If two match (on the 30th, `This month` and `Last 30 days` are the same period), highlight only the first. Highlight none for any other period or after an error.

### Period label

A line of text says which period the figures cover:

| Period | Text |
|---|---|
| No dates, or an error | `Showing all time` |
| Both dates | `Showing 10 Dec 2026 – 19 Dec 2026` |
| Start only | `Showing from 10 Dec 2026` |
| End only | `Showing up to 19 Dec 2026` |

## Database changes

No database changes. In `database/db.py`, `expenses.date` is `TEXT NOT NULL` in `YYYY-MM-DD` form, which sorts and compares correctly as text.

## Templates

- **Create:** none
- **Modify:** `templates/profile.html`
  - Add a filter section between the account header and the summary. It contains the presets, a form with two labelled `type="date"` inputs and an `Apply` button, the error (if any) and the period label.
  - The form uses `method="get"` and `action="{{ url_for('profile') }}"`, and keeps the current dates filled in.
  - In the two empty states, show `No expenses in this period.` when a filter is active. Keep `No expenses yet.` when it isn't.

## Files to change

- `app.py` — read and validate the dates in `profile()`, build the presets and pass the period to the queries
- `database/queries.py` — add optional `start_date=None` and `end_date=None` arguments to `get_recent_transactions()`, `get_summary_stats()` and `get_category_breakdown()`. In `get_recent_transactions()`, put them after `limit`
- `templates/profile.html`
- `static/css/profile.css` — style the filter with `pf-` prefixed classes, including the layout below 600px
- `CLAUDE.md` — mention the query parameters on `/profile` and the new arguments of the query helpers

## Files to create

- `tests/test_date_filter.py` — uses the fixtures in `tests/conftest.py`

## New dependencies

No new dependencies.

## Rules for implementation

- No SQLAlchemy or ORMs
- Parameterised queries only. Keep each SQL statement a fixed string, with conditions such as `(:start_date IS NULL OR date >= :start_date)`, instead of assembling a `WHERE` clause
- Passwords hashed with werkzeug; this step doesn't touch passwords
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- Every query must keep its `user_id` condition, so a filter can never show another user's expenses
- Parse dates with `date.fromisoformat()` and catch `ValueError`. It also accepts forms such as `20261210`, so pass the parsed date's `isoformat()` to the queries and the date inputs, never the raw text
- Do all validation on the server. The browser's date picker is only a convenience
- Keep `database/queries.py` free of Flask imports. Reading `request.args`, validation and presets belong in `app.py`
- Keep the same category sort order in the summary and the breakdown, so the top category still matches the first row
- Percentages are shares of the filtered total and still add up to 100
- Keep the limit of 10 recent expenses. `Expenses` in the summary counts every match, so it can be higher than the number of rows
- Build preset links with `url_for('profile', ...)`, and mark the highlighted one with `aria-current="true"` so it isn't shown by colour alone
- Reuse `.form-input`, `.btn-primary` and `.auth-error` from `style.css` where they fit
- No JavaScript, and no inline styles except the existing category bar widths
- Leave Jinja autoescaping on; never use `|safe` on the dates
- Don't implement any expense route or add links to them

## Tests to write

In `tests/test_date_filter.py`:

- **Queries:** each of the three helpers with no dates, start only, end only and both; expenses exactly on the start and end dates are included, and those one day outside are not; a period with no expenses returns the same empty results as a user with none; another user's expenses in the period are never returned
- **Route:** the summary, breakdown and table all follow the period; each error in the table above returns 400 with its message; empty parameters behave like no parameters; `20261210` works as `2026-12-10`; signed-out visitors go to `/login`; HTML in a date parameter is escaped
- **Presets:** the dates in each link, and which one is highlighted, with today's date fixed in the test. Include the 30th of a month

Before this step, the full suite has 130 passes and 16 failures. The failures are in `tests/test_profile.py` (15) and `tests/test_login_logout.py` (1). Those tests still expect the Step 4 sample figures and join date format, or expect `/` to open while signed in. Updating them is separate work. This step must not add any failures.

## Definition of done

Run the app with `.venv/Scripts/python app.py`, open `http://127.0.0.1:5001/login` and sign in as `demo@spendly.com` with password `demo123`. The figures marked * come from the 13 demo expenses in the local database when this spec was written. With different data, compare against the `expenses` table instead.

- [ ] `/profile` shows `Showing all time` with `All time` highlighted, and the summary shows `₹11,642.50`, `13` and `Shopping` *
- [ ] Choosing 10 Dec 2026 to 19 Dec 2026 and clicking `Apply` shows `₹7,750.00`, `6` and `Shopping` *
- [ ] For that period, the table has 6 rows, all dated 10–19 Dec 2026, including expenses on both the 10th and the 19th *
- [ ] For that period, the category amounts add up to the total spent and the percentages add up to 100
- [ ] After applying, both dates are still filled in, the URL contains them, and refreshing the page keeps the filter
- [ ] The label reads `Showing 10 Dec 2026 – 19 Dec 2026`, and no preset is highlighted
- [ ] Entering only a start date or only an end date works, with the matching label
- [ ] `This month` and `Last 30 days` fill in the right dates and are highlighted when chosen
- [ ] `All time` clears both dates and shows the original figures again
- [ ] A period with no expenses shows `₹0.00`, `0`, `—` and `No expenses in this period.` in both sections
- [ ] A new user with no expenses and no filter still sees `No expenses yet.`
- [ ] A start date after the end date shows `The start date must be on or before the end date.`, and both dates stay filled in
- [ ] Opening `/profile?start_date=abc` or `/profile?end_date=2026-02-30` shows `Please enter valid dates.`, not a server error
- [ ] Opening `/profile?start_date=2026-12-10` while signed out goes to `/login`
- [ ] The form and presets can be used with the keyboard alone, and each date input has a visible label
- [ ] At a window width of 375px, the filter fits without sideways scrolling
- [ ] `static/css/profile.css` contains no hex colour values
- [ ] `tests/test_date_filter.py` passes, and the full test suite has no new failures
