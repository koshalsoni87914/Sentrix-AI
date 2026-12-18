from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
import logging
from threading import Lock, Thread
import time
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.crypto import decrypt_rtsp_url
from app.core.database import SessionLocal
from app.core.metrics import CAMERA_FPS, CAMERA_STREAM_STATUS, INFERENCE_LATENCY_SECONDS
from app.models.camera import Camera
from app.models.zone import Zone
from app.services.activity import log_activity
from app.services.alerts import record_intrusion_event
from app.services.storage import StorageService, encode_jpeg, storage_service
from app.workers.stream_worker import StreamWorker
from app.workers.tracker import PersonTracker
from app.workers.zone_engine import IntrusionEvent, ZoneConfig, ZoneEngine
from app.ws.hub import CameraStreamHub, camera_stream_hub

logger = logging.getLogger(__name__)


@dataclass
class _WorkerHandle:
    worker: StreamWorker
    thread: Thread


@dataclass
class CameraRuntimeHealth:
    fps: float = 0.0
    last_frame_at: datetime | None = None


class CameraManager:
    """Lifecycle manager running one StreamWorker per enabled camera."""

    def __init__(
        self,
        session_factory: sessionmaker[Session] | Callable[[], Session] = SessionLocal,
        tracker_factory: Callable[[float], Any] | None = None,
        storage: StorageService | None = None,
        stream_hub: CameraStreamHub | None = None,
        loop_files: bool = False,
    ) -> None:
        self.session_factory = session_factory
        self.tracker_factory = tracker_factory or (
            lambda conf: PersonTracker(confidence_threshold=conf)
        )
        self.storage = storage or storage_service
        self.stream_hub = stream_hub or camera_stream_hub
        self.loop_files = loop_files
        self._handles: dict[UUID, _WorkerHandle] = {}
        self._health: dict[UUID, CameraRuntimeHealth] = {}
        self._lock = Lock()
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def active_camera_ids(self) -> list[UUID]:
        with self._lock:
            return list(self._handles.keys())

    def get_camera_health(self, camera_id: UUID) -> CameraRuntimeHealth:
        """Return live measured FPS and last frame timestamp for a camera."""
        with self._lock:
            health = self._health.get(camera_id)
            if health is None:
                return CameraRuntimeHealth()
            return CameraRuntimeHealth(fps=health.fps, last_frame_at=health.last_frame_at)

    def start_all(self) -> None:
        """Load all enabled cameras from DB and start a StreamWorker for each."""
        self._running = True
        try:
            with self.session_factory() as db:
                cameras = list(db.scalars(select(Camera).where(Camera.is_enabled.is_(True))))
        except Exception as exc:
            logger.warning("Skipping initial camera worker startup (DB unavailable): %s", exc)
            return

        for camera in cameras:
            self.start_camera(camera.id)

    def stop_all(self) -> None:
        """Stop all active camera stream workers."""
        self._running = False
        with self._lock:
            handles = list(self._handles.values())
            self._handles.clear()

        for handle in handles:
            handle.worker.stop()
        for handle in handles:
            handle.thread.join(timeout=2.0)

    def stop_camera(self, camera_id: UUID) -> None:
        """Stop the StreamWorker for a specific camera if running."""
        with self._lock:
            handle = self._handles.pop(camera_id, None)
            if camera_id in self._health:
                self._health[camera_id].fps = 0.0
        if handle is not None:
            handle.worker.stop()
            handle.thread.join(timeout=2.0)

    def sync_camera(self, camera_id: UUID) -> None:
        """Restart or stop a camera worker according to current DB state."""
        if not self._running:
            return
        self.stop_camera(camera_id)
        self.start_camera(camera_id)

    def _update_camera_status(self, camera_id: UUID, new_status: str, seen_at: datetime | None = None) -> None:
        try:
            with self.session_factory() as db:
                camera = db.get(Camera, camera_id)
                if camera is None:
                    return
                previous = camera.status
                camera.status = new_status
                if seen_at is not None:
                    camera.last_seen_at = seen_at
                if previous != new_status:
                    log_activity(
                        db,
                        action_type=f"camera.{new_status}",
                        message=f"Camera '{camera.name}' status changed from {previous} to {new_status}",
                        meta={"camera_id": str(camera.id), "previous": previous, "status": new_status},
                    )
                db.commit()
        except Exception as exc:
            logger.warning("Failed updating status for camera %s: %s", camera_id, exc)

    def start_camera(self, camera_id: UUID) -> bool:
        """Start a StreamWorker thread for the given enabled camera."""
        with self.session_factory() as db:
            camera = db.get(Camera, camera_id)
            if camera is None or not camera.is_enabled:
                return False
            zones = list(
                db.scalars(
                    select(Zone).where(Zone.camera_id == camera.id, Zone.is_enabled.is_(True))
                )
            )
            cam_name = camera.name
            source = decrypt_rtsp_url(camera.rtsp_url)
            conf = camera.confidence_threshold
            fps = float(camera.inference_fps)
            zone_configs = [
                ZoneConfig(
                    id=str(z.id),
                    name=z.name,
                    polygon=z.polygon,
                    severity=z.severity.value,
                    schedule=z.schedule,
                    dwell_seconds=float(z.dwell_seconds),
                    is_enabled=z.is_enabled,
                )
                for z in zones
            ]

        self.stop_camera(camera_id)

        tracker = self.tracker_factory(conf)
        engine = ZoneEngine(
            zones=zone_configs,
            cooldown_seconds=float(settings.DEFAULT_COOLDOWN_SECONDS),
        )
        worker = StreamWorker(
            source=source,
            tracker=tracker,
            zone_engine=engine,
            inference_fps=fps,
            loop=self.loop_files,
        )

        # Wrap process_frame to record per-frame inference latency in Prometheus
        original_process_frame = worker.process_frame
        cam_id_str = str(camera_id)

        def timed_process_frame(frame, timestamp=None):
            t0 = time.perf_counter()
            try:
                return original_process_frame(frame, timestamp=timestamp)
            finally:
                INFERENCE_LATENCY_SECONDS.labels(
                    camera_id=cam_id_str,
                    camera_name=cam_name,
                ).observe(time.perf_counter() - t0)

        worker.process_frame = timed_process_frame  # type: ignore[method-assign]

        last_heartbeat = 0.0
        last_frame_mono: float | None = None
        last_stream_sent = 0.0
        smoothed_fps = 0.0

        def handle_frame(annotated, _tracks, _events) -> bool:
            nonlocal last_heartbeat, last_frame_mono, last_stream_sent, smoothed_fps
            now_mono = time.monotonic()
            now_utc = datetime.now(timezone.utc)

            if last_frame_mono is not None:
                dt = max(now_mono - last_frame_mono, 1e-4)
                inst_fps = 1.0 / dt
                smoothed_fps = inst_fps if smoothed_fps == 0.0 else (0.7 * smoothed_fps + 0.3 * inst_fps)
            else:
                smoothed_fps = fps
            last_frame_mono = now_mono

            with self._lock:
                self._health[camera_id] = CameraRuntimeHealth(
                    fps=round(smoothed_fps, 2),
                    last_frame_at=now_utc,
                )

            CAMERA_FPS.labels(camera_id=cam_id_str, camera_name=cam_name).set(round(smoothed_fps, 2))
            CAMERA_STREAM_STATUS.labels(camera_id=cam_id_str, camera_name=cam_name).set(1)

            if now_mono - last_heartbeat >= 5.0:
                last_heartbeat = now_mono
                self._update_camera_status(camera_id, "online", now_utc)

            # Only JPEG-encode and push frames when at least one WebSocket client is subscribed
            if self.stream_hub.has_subscribers(camera_id):
                min_stream_interval = 1.0 / max(1.0, float(settings.LIVE_STREAM_FPS))
                if (now_mono - last_stream_sent) >= min_stream_interval:
                    last_stream_sent = now_mono
                    try:
                        jpeg_bytes = encode_jpeg(annotated, quality=settings.LIVE_JPEG_QUALITY)
                        self.stream_hub.publish_frame_threadsafe(camera_id, jpeg_bytes)
                    except Exception as exc:
                        logger.warning("Failed encoding live frame for camera %s: %s", camera_id, exc)

            return True

        def handle_event(event: IntrusionEvent, raw_frame, annotated_frame) -> None:
            try:
                with self.session_factory() as db:
                    record_intrusion_event(
                        db,
                        camera_id=camera_id,
                        camera_name=cam_name,
                        intrusion=event,
                        raw_frame=raw_frame,
                        annotated_frame=annotated_frame,
                        storage=self.storage,
                    )
            except Exception as exc:
                logger.exception("Failed to persist intrusion event for camera %s: %s", camera_id, exc)

        def _runner() -> None:
            try:
                worker.run(on_event=handle_event, on_frame=handle_frame)
            except Exception as exc:
                logger.exception("StreamWorker crashed for camera %s: %s", camera_id, exc)
            finally:
                with self._lock:
                    if camera_id in self._health:
                        self._health[camera_id].fps = 0.0
                CAMERA_FPS.labels(camera_id=cam_id_str, camera_name=cam_name).set(0.0)
                CAMERA_STREAM_STATUS.labels(camera_id=cam_id_str, camera_name=cam_name).set(0)
                self._update_camera_status(camera_id, "offline")

        thread = Thread(target=_runner, name=f"camera-worker-{camera_id}", daemon=True)
        with self._lock:
            self._handles[camera_id] = _WorkerHandle(worker=worker, thread=thread)
        thread.start()
        return True


camera_manager = CameraManager()
