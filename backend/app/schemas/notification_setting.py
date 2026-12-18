from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import NotificationChannel, Severity


class NotificationSettingBase(BaseModel):
    channel: NotificationChannel
    target: str = Field(min_length=1, max_length=255)
    is_enabled: bool = True
    min_severity: Severity = Severity.LOW


class NotificationSettingCreate(NotificationSettingBase):
    pass


class NotificationSettingUpdate(BaseModel):
    target: str | None = Field(default=None, min_length=1, max_length=255)
    is_enabled: bool | None = None
    min_severity: Severity | None = None


class NotificationSettingRead(NotificationSettingBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
