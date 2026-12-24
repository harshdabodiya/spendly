# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Spendly is a personal expense tracker (amounts in ₹) built as a step-by-step course project with Flask, Jinja2 templates, plain CSS, vanilla JS and SQLite. Much of the app is intentionally unbuilt: placeholder routes in `app.py` return strings like `"Add expense — coming in Step 7"`. Implement steps only when asked; don't fill in other placeholders along the way.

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
- No tests exist yet; `pytest` and `pytest-flask` are in `requirements.txt` for when they're added.
- No linter, formatter or build step is configured.
- Quick render check without a server: `.venv/Scripts/python -c "from app import app; print(app.test_client().get('/').status_code)"`.
- A long-running server started from a Claude Code background task gets killed under memory pressure. To keep it up, start it in its own window: `Start-Process powershell -ArgumentList '-NoExit','-Command','.\.venv\Scripts\python.exe app.py'`.

## Architecture

- **`app.py`**: the only Python entry point; every route lives here. `/register` and `/login` handle GET and POST, `/logout` ends the session, and the other working pages (`/`, `/terms`, `/privacy`) just `render_template`. Placeholder routes cover `/profile` (Step 4) and `/expenses/add`, `/expenses/<id>/edit`, `/expenses/<id>/delete` (Steps 7–9).
- **Database**: `database/db.py` provides `get_db()` (SQLite connection with `row_factory` and foreign keys enabled; the caller closes it), `init_db()` (`CREATE TABLE IF NOT EXISTS` for `users` and `expenses`), `create_user()` (hashes the password; raises `sqlite3.IntegrityError` if the email is taken), `get_user_by_email()` and `get_user_by_id()` (each returns a row or `None`) and `seed_db()` (sample data, only when `users` is empty). `app.py` calls `init_db()` and `seed_db()` on import. The database file `expense_tracker.db` is gitignored.
- **Auth**: `POST /register` validates on the server, stores emails in lowercase and redirects to `/login?registered=1`, which shows a message in `.auth-success`. Errors are passed to the template as `error` and shown in `.auth-error`. `POST /login` stores only `user_id` in Flask's signed session cookie. `load_user()` runs before each request and sets `g.user` to that user's row, or `None` when signed out; templates can read `g.user` directly. Signed-in users are redirected from `/login` and `/register` to `/`. `prevent_page_caching()` sends `Cache-Control: no-store` on everything except static files, so the Back button can't show pages from before a sign-in or sign-out. The session key comes from the `SECRET_KEY` environment variable, with a development-only fallback. No route requires signing in yet.
- **Templates**: every page extends `templates/base.html`, which owns the navbar, footer (including links to `/terms` and `/privacy`) and these blocks: `title`, `head` (page-specific `<link>` tags), `content`, `scripts` (page-specific JS). Link with `url_for(...)`.
- **CSS is split in two**:
  - `static/css/style.css` is global: design tokens in `:root` (`--ink*`, `--paper*`, `--accent` dark green, `--accent-2`, `--font-display` DM Serif Display, `--font-body` DM Sans, radii), plus navbar, buttons, auth pages, footer and the shared `.legal-*` styles used by both `terms.html` and `privacy.html`.
  - `static/css/landing.css` is loaded only by `landing.html` via `{% block head %}` and styles the hero and the video modal with `lp-` prefixed classes. The old `.hero*` / `.mock-*` rules in `style.css` are now unused by any template.
- **JavaScript**: `static/js/main.js` is loaded on every page but is empty. Page-specific vanilla JS goes inline in that page's `{% block scripts %}`; for example, the "See how it works" YouTube modal in `landing.html` sets the iframe `src` from `data-src` on open and clears it on close so playback stops. No JS frameworks or libraries are used, so keep it vanilla.

## Conventions

- Commit messages use an `area: description` prefix, e.g. `landing: add privacy policy page and route`.
- Git warns about LF→CRLF on add; this is expected on this Windows checkout.
