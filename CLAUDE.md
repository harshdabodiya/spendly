# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Spendly is a personal expense tracker (amounts in ₹) built as a step-by-step course project with Flask, Jinja2 templates, plain CSS, vanilla JS and SQLite. Users can register, sign in, and add, view, edit and delete their expenses; no placeholder routes are left, but `/analytics` is still a "coming soon" page. Implement steps only when asked; don't build other features along the way.

## Commands

Windows machine; the virtualenv is `.venv` (not `venv`).

```
python -m venv .venv
.venv\Scripts\Activate.ps1                         # PowerShell
source .venv/Scripts/activate                      # Git Bash
.venv/Scripts/python -m pip install -r requirements.txt

.venv/Scripts/python app.py                        # dev server, debug mode, http://127.0.0.1:5001
.venv/Scripts/python -m pytest                     # run tests
.venv/Scripts/python -m pytest tests/test_x.py::test_name   # single test
```

- `python3` on this machine is a Microsoft Store alias, not a real interpreter. Use `python` or `.venv/Scripts/python`.
- Importing `app` creates and seeds the database, so tests must point `database.db.DB_PATH` at a temporary file before importing it. See `tests/test_backend_connection.py`.
- `black` is the formatter (pinned in `requirements.txt`, default settings). No linter or build step is configured.
- `.claude/settings.json` defines two Claude Code hooks, both run with the `.venv` Python, so they fail (and the guard stops blocking) if `.venv` is missing:
  - After `Write` or `Edit`, `black` reformats the whole file if it is a `.py` file. Read the file again before further edits.
  - Before `Bash` or `PowerShell`, commands that contain both a delete word (`rm`, `del`, `Remove-Item`, ...) and `expense_tracker.db`, `.env` or `migrations` are blocked. It only matches text, so harmless commands can be blocked too.
- Quick render check without a server: `.venv/Scripts/python -c "from app import app; print(app.test_client().get('/').status_code)"`.
- A long-running server started from a Claude Code background task gets killed under memory pressure. To keep it up, start it in its own window: `Start-Process powershell -ArgumentList '-NoExit','-Command','.\.venv\Scripts\python.exe app.py'`.

## Deployment

- Railway builds and deploys every push to `main` (project `clever-endurance`, service `spendly`). `railpack.json` has the start command. It uses `gunicorn`, which doesn't run on Windows, so `requirements.txt` skips it there.
- `app.py` treats the presence of `RAILWAY_ENVIRONMENT_NAME`, which Railway sets, as production: `SECRET_KEY` is then required, session cookies are sent only over HTTPS, and the demo user isn't created.
- The database is on a Railway volume. `database/db.py` finds it through `RAILWAY_VOLUME_MOUNT_PATH`, which Railway also sets.
- Keep one `gunicorn` worker and one replica, because the app uses a single SQLite file.

## Architecture

