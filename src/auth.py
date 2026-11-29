"""Small SQLite-backed username/password authentication for the local app."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
from pathlib import Path

PASSWORD_ITERATIONS = 310_000
PASSWORD_MIN_LENGTH = 10
PASSWORD_MAX_LENGTH = 128
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
_DUMMY_SALT = b"government-assistant-auth"


def initialize_auth_db(database_path: Path) -> None:
    """Create the local account table if it does not already exist."""
    database_path = Path(database_path)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path, timeout=10)
    try:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute(
            """CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL,
                username_normalized TEXT NOT NULL UNIQUE,
                password_salt BLOB NOT NULL,
                password_hash BLOB NOT NULL,
                password_iterations INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        connection.commit()
    finally:
        connection.close()


def _normalize_username(username: str) -> str:
    return str(username or "").strip().casefold()


def _derive_password(password: str, salt: bytes, iterations: int) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations, dklen=32)


def create_account(database_path: Path, username: str, password: str) -> tuple[bool, str]:
    """Create an account; return a user-safe status code rather than SQL details."""
    username = str(username or "").strip()
    normalized = _normalize_username(username)
    if not USERNAME_PATTERN.fullmatch(username):
        return False, "invalid_username"
    if not isinstance(password, str) or len(password) < PASSWORD_MIN_LENGTH:
        return False, "password_too_short"
    if len(password) > PASSWORD_MAX_LENGTH:
        return False, "password_too_long"

    salt = secrets.token_bytes(16)
    password_hash = _derive_password(password, salt, PASSWORD_ITERATIONS)
    connection = sqlite3.connect(database_path, timeout=10)
    try:
        connection.execute(
            "INSERT INTO users (username, username_normalized, password_salt, password_hash, password_iterations) "
            "VALUES (?, ?, ?, ?, ?)",
            (username, normalized, salt, password_hash, PASSWORD_ITERATIONS),
        )
        connection.commit()
        return True, "created"
    except sqlite3.IntegrityError:
        return False, "username_taken"
    except sqlite3.Error:
        return False, "database_error"
    finally:
        connection.close()


def authenticate_account(database_path: Path, username: str, password: str) -> str | None:
    """Return the stored display username for a valid login; otherwise None."""
    normalized = _normalize_username(username)
    if not normalized or not isinstance(password, str) or len(password) > PASSWORD_MAX_LENGTH:
        return None

    connection = sqlite3.connect(database_path, timeout=10)
    try:
        row = connection.execute(
            "SELECT username, password_salt, password_hash, password_iterations "
            "FROM users WHERE username_normalized = ?",
            (normalized,),
        ).fetchone()
    except sqlite3.Error:
        return None
    finally:
        connection.close()

    if row is None:
        _derive_password(password, _DUMMY_SALT, PASSWORD_ITERATIONS)
        return None

    display_username, salt, expected_hash, iterations = row
    actual_hash = _derive_password(password, salt, int(iterations))
    return display_username if hmac.compare_digest(actual_hash, expected_hash) else None
