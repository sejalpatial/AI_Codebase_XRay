"""In-memory database simulation for storing users and audit events."""

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from utils import utc_timestamp


@dataclass
class UserRecord:
    """Represents a stored user account."""

    username: str
    email: str
    password_hash: str
    role: str = "member"
    created_at: str = field(default_factory=utc_timestamp)


class DatabaseClient:
    """Lightweight repository storing users and audit logs in memory."""

    def __init__(self) -> None:
        self._users: Dict[str, UserRecord] = {}
        self._audit_log: List[Dict[str, str]] = []

    def save_user(self, user: UserRecord) -> None:
        """Persist a new or updated user record."""
        self._users[user.username] = user
        self.record_event("user_saved", user.username)

    def get_user(self, username: str) -> Optional[UserRecord]:
        """Fetch a user record by username, returning None if missing."""
        return self._users.get(username)

    def list_users(self) -> List[UserRecord]:
        """Return all stored user records."""
        return list(self._users.values())

    def record_event(self, event_type: str, actor: str) -> None:
        """Append an audit trail entry with a UTC timestamp."""
        self._audit_log.append(
            {
                "event": event_type,
                "actor": actor,
                "timestamp": utc_timestamp(),
            }
        )

    def get_audit_log(self) -> List[Dict[str, str]]:
        """Return a copy of recorded audit events."""
        return list(self._audit_log)
