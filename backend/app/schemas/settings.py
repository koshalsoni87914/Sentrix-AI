from pydantic import BaseModel, Field

from app.schemas.notification_setting import NotificationSettingCreate, NotificationSettingRead


class NotificationSettingsBulkUpdate(BaseModel):
    settings: list[NotificationSettingCreate]


class RetentionSettingsSchema(BaseModel):
    retention_days: int = Field(ge=1, le=3650)


__all__ = [
    "NotificationSettingRead",
    "NotificationSettingsBulkUpdate",
    "RetentionSettingsSchema",
]
