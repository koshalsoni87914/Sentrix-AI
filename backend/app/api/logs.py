from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.activity_log import ActivityLog
from app.models.user import User
from app.schemas.activity_log import ActivityLogRead, PaginatedActivityLogsResponse

router = APIRouter(prefix="/logs", tags=["logs"])


@router.get("", response_model=PaginatedActivityLogsResponse)
def list_activity_logs(
    log_type: str | None = Query(default=None, alias="type"),
    actor_id: UUID | None = Query(default=None),
    start_date: datetime | None = Query(default=None),
    end_date: datetime | None = Query(default=None),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> PaginatedActivityLogsResponse:
    """List activity audit logs with filtering and pagination."""
    stmt = select(ActivityLog)
    if log_type is not None:
        stmt = stmt.where(ActivityLog.type == log_type)
    if actor_id is not None:
        stmt = stmt.where(ActivityLog.actor_id == actor_id)
    if start_date is not None:
        stmt = stmt.where(ActivityLog.created_at >= start_date)
    if end_date is not None:
        stmt = stmt.where(ActivityLog.created_at <= end_date)
    if search:
        stmt = stmt.where(ActivityLog.message.ilike(f"%{search}%"))

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(ActivityLog.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return PaginatedActivityLogsResponse(
        items=[ActivityLogRead.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
