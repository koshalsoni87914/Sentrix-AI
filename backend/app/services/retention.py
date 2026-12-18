import asyncio
from datetime import datetime, timedelta, timezone
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.event import Event
from app.services.activity import log_activity
from app.services.storage import StorageService, storage_service

logger = logging.getLogger(__name__)


def cleanup_expired_events(
    db: Session,
    *,
    storage: StorageService | None = None,
    retention_days: int | None = None,
    now: datetime | None = None,
) -> int:
    """Delete expired Event rows and their MinIO raw/annotated snapshots."""
    days = settings.RETENTION_DAYS if retention_days is None else retention_days
    current_time = now or datetime.now(timezone.utc)
    cutoff = current_time - timedelta(days=days)
    store = storage or storage_service

    expired = list(db.scalars(select(Event).where(Event.detected_at < cutoff)))
    if not expired:
        return 0

    deleted_objects = 0
    for ev in expired:
        for key in (ev.snapshot_key, ev.annotated_key):
            if not key:
                continue
            try:
                store.delete_object(key)
                deleted_objects += 1
            except Exception as exc:
                logger.warning("Failed deleting MinIO object %s during retention cleanup: %s", key, exc)
        db.delete(ev)

    log_activity(
        db,
        action_type="retention.cleanup",
        message=f"Retention cleanup removed {len(expired)} expired event(s) and {deleted_objects} snapshot object(s)",
        meta={
            "deleted_events": len(expired),
            "deleted_objects": deleted_objects,
            "retention_days": days,
            "cutoff": cutoff.isoformat(),
        },
    )
    db.commit()
    return len(expired)


async def run_retention_scheduler(interval_seconds: float = 3600.0) -> None:
    """Periodically run snapshot and event retention cleanup in the background."""
    while True:
        try:
            with SessionLocal() as db:
                cleanup_expired_events(db)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Retention cleanup skipped/failed: %s", exc)
        await asyncio.sleep(interval_seconds)
