import tempfile
from pathlib import Path

import pytest

from database import db

# app.py opens the database on import, so redirect it before importing app.
_import_dir = tempfile.TemporaryDirectory(prefix="spendly-tests-", ignore_cleanup_errors=True)
db.DB_PATH = Path(_import_dir.name) / "import.db"

from app import app as spendly_app

spendly_app.config["TESTING"] = True


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    """Give every test its own empty database, even if it requests no fixtures."""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()


@pytest.fixture
def app(temp_db):
    """The Flask app, which pytest-flask uses to build `client`."""
    return spendly_app


@pytest.fixture
def user(temp_db):
    """A registered user. The password is 'password123'."""
    return db.get_user_by_id(db.create_user("Test User", "test@example.com", "password123"))


@pytest.fixture
def auth_client(client, user):
    """A test client signed in as `user`."""
    response = client.post("/login", data={"email": user["email"], "password": "password123"})
    assert response.status_code == 302, "auth_client could not sign in, so check login first"
    return client
