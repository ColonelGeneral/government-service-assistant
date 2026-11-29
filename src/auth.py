"""Small SQLite-backed username/password authentication for the local app."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

PASSWORD_ITERATIONS = 310_000
PASSWORD_MIN_LENGTH = 10
PASSWORD_MAX_LENGTH = 128
LOGIN_SESSION_DAYS = 30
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
        connection.execute(
            """CREATE TABLE IF NOT EXISTS login_sessions (
                token_hash TEXT PRIMARY KEY,
                username_normalized TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (username_normalized) REFERENCES users(username_normalized) ON DELETE CASCADE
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


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def create_login_session(database_path: Path, username: str) -> tuple[str | None, str | None]:
    """Create an opaque browser token and store only its SHA-256 digest."""
    normalized = _normalize_username(username)
    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    expires_at = (datetime.now(timezone.utc) + timedelta(days=LOGIN_SESSION_DAYS)).isoformat()
    connection = sqlite3.connect(database_path, timeout=10)
    try:
        row = connection.execute(
            "SELECT username FROM users WHERE username_normalized = ?", (normalized,)
        ).fetchone()
        if row is None:
            return None, None
        connection.execute("DELETE FROM login_sessions WHERE expires_at <= ?", (_utc_now(),))
        connection.execute(
            "INSERT INTO login_sessions (token_hash, username_normalized, expires_at) VALUES (?, ?, ?)",
            (token_hash, normalized, expires_at),
        )
        connection.commit()
        return raw_token, expires_at
    except sqlite3.Error:
        return None, None
    finally:
        connection.close()


def authenticate_session(database_path: Path, token: str | None) -> str | None:
    """Resolve a non-expired browser token to its account username."""
    if not isinstance(token, str) or not 40 <= len(token) <= 100:
        return None
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    connection = sqlite3.connect(database_path, timeout=10)
    try:
        row = connection.execute(
            """SELECT users.username FROM login_sessions
               JOIN users ON users.username_normalized = login_sessions.username_normalized
               WHERE login_sessions.token_hash = ? AND login_sessions.expires_at > ?""",
            (token_hash, _utc_now()),
        ).fetchone()
        return row[0] if row else None
    except sqlite3.Error:
        return None
    finally:
        connection.close()


def revoke_login_session(database_path: Path, token: str | None) -> None:
    """Invalidate a browser token on logout."""
    if not isinstance(token, str) or not 40 <= len(token) <= 100:
        return
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    connection = sqlite3.connect(database_path, timeout=10)
    try:
        connection.execute("DELETE FROM login_sessions WHERE token_hash = ?", (token_hash,))
        connection.commit()
    finally:
        connection.close()
