"""Main application entry point for the sample project."""

from auth import AuthService
from database import DatabaseClient
from services import generate_activity_summary
from utils import sanitize_username


def bootstrap_demo_data(auth: AuthService) -> None:
    """Seed the database with a demonstration user account."""
    auth.register_user("alice", "alice@example.com", "correct-horse-battery")


def handle_user_login(auth: AuthService, username: str, password: str) -> bool:
    """Attempt login for a user and report authentication outcome."""
    clean_name = sanitize_username(username)
    token = auth.login(clean_name, password)
    return token is not None and auth.validate_session(token) == clean_name


def run_application() -> dict:
    """Initialize components, authenticate a demo user, and return summary metrics."""
    db = DatabaseClient()
    auth = AuthService(db)
    bootstrap_demo_data(auth)
    logged_in = handle_user_login(auth, "alice", "correct-horse-battery")
    summary = generate_activity_summary(db)
    summary["demo_login_ok"] = int(logged_in)
    return summary


if __name__ == "__main__":
    print(run_application())
