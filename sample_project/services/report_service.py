"""Reporting service that summarizes user and audit metrics."""

from typing import Dict

from database import DatabaseClient


def generate_activity_summary(db: DatabaseClient) -> Dict[str, int]:
    """Compute counts of users and login events from the database."""
    events = db.get_audit_log()
    successful_logins = sum(1 for item in events if item["event"] == "login_success")
    failed_logins = sum(1 for item in events if item["event"] == "login_failed")

    return {
        "total_users": len(db.list_users()),
        "total_events": len(events),
        "successful_logins": successful_logins,
        "failed_logins": failed_logins,
    }
