from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_role
from app.core.database import get_db
from app.models.camera import Camera
from app.models.enums import UserRole
from app.models.user import User
from app.models.zone import Zone
from app.schemas.zone import ZoneCreate, ZoneRead, ZoneUpdate
from app.services.activity import log_activity
from app.workers.camera_manager import camera_manager

router = APIRouter(prefix="/zones", tags=["zones"])


def _get_zone_or_404(db: Session, zone_id: UUID) -> Zone:
    zone = db.get(Zone, zone_id)
    if zone is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Zone not found")
    return zone


@router.get("", response_model=list[ZoneRead])
def list_zones(
    camera_id: UUID | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[Zone]:
    """List restricted zones, optionally filtered by camera_id (all authenticated roles)."""
    stmt = select(Zone).order_by(Zone.name.asc())
    if camera_id is not None:
        stmt = stmt.where(Zone.camera_id == camera_id)
    return list(db.scalars(stmt))


@router.get("/{zone_id}", response_model=ZoneRead)
def get_zone(
    zone_id: UUID,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> Zone:
    """Retrieve a single restricted zone by ID (all authenticated roles)."""
    return _get_zone_or_404(db, zone_id)


@router.post("", response_model=ZoneRead, status_code=status.HTTP_201_CREATED)
def create_zone(
    payload: ZoneCreate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role(UserRole.ADMIN)),
) -> Zone:
    """Create a restricted polygon zone for a camera (Admin only)."""
    camera = db.get(Camera, payload.camera_id)
    if camera is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Camera not found")

    zone = Zone(
        camera_id=payload.camera_id,
        name=payload.name,
        polygon=payload.polygon,
        severity=payload.severity,
        schedule=payload.schedule,
        dwell_seconds=payload.dwell_seconds,
        is_enabled=payload.is_enabled,
    )
    db.add(zone)
    db.flush()

    log_activity(
        db,
        action_type="zone.created",
        message=f"Admin {current_admin.email} created zone '{zone.name}' on camera '{camera.name}'",
        actor_id=current_admin.id,
        meta={"zone_id": str(zone.id), "camera_id": str(camera.id), "severity": zone.severity.value},
    )
    db.commit()
    db.refresh(zone)
    camera_manager.sync_camera(zone.camera_id)
    return zone


@router.patch("/{zone_id}", response_model=ZoneRead)
def update_zone(
    zone_id: UUID,
    payload: ZoneUpdate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role(UserRole.ADMIN)),
) -> Zone:
    """Update a restricted zone (Admin only)."""
    zone = _get_zone_or_404(db, zone_id)
    changes: dict[str, object] = {}

    for field in ("name", "polygon", "severity", "schedule", "dwell_seconds", "is_enabled"):
        value = getattr(payload, field)
        if value is not None and value != getattr(zone, field):
            setattr(zone, field, value)
            changes[field] = value.value if hasattr(value, "value") else value

    log_activity(
        db,
        action_type="zone.updated",
        message=f"Admin {current_admin.email} updated zone '{zone.name}'",
        actor_id=current_admin.id,
        meta={"zone_id": str(zone.id), "changes": changes},
    )
    db.commit()
    db.refresh(zone)
    camera_manager.sync_camera(zone.camera_id)
    return zone


@router.delete("/{zone_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_zone(
    zone_id: UUID,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role(UserRole.ADMIN)),
) -> Response:
    """Delete a restricted zone (Admin only)."""
    zone = _get_zone_or_404(db, zone_id)
    zone_name = zone.name
    zone_id_str = str(zone.id)
    camera_uuid = zone.camera_id
    camera_id_str = str(camera_uuid)
    db.delete(zone)

    log_activity(
        db,
        action_type="zone.deleted",
        message=f"Admin {current_admin.email} deleted zone '{zone_name}'",
        actor_id=current_admin.id,
        meta={"zone_id": zone_id_str, "camera_id": camera_id_str, "name": zone_name},
    )
    db.commit()
    camera_manager.sync_camera(camera_uuid)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
