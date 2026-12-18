from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.activity_log import ActivityLog


def log_activity(
    db: Session,
    *,
    action_type: str,
    message: str,
    actor_id: UUID | None = None,
    meta: dict[str, Any] | None = None,
) -> ActivityLog:
    """Create and stage an ActivityLog entry in the active database session."""
    entry = ActivityLog(
        actor_id=actor_id,
        type=action_type,
        message=message,
        meta=meta,
    )
    db.add(entry)
    return entry
