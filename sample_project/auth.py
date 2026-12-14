"""Authentication and session management built on top of DatabaseClient."""

from typing import Optional

from database import DatabaseClient, UserRecord
from utils import hash_password, is_valid_email, sanitize_username


class AuthService:
    """Handles user registration, login verification, and active sessions."""

    def __init__(self, db: DatabaseClient) -> None:
        self.db = db
        self._active_sessions: dict[str, str] = {}

    def register_user(self, username: str, email: str, password: str) -> UserRecord:
        """Validate inputs and create a new user in the database."""
        clean_name = sanitize_username(username)
        if not clean_name:
            raise ValueError("Username must contain alphanumeric characters.")
        if not is_valid_email(email):
            raise ValueError("Invalid email address.")
        if len(password) < 8:
            raise ValueError("Password must be at least 8 characters long.")

        record = UserRecord(
            username=clean_name,
            email=email.strip().lower(),
            password_hash=hash_password(password),
        )
        self.db.save_user(record)
        return record

    def login(self, username: str, password: str) -> Optional[str]:
        """Verify credentials and return a session token when valid."""
        clean_name = sanitize_username(username)
        user = self.db.get_user(clean_name)
        if user is None:
            return None

        if user.password_hash != hash_password(password):
            self.db.record_event("login_failed", clean_name)
            return None

        token = hash_password(f"{clean_name}:{user.created_at}", salt="session")[:24]
        self._active_sessions[token] = clean_name
        self.db.record_event("login_success", clean_name)
        return token

    def validate_session(self, token: str) -> Optional[str]:
        """Return the username associated with a session token, if active."""
        return self._active_sessions.get(token)
