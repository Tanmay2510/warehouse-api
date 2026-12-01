"""Small helpers for reading configuration from environment variables.

Kept separate from settings.py so the database selection logic can be unit-tested.
"""
from pathlib import Path

import dj_database_url

TRUE_VALUES = {"1", "true", "yes", "on"}


def env_bool(environ, name, default=False):
    value = environ.get(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in TRUE_VALUES


def env_list(environ, name, default=""):
    raw = environ.get(name, default) or ""
    return [item.strip() for item in raw.split(",") if item.strip()]


def cors_origins(environ, name="CORS_ALLOWED_ORIGINS"):
    """Origins without trailing slashes (django-cors-headers rejects them). A loopback
    origin is also allowed under its other name (localhost <-> 127.0.0.1), because the
    browser may open the UI under either name."""
    origins = []
    for origin in env_list(environ, name):
        origin = origin.rstrip("/")
        variants = [origin]
        if "://localhost" in origin:
            variants.append(origin.replace("://localhost", "://127.0.0.1", 1))
        elif "://127.0.0.1" in origin:
            variants.append(origin.replace("://127.0.0.1", "://localhost", 1))
        origins.extend(v for v in variants if v not in origins)
    return origins


def database_config(environ, base_dir):
    """Choose the default database.

    Order of precedence:
    1. DATABASE_URL (hosted Postgres), parsed with dj-database-url.
    2. SQLITE_PATH (local evaluation), a path to an SQLite file.
    3. <base_dir>/db.sqlite3.
    """
    url = (environ.get("DATABASE_URL") or "").strip()
    if url:
        return dj_database_url.parse(
            url,
            conn_max_age=int(environ.get("DATABASE_CONN_MAX_AGE", "60")),
            conn_health_checks=True,
            ssl_require=env_bool(environ, "DATABASE_SSL_REQUIRE", False),
        )

    sqlite_path = (environ.get("SQLITE_PATH") or "").strip()
    name = Path(sqlite_path) if sqlite_path else Path(base_dir) / "db.sqlite3"
    return {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": name,
        "OPTIONS": {
            # Wait for a competing writer instead of failing immediately.
            "timeout": 20,
            # Take the write lock when a transaction starts, so two concurrent
            # stock operations serialize instead of failing with "database is locked"
            # when the second one tries to upgrade a read lock.
            "transaction_mode": "IMMEDIATE",
        },
        # File-backed test database (instead of shared in-memory) so concurrency tests
        # exercise real SQLite locking across threads.
        "TEST": {"NAME": name.with_name(f"test_{name.name}")},
    }
