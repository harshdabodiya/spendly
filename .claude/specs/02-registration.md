# Spec: Registration

## Overview

Registration lets a new visitor create a Spendly account with their name, email and password. The form at `/register` already exists and submits a POST, but the route only accepts GET, so submitting it currently returns 405 Method Not Allowed. This step adds the missing server side: it validates the input, hashes the password, stores the user in the `users` table and sends them to the sign-in page with a success message. It comes straight after the database setup because login, profile and expenses all need real user accounts to work with.

Out of scope: signing in, sessions and logout. The new user is not logged in automatically, and submitting the login form will still return 405 after this step.

## Depends on

- Step 1, Database setup: the `users` table and `get_db()` in `database/db.py`.

## Routes

- `POST /register` — validate the form and create the user — public

Changes to existing routes:

- `GET /register` — still shows the empty form — public
- `GET /login` — also shows a success message when the URL has `?registered=1` — public

### `POST /register` behaviour

Form fields: `name`, `email`, `password`.

1. Trim `name` and `email`, and lowercase `email`. Leave `password` exactly as typed.
2. Validate in this order and stop at the first failure:

| Check | Error message |
|---|---|
| Any field is empty | `All fields are required.` |
| Email is not of the form `text@text.text`, or contains spaces | `Please enter a valid email address.` |
| Password is shorter than 8 characters | `Password must be at least 8 characters.` |
| Email is already registered | `An account with this email already exists.` |

3. On failure, render `register.html` again with status 400 and `error`, `name` and `email`. Never send the password back.
4. On success, insert the user and redirect (302) to `/login?registered=1`.

## Database changes

No database changes. In `database/db.py`, the `users` table already has `name`, `email` (`NOT NULL UNIQUE`), `password_hash` and `created_at` with a default.

## Templates

- **Create:** none
- **Modify:**
  - `templates/register.html`
    - Refill the `name` and `email` inputs after an error. Leave the password empty.
    - Add `minlength="8"` to the password input.
    - Change the form's `action` to `url_for('register')`.
  - `templates/login.html`
    - Show `Account created. Please sign in.` in a new `.auth-success` box above the form when the page is opened with `?registered=1`.

## Files to change

- `app.py` — handle POST in `register()`, and pass the success state to `login.html`
- `database/db.py` — add a `create_user(name, email, password)` helper that hashes the password, inserts the row and returns the new user's id
- `templates/register.html`
- `templates/login.html`
- `static/css/style.css` — add `.auth-success` next to `.auth-error`
- `CLAUDE.md` — update the lines that describe registration as front-end only and `database/db.py` as unbuilt

## Files to create

No new files.

## New dependencies

No new dependencies.

## Rules for implementation

- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug (`generate_password_hash`); never store, log or display the plain password
- Use CSS variables — never hardcode hex values. For `.auth-success`, use `--accent-light` and `--accent`
- All templates extend `base.html`
- Do all validation on the server. The HTML `required` and `minlength` attributes are only a convenience
- Detect duplicate emails by catching `sqlite3.IntegrityError` from the insert, so two simultaneous sign-ups can't cause a 500 error
- Close every database connection, including when an error occurs, following the `closing(get_db())` pattern in `database/db.py`
- Use the `?registered=1` parameter for the success message. Don't add `flash()` or a secret key; sessions belong to a later step
- Don't implement `POST /login`, `/logout` or any other placeholder route

## Definition of done

Run the app with `.venv/Scripts/python app.py` and open `http://127.0.0.1:5001/register`. To check server-side validation, first remove the `required`, `minlength` and `type="email"` attributes in the browser's dev tools.

- [ ] `/register` shows the empty form with no error
- [ ] Submitting a valid name, new email and 8-character password goes to `/login?registered=1` and shows `Account created. Please sign in.`
- [ ] Opening `/login` directly shows no success message
- [ ] The new row in `users` has the right name and email, and its `password_hash` is a werkzeug hash rather than the plain password
- [ ] Registering ` New.User@Example.com ` stores `new.user@example.com`
- [ ] Registering `demo@spendly.com` or `DEMO@spendly.com` shows `An account with this email already exists.` and adds no row
- [ ] Submitting an empty field, or a name containing only spaces, shows `All fields are required.`
- [ ] Submitting `abc` as the email shows `Please enter a valid email address.`
- [ ] A 7-character password shows `Password must be at least 8 characters.`
- [ ] After any error, the name and email are still filled in and the password is empty
- [ ] Entering `<b>Test</b>` as the name with a short password shows that text literally in the name field
- [ ] The landing, terms and privacy pages still load, and `/logout` still shows its placeholder text
