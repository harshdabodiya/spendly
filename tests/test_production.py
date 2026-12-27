"""Tests for the settings app.py uses when it runs on Railway."""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORT = """
import json
from app import app
from database import db
from database.db import create_user, get_user_by_email

demo = get_user_by_email("demo@spendly.com")
create_user("Test User", "test@example.com", "password123")
response = app.test_client().post(
    "/login", data={"email": "test@example.com", "password": "password123"}
)
print(json.dumps({
    "key": app.secret_key,
    "db": str(db.DB_PATH),
    "demo": demo is not None,
    "cookie": response.headers["Set-Cookie"],
}))
"""


def start_app(volume, **env):
    """Import app.py in a new process, because it reads its settings on import."""
    clean = {
        name: value
        for name, value in os.environ.items()
        if name != "SECRET_KEY" and not name.startswith("RAILWAY_")
    }
    return subprocess.run(
        [sys.executable, "-c", REPORT],
        cwd=ROOT,
        env={**clean, "RAILWAY_VOLUME_MOUNT_PATH": str(volume), **env},
        capture_output=True,
        text=True,
    )


def test_production_needs_a_secret_key(tmp_path):
    for env in ({}, {"SECRET_KEY": ""}):
        result = start_app(tmp_path, RAILWAY_ENVIRONMENT_NAME="production", **env)

        assert result.returncode != 0
        assert "Set SECRET_KEY" in result.stderr
    assert not (tmp_path / "expense_tracker.db").exists()


def test_production_settings(tmp_path):
    result = start_app(
        tmp_path, RAILWAY_ENVIRONMENT_NAME="production", SECRET_KEY="a-real-key"
    )
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)

    assert report["key"] == "a-real-key"
    assert Path(report["db"]) == tmp_path.resolve() / "expense_tracker.db"
    assert Path(report["db"]).exists()
    assert report["demo"] is False
    for attribute in ("Secure", "HttpOnly", "SameSite=Lax"):
        assert attribute in report["cookie"]


def test_local_settings(tmp_path):
    result = start_app(tmp_path)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)

    assert report["demo"] is True
    assert "Secure" not in report["cookie"]
