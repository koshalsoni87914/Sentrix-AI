from fastapi import APIRouter, Depends
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import require_role
from app.core.config import settings
from app.core.database import get_db
from app.models.enums import UserRole
from app.models.notification_setting import NotificationSetting
from app.models.user import User
from app.schemas.notification_setting import NotificationSettingRead
from app.schemas.settings import NotificationSettingsBulkUpdate, RetentionSettingsSchema
from app.services.activity import log_activity

router = APIRouter(
    prefix="/settings",
    tags=["settings"],
    dependencies=[Depends(require_role(UserRole.ADMIN))],
)


@router.get("/notifications", response_model=list[NotificationSettingRead])
def list_notification_settings(db: Session = Depends(get_db)) -> list[NotificationSetting]:
    """List configured notification channels (Admin only)."""
    return list(db.scalars(select(NotificationSetting).order_by(NotificationSetting.channel.asc())))


@router.put("/notifications", response_model=list[NotificationSettingRead])
def replace_notification_settings(
    payload: NotificationSettingsBulkUpdate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role(UserRole.ADMIN)),
) -> list[NotificationSetting]:
    """Replace notification channel settings (Admin only)."""
    db.execute(delete(NotificationSetting))
    created: list[NotificationSetting] = []
    for item in payload.settings:
        row = NotificationSetting(
            channel=item.channel,
            target=item.target,
            is_enabled=item.is_enabled,
            min_severity=item.min_severity,
        )
        db.add(row)
        created.append(row)
    db.flush()

    log_activity(
        db,
        action_type="settings.notifications_updated",
        message=f"Admin {current_admin.email} updated {len(created)} notification setting(s)",
        actor_id=current_admin.id,
        meta={"count": len(created)},
    )
    db.commit()
    for row in created:
        db.refresh(row)
    return created


@router.get("/retention", response_model=RetentionSettingsSchema)
def get_retention_settings() -> RetentionSettingsSchema:
    """Return configured snapshot retention period in days (Admin only)."""
    return RetentionSettingsSchema(retention_days=settings.RETENTION_DAYS)


@router.put("/retention", response_model=RetentionSettingsSchema)
def update_retention_settings(
    payload: RetentionSettingsSchema,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role(UserRole.ADMIN)),
) -> RetentionSettingsSchema:
    """Update snapshot retention period in days (Admin only)."""
    previous = settings.RETENTION_DAYS
    settings.RETENTION_DAYS = payload.retention_days
    log_activity(
        db,
        action_type="settings.retention_updated",
        message=f"Admin {current_admin.email} updated retention from {previous} to {payload.retention_days} days",
        actor_id=current_admin.id,
        meta={"previous_days": previous, "retention_days": payload.retention_days},
    )
    db.commit()
    return RetentionSettingsSchema(retention_days=settings.RETENTION_DAYS)
