from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CameraBase(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    rtsp_url: str = Field(min_length=1)
    location: str | None = Field(default=None, max_length=255)
    is_enabled: bool = True
    inference_fps: int = Field(default=5, ge=1, le=60)
    confidence_threshold: float = Field(default=0.5, ge=0.05, le=1.0)


class CameraCreate(CameraBase):
    pass


class CameraUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    rtsp_url: str | None = Field(default=None, min_length=1)
    location: str | None = Field(default=None, max_length=255)
    is_enabled: bool | None = None
    status: str | None = Field(default=None, max_length=32)
    inference_fps: int | None = Field(default=None, ge=1, le=60)
    confidence_threshold: float | None = Field(default=None, ge=0.05, le=1.0)


class CameraRead(CameraBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: str
    last_seen_at: datetime | None = None
    fps: float = 0.0
    last_frame_at: datetime | None = None


class CameraHealthResponse(BaseModel):
    camera_id: UUID
    status: str
    is_enabled: bool
    fps: float
    last_frame_at: datetime | None = None
    last_seen_at: datetime | None = None
    subscribers: int = 0


class CameraConnectionTestResponse(BaseModel):
    success: bool
    width: int | None = None
    height: int | None = None
    detail: str
