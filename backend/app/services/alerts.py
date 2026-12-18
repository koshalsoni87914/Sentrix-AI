import asyncio
import logging
from uuid import UUID, uuid4

import numpy as np
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.metrics import EVENTS_CREATED_TOTAL
from app.models.enums import EventStatus, Severity
from app.models.event import Event
from app.services.activity import log_activity
from app.services.event_bus import QueuedAlert, event_bus
from app.services.notifier import AlertPayload, notifier_service
from app.services.storage import StorageService, encode_jpeg, storage_service
from app.workers.zone_engine import IntrusionEvent
from app.ws.hub import ws_hub

logger = logging.getLogger(__name__)


def record_intrusion_event(
    db: Session,
    *,
    camera_id: UUID,
    camera_name: str,
    intrusion: IntrusionEvent,
    raw_frame: np.ndarray,
    annotated_frame: np.ndarray,
    storage: StorageService | None = None,
    publish_to_bus: bool = True,
) -> tuple[Event, QueuedAlert]:
    """Persist snapshots, Event row, and ActivityLog entry, and enqueue alert dispatch."""
    store = storage or storage_service
    event_id = uuid4()
    severity_enum = Severity(intrusion.severity.lower())

    snapshot_key: str | None = None
    annotated_key: str | None = None
    snapshot_url: str | None = None
    annotated_jpeg: bytes | None = None

    try:
        annotated_jpeg = encode_jpeg(annotated_frame)
        snapshot_key, annotated_key = store.upload_snapshots(
            camera_id=camera_id,
            event_id=event_id,
            raw_frame=raw_frame,
            annotated_frame=annotated_frame,
        )
        try:
            snapshot_url = store.get_presigned_url(annotated_key)
        except Exception:
            snapshot_url = None
    except Exception as exc:
        logger.warning("Failed to upload snapshots to MinIO for event %s: %s", event_id, exc)

    try:
        zone_uuid: UUID | None = UUID(str(intrusion.zone_id))
    except (ValueError, TypeError):
        zone_uuid = None

    db_event = Event(
        id=event_id,
        camera_id=camera_id,
        zone_id=zone_uuid,
        track_id=intrusion.track_id,
        confidence=intrusion.confidence,
        severity=severity_enum,
        status=EventStatus.NEW,
        detected_at=intrusion.detected_at,
        snapshot_key=snapshot_key,
        annotated_key=annotated_key,
    )
    db.add(db_event)
    db.flush()

    log_activity(
        db,
        action_type="intrusion.detected",
        message=(
            f"Intrusion in zone '{intrusion.zone_name}' on camera '{camera_name}' "
            f"(track {intrusion.track_id}, severity {severity_enum.value})"
        ),
        meta={
            "event_id": str(db_event.id),
            "camera_id": str(camera_id),
            "zone_id": str(zone_uuid) if zone_uuid else intrusion.zone_id,
            "track_id": intrusion.track_id,
            "confidence": intrusion.confidence,
            "severity": severity_enum.value,
        },
    )
    db.commit()
    db.refresh(db_event)
    EVENTS_CREATED_TOTAL.labels(
        camera_id=str(camera_id),
        camera_name=camera_name,
        severity=severity_enum.value,
    ).inc()

    ws_message = {
        "type": "intrusion.alert",
        "event": {
            "id": str(db_event.id),
            "camera_id": str(db_event.camera_id),
            "camera_name": camera_name,
            "zone_id": str(db_event.zone_id) if db_event.zone_id else None,
            "zone_name": intrusion.zone_name,
            "track_id": db_event.track_id,
            "confidence": db_event.confidence,
            "severity": db_event.severity.value,
            "status": db_event.status.value,
            "detected_at": db_event.detected_at.isoformat(),
            "snapshot_key": db_event.snapshot_key,
            "annotated_key": db_event.annotated_key,
            "snapshot_url": snapshot_url,
        },
    }
    queued = QueuedAlert(
        ws_message=ws_message,
        camera_name=camera_name,
        zone_name=intrusion.zone_name,
        annotated_jpeg=annotated_jpeg,
    )
    if publish_to_bus:
        event_bus.publish_threadsafe(queued)

    return db_event, queued


async def dispatch_queued_alert(item: QueuedAlert) -> None:
    """Broadcast a queued alert over WebSockets and send outbound notifications."""
    await ws_hub.broadcast(item.ws_message)
    ev = item.ws_message["event"]
    alert = AlertPayload(
        event_id=ev["id"],
        camera_id=ev["camera_id"],
        camera_name=item.camera_name,
        zone_id=ev["zone_id"],
        zone_name=item.zone_name,
        track_id=ev["track_id"],
        confidence=ev["confidence"],
        severity=Severity(ev["severity"]),
        detected_at=ev["detected_at"],
        snapshot_key=ev["snapshot_key"],
        annotated_key=ev["annotated_key"],
        snapshot_url=ev.get("snapshot_url"),
        annotated_jpeg=item.annotated_jpeg,
    )
    with SessionLocal() as db:
        await notifier_service.notify_for_event(db, alert)


async def run_alert_dispatcher() -> None:
    """Continuously drain event_bus and dispatch alerts without blocking callers."""
    while True:
        try:
            item = await event_bus.get()
            asyncio.create_task(dispatch_queued_alert(item))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("Alert dispatcher error: %s", exc)
