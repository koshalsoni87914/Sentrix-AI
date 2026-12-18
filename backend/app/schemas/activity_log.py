from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ActivityLogCreate(BaseModel):
    actor_id: UUID | None = None
    type: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1)
    metadata: dict[str, Any] | None = None


class ActivityLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    actor_id: UUID | None = None
    type: str
    message: str
    metadata: dict[str, Any] | None = Field(default=None, validation_alias="meta")
    created_at: datetime


class PaginatedActivityLogsResponse(BaseModel):
    items: list[ActivityLogRead]
    total: int
    page: int
    page_size: int
