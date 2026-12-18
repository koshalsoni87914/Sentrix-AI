from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import EventStatus, Severity


class EventBase(BaseModel):
    camera_id: UUID
    zone_id: UUID | None = None
    track_id: int
    confidence: float = Field(ge=0.0, le=1.0)
    severity: Severity
    status: EventStatus = EventStatus.NEW
    snapshot_key: str | None = None
    annotated_key: str | None = None
    notes: str | None = None


class EventCreate(EventBase):
    detected_at: datetime | None = None


class EventUpdate(BaseModel):
    status: EventStatus | None = None
    notes: str | None = None


class EventRead(EventBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    detected_at: datetime
    acknowledged_by: UUID | None = None
    acknowledged_at: datetime | None = None
    snapshot_url: str | None = None
    annotated_url: str | None = None


class PaginatedEventsResponse(BaseModel):
    items: list[EventRead]
    total: int
    page: int
    page_size: int
