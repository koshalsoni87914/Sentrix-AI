from collections.abc import Generator
from pathlib import Path
from uuid import UUID

import cv2
from fastapi import HTTPException, Response
import numpy as np
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
import uvicorn

from app.api import cameras as cameras_api
from app.api import events as events_api
from app.api import zones as zones_api
from app.core import database as db_mod
from app.core.config import ROOT_DIR, settings
from app.core.crypto import encrypt_rtsp_url
from app.core.database import Base, get_db
from app.core.demo_setup import generate_sample_video, generate_sample_zones_json, setup_demo_database
from app.models.camera import Camera
from app.services import alerts as alerts_mod
from app.services import retention as retention_mod
from app.services import storage as storage_mod
from app.services.storage import StorageService
from app.workers import camera_manager as cm_mod
from app.workers.camera_manager import CameraManager
from app.workers.tracker import TrackedPerson
from app.ws.hub import camera_stream_hub


class MotionPersonTracker:
    """Lightweight OpenCV foreground-contour tracker for CPU-only/local demos."""

    def __init__(self, min_area: int = 450) -> None:
        self.min_area = min_area

    def track(self, frame: np.ndarray) -> list[TrackedPerson]:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        # Ignore top overlay header strip
        gray[:45, :] = 0
        _, mask = cv2.threshold(gray, 75, 255, cv2.THRESH_BINARY)
        kernel = np.ones((7, 7), dtype=np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        tracks: list[TrackedPerson] = []
        valid = [c for c in contours if cv2.contourArea(c) >= self.min_area]
        valid.sort(key=cv2.contourArea, reverse=True)

        for idx, cnt in enumerate(valid[:3], start=1):
            x, y, w, h = cv2.boundingRect(cnt)
            tracks.append(
                TrackedPerson(
                    track_id=idx,
                    bbox=(float(x), float(y), float(x + w), float(y + h)),
                    confidence=0.94,
                )
            )
        return tracks


class LocalStorageService(StorageService):
    """Disk-backed StorageService substitute for running local demos without MinIO."""

    def __init__(self, root_dir: Path) -> None:
        super().__init__(client=None, bucket="local-demo")
        self.root_dir = root_dir
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def ensure_bucket(self) -> None:
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def upload_bytes(
        self,
        object_key: str,
        data: bytes,
        content_type: str = "image/jpeg",
    ) -> str:
        target = (self.root_dir / object_key).resolve()
        if not str(target).startswith(str(self.root_dir.resolve())):
            raise ValueError("Invalid object key path")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return object_key

    def get_presigned_url(self, object_key: str, expires_seconds: int = 3600) -> str:
        return f"/api/v1/demo-snapshots/{object_key}"

    def delete_object(self, object_key: str) -> None:
        target = (self.root_dir / object_key).resolve()
        if target.exists():
            target.unlink()


def configure_local_demo(
    *,
    db_path: Path | None = None,
    storage_dir: Path | None = None,
    cooldown_seconds: int = 12,
) -> tuple[sessionmaker[Session], LocalStorageService, CameraManager]:
    """Configure FastAPI app with SQLite, local snapshot storage, and looping demo video."""
    from app import main as main_mod

    sample_video = ROOT_DIR / "sample_videos" / "demo.avi"
    if not sample_video.exists():
        generate_sample_video(sample_video)
    sample_zones = ROOT_DIR / "sample_videos" / "zones.json"
    if not sample_zones.exists():
        generate_sample_zones_json(sample_zones)

    target_db = db_path or (ROOT_DIR / "backend" / "sentrix_demo.db")
    target_storage = storage_dir or (ROOT_DIR / "backend" / ".demo_storage")
    target_db.parent.mkdir(parents=True, exist_ok=True)

    engine = create_engine(
        f"sqlite:///{target_db.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    DemoSessionLocal = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )
    Base.metadata.create_all(bind=engine)

    with DemoSessionLocal() as db:
        setup_demo_database(db)
        cam = db.scalar(select(Camera).where(Camera.name == settings.SAMPLE_CAMERA_NAME))
        if cam is not None:
            cam.rtsp_url = encrypt_rtsp_url(str(sample_video))
            cam.is_enabled = True
            db.commit()

    local_store = LocalStorageService(target_storage)
    demo_manager = CameraManager(
        session_factory=DemoSessionLocal,
        tracker_factory=lambda _conf: MotionPersonTracker(),
        storage=local_store,
        stream_hub=camera_stream_hub,
        loop_files=True,
    )

    def override_get_db() -> Generator[Session, None, None]:
        session = DemoSessionLocal()
        try:
            yield session
        finally:
            session.close()

    settings.ENABLE_STREAM_WORKERS = True
    settings.DEFAULT_COOLDOWN_SECONDS = cooldown_seconds

    main_mod.app.dependency_overrides[get_db] = override_get_db
    db_mod.SessionLocal = DemoSessionLocal
    alerts_mod.SessionLocal = DemoSessionLocal
    retention_mod.SessionLocal = DemoSessionLocal
    storage_mod.storage_service = local_store
    events_api.storage_service = local_store
    cm_mod.camera_manager = demo_manager
    cameras_api.camera_manager = demo_manager
    zones_api.camera_manager = demo_manager
    main_mod.camera_manager = demo_manager

    route_paths = {getattr(r, "path", "") for r in main_mod.app.routes}
    if "/api/v1/demo-snapshots/{object_key:path}" not in route_paths:
        @main_mod.app.get("/api/v1/demo-snapshots/{object_key:path}", tags=["demo"])
        def get_demo_snapshot(object_key: str) -> Response:
            target = (local_store.root_dir / object_key).resolve()
            if not str(target).startswith(str(local_store.root_dir.resolve())) or not target.is_file():
                raise HTTPException(status_code=404, detail="Snapshot not found")
            return Response(content=target.read_bytes(), media_type="image/jpeg")

    return DemoSessionLocal, local_store, demo_manager


def main() -> None:
    """Start the Sentrix AI local demo backend server."""
    from app import main as main_mod

    configure_local_demo()
    print("Sentrix AI Local Demo Backend ready:")
    print(f"  Admin login:    {settings.ADMIN_EMAIL} / {settings.ADMIN_PASSWORD}")
    print("  Operator login: operator@sentrix.ai / DemoPass123!")
    print("  Viewer login:   viewer@sentrix.ai / DemoPass123!")
    print("  API Docs:       http://127.0.0.1:8000/docs")
    print("  Frontend UI:    http://localhost:5173 (run `npm run dev` in frontend/)")
    uvicorn.run(main_mod.app, host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
