---
description: Insert one random test user into the Spendly database
allowed-tools: Read, Bash(.venv/Scripts/python:*)
---

Read `database/db.py` to confirm the `users` schema and the `get_db()` helper.

Then run a one-off Python script with `.venv/Scripts/python` that:

1. Generates a realistic random Indian name, and an email derived from it
   with a 2-3 digit suffix, e.g. `rahul.sharma91@example.com`.
2. Checks whether that email is already in `users`, and regenerates it until it is unique.
3. Hashes the password `password123` with werkzeug's `generate_password_hash`.
4. Inserts the user through `get_db()` with a parameterised query, commits,
   and closes the connection.

Do not modify any project files or existing rows.

Report the new user's id, name, email and password.
