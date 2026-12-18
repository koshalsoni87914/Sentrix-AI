import uuid
from typing import Any

from sqlalchemy import Boolean, Enum, ForeignKey, Integer, JSON, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import Severity


class Zone(Base):
    """Restricted polygon zone configured on a camera feed."""

    __tablename__ = "zones"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    camera_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cameras.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    polygon: Mapped[list[list[float]]] = mapped_column(JSON, nullable=False)
    severity: Mapped[Severity] = mapped_column(
        Enum(
            Severity,
            name="severity",
            values_callable=lambda obj: [e.value for e in obj],
        ),
        nullable=False,
        default=Severity.MEDIUM,
    )
    schedule: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    dwell_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    camera = relationship("Camera", back_populates="zones")
    events = relationship("Event", back_populates="zone")
