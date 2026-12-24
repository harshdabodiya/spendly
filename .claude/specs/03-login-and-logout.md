# Spec: Login and Logout

## Overview

Login and logout let a registered user sign in to Spendly, stay signed in while they move between pages, and sign out again. The form at `/login` already exists and submits a POST, but the route only accepts GET, so submitting it currently returns 405 Method Not Allowed; `/logout` is a placeholder that returns text. This step checks the email and password against the `users` table, remembers the user in Flask's signed session cookie, and makes the navbar show who is signed in. It follows registration because it needs real accounts, and it comes before the profile and expense steps because they need to know whose data to show.

Out of scope: the profile page, protecting any route from signed-out visitors (no page needs it yet; Step 4 is the first), "remember me", password reset and limiting repeated login attempts.

## Depends on

- Step 1, Database setup: the `users` table, `get_db()` and the seeded demo user.
- Step 2, Registration: `create_user()`, emails stored in lowercase, and the `/login?registered=1` message.

## Routes

- `POST /login` — check the credentials and start a session — public

Changes to existing routes:

- `GET /login` — still shows the form, but redirects to `/` if already signed in — public
- `GET /register` and `POST /register` — redirect to `/` if already signed in — public
- `GET /logout` — replaces the placeholder: ends the session and redirects to `/` — public (does nothing harmful when signed out)

### `POST /login` behaviour

Form fields: `email`, `password`.

1. If already signed in, redirect to `/` without checking the form.
2. Trim and lowercase `email`, the same way registration does. Leave `password` exactly as typed.
3. Validate in this order and stop at the first failure:

| Check | Error message | Status |
|---|---|---|
| Either field is empty | `All fields are required.` | 400 |
| No user has this email, or the password is wrong | `Invalid email or password.` | 401 |

4. On failure, render `login.html` again with `error` and `email`. Never send the password back.
5. On success, clear the session, store only the user's id as `session["user_id"]`, and redirect (302) to `/`.

Login goes to `/` for now because `/profile` is still a plain-text placeholder. Step 4 can change the destination.

### Signed-in user on every page

Before each request, look up `session["user_id"]` in the database and store the row in `g.user`, or `None` when signed out. If the id no longer matches a user (for example, the database file was deleted), clear the session and treat the visitor as signed out. Skip the lookup for static files.

## Database changes

No database changes. The `users` table in `database/db.py` already has `id`, `name`, `email` (`NOT NULL UNIQUE`) and `password_hash`. Only new query helpers are needed.

## Templates

- **Create:** none
- **Modify:**
  - `templates/base.html`
    - Signed out: keep `Sign in` and `Get started` as they are.
    - Signed in: show the user's name in a `.nav-user` element and a `Sign out` link to `url_for('logout')`.
    - Give `Sign out` the `nav-cta` class. `style.css` hides every other navbar link below 600px, so without it phone users couldn't sign out.
  - `templates/login.html`
    - Refill the `email` input after an error. Leave the password empty.
    - Change the form's `action` to `url_for('login')`.
  - `templates/landing.html`
    - When signed in, hide the hero's `Create free account` button and the whole `.cta-section`, because `/register` would only redirect back here. Keep `See how it works`.

## Files to change

- `app.py` — set the secret key, load `g.user` before each request, handle POST in `login()`, redirect signed-in users away from `login()` and `register()`, and implement `logout()` (moved out of the placeholder section)
- `database/db.py` — add `get_user_by_email(email)` and `get_user_by_id(user_id)`, each returning a row or `None`
- `templates/base.html`
- `templates/login.html`
- `templates/landing.html`
- `static/css/style.css` — add `.nav-user` next to the other navbar styles, cutting off very long names with an ellipsis
- `CLAUDE.md` — update the lines that describe signing in as front-end only and `/logout` as a placeholder, and mention `SECRET_KEY`, `g.user` and the new helpers

## Files to create

No new files.

## New dependencies

No new dependencies. `session` and `g` come with Flask, and `check_password_hash` comes with werkzeug.

## Rules for implementation

- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug; verify with `check_password_hash`, and never store, log or display the plain password
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- Read the secret key from the `SECRET_KEY` environment variable, falling back to an obviously named development-only value so the app still runs without setup. Never commit a real key
- Set `SESSION_COOKIE_SAMESITE` to `"Lax"`. Leave `SESSION_COOKIE_HTTPONLY` at its default of on
- Store only `user_id` in the session. The cookie is signed but not encrypted, so its contents can be read
- Use the same error for an unknown email and a wrong password
- Don't apply the 8-character minimum at login. The demo user's password, `demo123`, has 7 characters
- Close every database connection, including when an error occurs, following the `closing(get_db())` pattern in `database/db.py`
- Don't add `flash()` messages or a `login_required` decorator, and don't implement `/profile` or any expense route

## Definition of done

Run the app with `.venv/Scripts/python app.py` and open `http://127.0.0.1:5001/login`. To check server-side validation, first remove the `required` and `type="email"` attributes in the browser's dev tools. The demo account is `demo@spendly.com` with password `demo123`; it exists only if the database was empty when the app first ran.

- [ ] Signing in as the demo user goes to `/`, and the navbar shows `Demo User` and `Sign out` instead of `Sign in` and `Get started`
- [ ] Signing in with ` DEMO@Spendly.com ` as the email also works
- [ ] A newly registered user sees `Account created. Please sign in.` and can then sign in
- [ ] A wrong password shows `Invalid email or password.`, and an unknown email shows exactly the same message
- [ ] Submitting an empty email or password shows `All fields are required.`
- [ ] After any error, the email is still filled in and the password is empty
- [ ] Entering `"><b>x</b>` as the email shows that text literally in the email field
- [ ] The user stays signed in after a page refresh and on `/terms` and `/privacy`
- [ ] While signed in, opening `/login` or `/register` redirects to `/`
- [ ] While signed in, the landing page has no `Create free account` buttons, and `See how it works` still opens the video
- [ ] `Sign out` goes to `/`, the navbar shows `Sign in` and `Get started` again, and refreshing doesn't sign the user back in
- [ ] Opening `/logout` while signed out goes to `/` with no error
- [ ] At a window width below 600px, `Sign out` is still visible while signed in
- [ ] Deleting the signed-in user's row from `users` and refreshing shows the signed-out navbar with no error
- [ ] `/profile` and the `/expenses/...` routes still show their placeholder text