- **`app.py`**: the only Python entry point; every route lives here. `/register` and `/login` handle GET and POST, `/logout` ends the session, `/profile` shows the signed-in user's account and spending, `/analytics` is a "coming soon" page for signed-in users, and the other working pages (`/`, `/terms`, `/privacy`) just `render_template`. The figures on `/profile` come from the helpers in `database/queries.py`. Its optional `start_date` and `end_date` query parameters limit all of them to a period (both dates included; either can be used alone). Invalid or reversed dates return 400 with an error and the all-time figures. `parse_date()` normalises the dates and `date_presets()` builds the `All time`, `This month` and `Last 30 days` links. The `display_date` template filter turns `2026-12-24` or `2026-12-24 10:23:00` into `24 Dec 2026`. `/expenses/add` shows the form on GET and saves on POST: `expense_error()` returns the first validation error, which re-renders the form with status 400 and the typed values, and success redirects to `/profile?added=1`, which shows a message. `CATEGORIES` is the only list of allowed categories; the dropdown and the validation both use it. `/expenses/<id>/edit` works the same way for a saved expense and redirects to `/profile?updated=1`. It returns 404 both for a missing expense and for another user's, so ids can't be probed. Both routes share `submitted_expense()`, `expense_error()`, `expense_values()` and `expense_form()`, which renders `expense_form.html` (the edit version if it gets an `expense_id`). `/expenses/<id>/delete` shows a confirmation page (`delete_expense.html`) on GET, deletes only on POST and redirects to `/profile?deleted=1`, with the same 404 rule. `app.py` imports the database helper as `delete_saved_expense`, because the route function is also called `delete_expense`.
- **Database**: `database/db.py` provides `get_db()` (SQLite connection with `row_factory` and foreign keys enabled; the caller closes it), `init_db()` (`CREATE TABLE IF NOT EXISTS` for `users` and `expenses`), `create_user()` (hashes the password; raises `sqlite3.IntegrityError` if the email is taken), `get_user_by_email()` and `get_user_by_id()` (each returns a row or `None`), `create_expense()` (returns the new id; pass `None` for an empty description), `get_expense()` (a row or `None`), `update_expense()` and `delete_expense()` (`True` or `False`), which all take the expense id and the user id and check ownership in the SQL, and `seed_db()` (sample data, only when `users` is empty). `app.py` calls `init_db()` on import, and `seed_db()` too unless it runs in production. The database file `expense_tracker.db` is gitignored.
- **Profile queries**: `database/queries.py` holds read-only helpers with no Flask imports: `get_user_by_id()` (name, email and `member_since` only), `get_recent_transactions()` (newest 10 by default), `get_summary_stats()` and `get_category_breakdown()` (percentages add up to 100). The last three take optional `start_date` and `end_date` arguments (`YYYY-MM-DD` text, inclusive, `None` for no limit). They return plain dicts and lists. `db.py` also has a `get_user_by_id()`, which returns the full row for `load_user()`, so import the module and call `queries.get_user_by_id()`. The summary and breakdown must sort categories the same way (rounded total, then name) so that the top category matches the first row.
- **Auth**: `POST /register` validates on the server, stores emails in lowercase and redirects to `/login?registered=1`, which shows a message in `.auth-success`. Errors are passed to the template as `error` and shown in `.auth-error`. `POST /login` stores only `user_id` in Flask's signed session cookie. `load_user()` runs before each request and sets `g.user` to that user's row, or `None` when signed out; templates can read `g.user` directly. Signing in goes to `/profile`, and signed-in users are redirected there from `/`, `/login` and `/register`. `prevent_page_caching()` sends `Cache-Control: no-store` on everything except static files, so the Back button can't show pages from before a sign-in or sign-out. The session key comes from the `SECRET_KEY` environment variable, with a fallback that only works outside production. `/profile`, `/analytics`, `/expenses/add`, `/expenses/<id>/edit` and `/expenses/<id>/delete` require signing in: each checks `g.user` itself and redirects signed-out visitors to `/login`.
- **Templates**: every page extends `templates/base.html`, which owns the navbar, footer (including links to `/terms` and `/privacy`) and these blocks: `title`, `head` (page-specific `<link>` tags), `content`, `scripts` (page-specific JS). Link with `url_for(...)`. Navbar links to pages use the `nav-page` class, which keeps them visible on phones, and are highlighted by `aria-current="page"`, set by comparing `request.endpoint`.
- **CSS is split into a global file and page files**:
  - `static/css/style.css` is global: design tokens in `:root` (`--ink*`, `--paper*`, `--accent` dark green, `--accent-2`, `--font-display` DM Serif Display, `--font-body` DM Sans, radii), plus navbar, buttons, auth pages, footer and the shared `.legal-*` styles used by both `terms.html` and `privacy.html`.
  - `static/css/landing.css` is loaded only by `landing.html` via `{% block head %}` and styles the hero and the video modal with `lp-` prefixed classes. The old `.hero*` / `.mock-*` rules in `style.css` are now unused by any template.
  - `static/css/profile.css` (`profile.html`, `pf-` classes), `static/css/analytics.css` (`analytics.html`, `an-` classes) and `static/css/delete_expense.css` (`delete_expense.html`, `de-` classes) are loaded in the same way.
- **JavaScript**: `static/js/main.js` is loaded on every page but is empty. Page-specific vanilla JS goes inline in that page's `{% block scripts %}`; for example, the "See how it works" YouTube modal in `landing.html` sets the iframe `src` from `data-src` on open and clears it on close so playback stops. No JS frameworks or libraries are used, so keep it vanilla.

## Conventions

- Commit messages use an `area: description` prefix, e.g. `landing: add privacy policy page and route`.
- Git warns about LF→CRLF on add; this is expected on this Windows checkout.
