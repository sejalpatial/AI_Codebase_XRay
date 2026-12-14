"""Shared utility helpers for the sample application."""

import hashlib
import re
from datetime import datetime, timezone


def hash_password(password: str, salt: str = "xray-demo-salt") -> str:
    """Return a SHA-256 hex digest for a plaintext password and salt."""
    payload = f"{salt}:{password}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def is_valid_email(email: str) -> bool:
    """Validate basic email formatting without executing external lookups."""
    pattern = r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$"
    return bool(re.match(pattern, email.strip()))


def utc_timestamp() -> str:
    """Return the current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def sanitize_username(username: str) -> str:
    """Normalize and strip unsafe characters from a display username."""
    cleaned = re.sub(r"[^A-Za-z0-9_.-]", "", username.strip())
    return cleaned[:32]
