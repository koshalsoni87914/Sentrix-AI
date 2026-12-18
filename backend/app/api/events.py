import csv
from datetime import datetime, timezone
import io
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_role
from app.core.database import get_db
from app.models.enums import EventStatus, Severity, UserRole
from app.models.event import Event
from app.models.user import User
from app.schemas.event import EventRead, EventUpdate, PaginatedEventsResponse
from app.services.activity import log_activity
from app.services.storage import storage_service

router = APIRouter(prefix="/events", tags=["events"])


def _apply_event_filters(
    stmt: Select,
    *,
    start_date: datetime | None,
    end_date: datetime | None,
    camera_id: UUID | None,
    zone_id: UUID | None,
    severity: Severity | None,
    event_status: EventStatus | None,
) -> Select:
    if start_date is not None:
        stmt = stmt.where(Event.detected_at >= start_date)
    if end_date is not None:
        stmt = stmt.where(Event.detected_at <= end_date)
    if camera_id is not None:
        stmt = stmt.where(Event.camera_id == camera_id)
    if zone_id is not None:
        stmt = stmt.where(Event.zone_id == zone_id)
    if severity is not None:
        stmt = stmt.where(Event.severity == severity)
    if event_status is not None:
        stmt = stmt.where(Event.status == event_status)
    return stmt


def _serialize_event(event: Event, include_urls: bool = True) -> EventRead:
    snapshot_url: str | None = None
    annotated_url: str | None = None
    if include_urls:
        try:
            if event.snapshot_key:
                snapshot_url = storage_service.get_presigned_url(event.snapshot_key)
            if event.annotated_key:
                annotated_url = storage_service.get_presigned_url(event.annotated_key)
        except Exception:
            pass

    return EventRead(
        id=event.id,
        camera_id=event.camera_id,
        zone_id=event.zone_id,
        track_id=event.track_id,
        confidence=event.confidence,
        severity=event.severity,
        status=event.status,
        detected_at=event.detected_at,
        snapshot_key=event.snapshot_key,
        annotated_key=event.annotated_key,
        acknowledged_by=event.acknowledged_by,
        acknowledged_at=event.acknowledged_at,
        notes=event.notes,
        snapshot_url=snapshot_url,
        annotated_url=annotated_url,
    )


@router.get("/export.csv")
def export_events_csv(
    start_date: datetime | None = Query(default=None),
    end_date: datetime | None = Query(default=None),
    camera_id: UUID | None = Query(default=None),
    zone_id: UUID | None = Query(default=None),
    severity: Severity | None = Query(default=None),
    event_status: EventStatus | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    """Export filtered intrusion events as a CSV download and log the export."""
    stmt = _apply_event_filters(
        select(Event).order_by(Event.detected_at.desc()),
        start_date=start_date,
        end_date=end_date,
        camera_id=camera_id,
        zone_id=zone_id,
        severity=severity,
        event_status=event_status,
    )
    rows = list(db.scalars(stmt))

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "id",
            "camera_id",
            "zone_id",
            "track_id",
            "confidence",
            "severity",
            "status",
            "detected_at",
            "snapshot_key",
            "annotated_key",
            "acknowledged_by",
            "acknowledged_at",
            "notes",
        ]
    )
    for ev in rows:
        writer.writerow(
            [
                str(ev.id),
                str(ev.camera_id),
                str(ev.zone_id) if ev.zone_id else "",
                ev.track_id,
                ev.confidence,
                ev.severity.value,
                ev.status.value,
                ev.detected_at.isoformat(),
                ev.snapshot_key or "",
                ev.annotated_key or "",
                str(ev.acknowledged_by) if ev.acknowledged_by else "",
                ev.acknowledged_at.isoformat() if ev.acknowledged_at else "",
                ev.notes or "",
            ]
        )

    log_activity(
        db,
        action_type="events.exported",
        message=f"User {current_user.email} exported {len(rows)} events to CSV",
        actor_id=current_user.id,
        meta={"count": len(rows)},
    )
    db.commit()

    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="events.csv"'},
    )


@router.get("", response_model=PaginatedEventsResponse)
def list_events(
    start_date: datetime | None = Query(default=None),
    end_date: datetime | None = Query(default=None),
    camera_id: UUID | None = Query(default=None),
    zone_id: UUID | None = Query(default=None),
    severity: Severity | None = Query(default=None),
    event_status: EventStatus | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> PaginatedEventsResponse:
    """List intrusion events with filtering and pagination."""
    base_stmt = _apply_event_filters(
        select(Event),
        start_date=start_date,
        end_date=end_date,
        camera_id=camera_id,
        zone_id=zone_id,
        severity=severity,
        event_status=event_status,
    )
    total = int(db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0)
    rows = list(
        db.scalars(
            base_stmt.order_by(Event.detected_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return PaginatedEventsResponse(
        items=[_serialize_event(ev) for ev in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{event_id}", response_model=EventRead)
def get_event(
    event_id: UUID,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> EventRead:
    """Retrieve a single intrusion event by ID."""
    event = db.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    return _serialize_event(event)


@router.patch("/{event_id}", response_model=EventRead)
def update_event(
    event_id: UUID,
    payload: EventUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(UserRole.ADMIN, UserRole.SECURITY_OPERATOR)),
) -> EventRead:
    """Update alert status (acknowledge/resolve/false_positive) and notes."""
    event = db.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")

    changes: dict[str, object] = {}
    if payload.status is not None and payload.status != event.status:
        event.status = payload.status
        changes["status"] = payload.status.value
        if payload.status in (
            EventStatus.ACKNOWLEDGED,
            EventStatus.RESOLVED,
            EventStatus.FALSE_POSITIVE,
        ):
            event.acknowledged_by = current_user.id
            event.acknowledged_at = datetime.now(timezone.utc)

    if payload.notes is not None and payload.notes != event.notes:
        event.notes = payload.notes
        changes["notes"] = payload.notes

    log_activity(
        db,
        action_type="event.updated",
        message=f"User {current_user.email} updated event {event.id}",
        actor_id=current_user.id,
        meta={"event_id": str(event.id), "changes": changes},
    )
    db.commit()
    db.refresh(event)
    return _serialize_event(event)
