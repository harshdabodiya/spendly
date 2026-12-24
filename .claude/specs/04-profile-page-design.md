# Spec: Profile Page Design

## Overview

The profile page is the first page in Spendly that belongs to a signed-in user. `/profile` is currently a placeholder that returns text. This step replaces it with a designed page that shows the user's account details, a spending summary, a breakdown by category and their recent expenses. It also makes `/profile` the place users land after signing in, and makes it the first route that signed-out visitors can't open. It follows login and logout because it needs `g.user` to know whose page to show.

This step is about the page's design. The account details are real and come from `g.user`, but the spending figures are fixed sample data and are the same for every user. A later step replaces them with queries on the `expenses` table.

Out of scope: querying `expenses`, editing the name, email or password, deleting the account, date filters, and adding, editing or deleting expenses.

## Depends on

- Step 1, Database setup: the `users` table, including `created_at`.
- Step 2, Registration: accounts with a non-empty name.
- Step 3, Login and Logout: the session, `g.user` and the signed-in navbar.

## Routes

No new routes.

Changes to existing routes:

- `GET /profile` — replaces the placeholder: shows the profile page — logged-in (signed-out visitors are redirected to `/login`)
- `POST /login` — redirects to `/profile` instead of `/` on success — public
- `GET /login`, `GET /register` and `POST /register` — redirect to `/profile` instead of `/` if already signed in — public

`GET /logout` still redirects to `/`.

### `GET /profile` behaviour

1. If `g.user` is `None`, redirect (302) to `/login`.
2. Otherwise render `profile.html` with `spending=SAMPLE_SPENDING`. The template reads the account details from `g.user`.

### Sample data

Add a `SAMPLE_SPENDING` constant to `app.py`, with a comment saying it is temporary:

- `total`: 6018.50, `expense_count`: 8, `top_category`: `Shopping`
- `categories`, largest first, each with `name`, `amount` and `percent`:

| Name | Amount | Percent |
|---|---|---|
| Shopping | 1899.00 | 32 |
| Bills | 1450.00 | 24 |
| Food | 1110.50 | 18 |
| Health | 640.00 | 11 |
| Entertainment | 499.00 | 8 |
| Other | 300.00 | 5 |
| Transport | 120.00 | 2 |

- `recent`, newest first, each with `date`, `description`, `category` and `amount`:

| Date | Description | Category | Amount |
|---|---|---|---|
| 2026-12-24 | Lunch | Food | 250.00 |
| 2026-12-22 | Auto rickshaw | Transport | 120.00 |
| 2026-12-20 | Electricity bill | Bills | 1450.00 |
| 2026-12-17 | Pharmacy | Health | 640.00 |
| 2026-12-14 | Movie tickets | Entertainment | 499.00 |

## Database changes

No database changes. The `users` table in `database/db.py` already has `name`, `email` and `created_at`, and `get_user_by_id()` already returns the whole row.

## Templates

- **Create:** `templates/profile.html`, with these sections in order:
  1. **Account header:** a round avatar with the first letter of the name in uppercase, the name as the page's `<h1>`, the email, and `Member since 24 Dec 2026` from `created_at`.
  2. **Summary:** three cards showing `Total spent`, `Expenses` and `Top category`.
  3. **Spending by category:** one row per category with its name, amount, percentage and a horizontal bar whose width matches the percentage.
  4. **Recent expenses:** a `<table>` with the columns `Date`, `Description`, `Category` and `Amount`, with amounts aligned right.
- **Modify:** `templates/base.html`
  - When signed in, change `.nav-user` from a `<span>` to a link to `url_for('profile')`.

## Files to change

- `app.py` — add `SAMPLE_SPENDING` and a `display_date` template filter, implement `profile()` (moved out of the placeholder section), and change the redirects in `login()` and `register()`
- `templates/base.html`
- `static/css/style.css` — keep `.nav-user` visible below 600px. The existing rule there hides every navbar link except `.nav-cta`, so the name would disappear once it becomes a link
- `CLAUDE.md` — update the lines that describe `/profile` as a placeholder, the redirects to `/` and "No route requires signing in yet", and mention `SAMPLE_SPENDING`, `display_date` and `profile.css`

## Files to create

- `templates/profile.html`
- `static/css/profile.css` — loaded only by `profile.html` through `{% block head %}`, with `pf-` prefixed classes

## New dependencies

No new dependencies.

## Rules for implementation

- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug; never pass `password_hash` to the page or display it
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- Build the link to every page and static file with `url_for(...)`
- Match the existing look: `--font-display` for headings, `--paper-card` cards with a `--border` border and the existing radius tokens
- Keep it vanilla: no CSS or JS frameworks, chart libraries or icon libraries. The page needs no JavaScript
- An inline `style` is allowed only for the width of the category bars
- Show the category name, amount and percentage as text, so the bars aren't the only way to read the figures
- Show amounts as `₹` with thousands separators and two decimals, such as `₹6,018.50`
- `display_date` accepts both `2026-12-24` and `2026-12-24 10:23:00` and returns `24 Dec 2026`
- Leave Jinja autoescaping on; never use `|safe` on user data
- Check `g.user` directly inside `profile()`. It is the only protected route, so don't add a `login_required` decorator yet
- Don't query `expenses`, and don't implement any expense route or add links to them

## Definition of done

Run the app with `.venv/Scripts/python app.py` and open `http://127.0.0.1:5001/login`. The demo account is `demo@spendly.com` with password `demo123`; it exists only if the database was empty when the app first ran.

- [ ] Opening `/profile` while signed out goes to `/login`
- [ ] Signing in as the demo user goes to `/profile`, with the page styled and no errors in the browser console
- [ ] The header shows the avatar letter `D`, `Demo User`, `demo@spendly.com` and the date the account was created, such as `Member since 24 Dec 2026`
- [ ] The summary shows `₹6,018.50`, `8` and `Shopping`
- [ ] All seven categories are listed from largest to smallest, and each bar's length matches its percentage
- [ ] The recent expenses table shows five rows, newest first, with dates like `24 Dec 2026`
- [ ] A newly registered user who signs in sees their own name, email and join date, with the same sample spending figures
- [ ] A user registered as `<b>Test</b>` sees that text literally in the header and the navbar
- [ ] A user with a 60-character name and a long email doesn't break the layout or cause sideways scrolling
- [ ] While signed in, opening `/login` or `/register` redirects to `/profile`
- [ ] Clicking the name in the navbar opens `/profile` from `/`, `/terms` and `/privacy`
- [ ] At a window width of 375px, the page doesn't scroll sideways, and the navbar still shows the name and `Sign out`
- [ ] `Sign out` goes to `/`, and pressing Back doesn't show the profile page
- [ ] Deleting the signed-in user's row from `users` and refreshing `/profile` goes to `/login` with no error
- [ ] `static/css/profile.css` contains no hex colour values
- [ ] The landing, terms and privacy pages look the same as before, and the `/expenses/...` routes still show their placeholder text
