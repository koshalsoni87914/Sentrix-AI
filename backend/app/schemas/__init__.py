from app.schemas.activity_log import ActivityLogCreate, ActivityLogRead, PaginatedActivityLogsResponse
from app.schemas.auth import LoginRequest, RefreshRequest, TokenResponse
from app.schemas.camera import (
    CameraConnectionTestResponse,
    CameraCreate,
    CameraHealthResponse,
    CameraRead,
    CameraUpdate,
)
from app.schemas.event import EventCreate, EventRead, EventUpdate, PaginatedEventsResponse
from app.schemas.notification_setting import (
    NotificationSettingCreate,
    NotificationSettingRead,
    NotificationSettingUpdate,
)
from app.schemas.user import UserCreate, UserRead, UserUpdate
from app.schemas.zone import ZoneCreate, ZoneRead, ZoneUpdate

__all__ = [
    "LoginRequest",
    "RefreshRequest",
    "TokenResponse",
    "UserCreate",
    "UserRead",
    "UserUpdate",
    "CameraCreate",
    "CameraRead",
    "CameraUpdate",
    "CameraHealthResponse",
    "CameraConnectionTestResponse",
    "ZoneCreate",
    "ZoneRead",
    "ZoneUpdate",
    "EventCreate",
    "EventRead",
    "EventUpdate",
    "PaginatedEventsResponse",
    "ActivityLogCreate",
    "ActivityLogRead",
    "PaginatedActivityLogsResponse",
    "NotificationSettingCreate",
    "NotificationSettingRead",
    "NotificationSettingUpdate",
]
