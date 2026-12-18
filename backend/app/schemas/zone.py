from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import Severity


class ZoneBase(BaseModel):
    camera_id: UUID
    name: str = Field(min_length=1, max_length=120)
    polygon: list[list[float]] = Field(min_length=3)
    severity: Severity = Severity.MEDIUM
    schedule: dict[str, Any] | None = None
    dwell_seconds: int = Field(default=2, ge=0, le=3600)
    is_enabled: bool = True

    @field_validator("polygon")
    @classmethod
    def validate_polygon_points(cls, value: list[list[float]]) -> list[list[float]]:
        """Ensure each polygon vertex is a normalized [x, y] pair in [0.0, 1.0]."""
        for point in value:
            if len(point) != 2:
                raise ValueError("Each polygon point must contain exactly [x, y]")
            x, y = point
            if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
                raise ValueError("Polygon coordinates must be normalized between 0.0 and 1.0")
        return value


class ZoneCreate(ZoneBase):
    pass


class ZoneUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    polygon: list[list[float]] | None = Field(default=None, min_length=3)
    severity: Severity | None = None
    schedule: dict[str, Any] | None = None
    dwell_seconds: int | None = Field(default=None, ge=0, le=3600)
    is_enabled: bool | None = None


class ZoneRead(ZoneBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
