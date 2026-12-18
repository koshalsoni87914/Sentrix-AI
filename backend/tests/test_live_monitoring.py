from collections.abc import Generator
from pathlib import Path
import time

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.websockets import WebSocketDisconnect

from app.core.config import settings
from app.core.crypto import encrypt_rtsp_url
from app.core.database import Base, get_db
from app.core.rate_limit import login_rate_limiter
from app.core.security import hash_password
from app.main import app
from app.models import Camera, Severity, User, UserRole, Zone
from app.workers.camera_manager import CameraManager
from app.workers.tracker import TrackedPerson
from app.ws.hub import camera_stream_hub


@pytest.fixture()
def db_factory():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)
    yield TestingSessionLocal
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def db_session(db_factory) -> Generator[Session, None, None]:
    session = db_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db_factory) -> Generator[TestClient, None, None]:
    def override_get_db() -> Generator[Session, None, None]:
        session = db_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    login_rate_limiter.reset()
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    login_rate_limiter.reset()


def _create_user_and_token(client: TestClient, db: Session, email: str, role: UserRole) -> str:
    user = User(
        email=email,
        password_hash=hash_password("Pass12345!"),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": "Pass12345!"})
    assert resp.status_code == 200
    return resp.json()["access_token"]


def _make_sample_video(path: Path, frames: int = 12, fps: float = 10.0) -> str:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, (320, 240))
    assert writer.isOpened()
    for _ in range(frames):
        writer.write(np.zeros((240, 320, 3), dtype=np.uint8))
    writer.release()
    return str(path)


def test_camera_ws_auth_and_role_enforcement(client: TestClient, db_session: Session) -> None:
    viewer_token = _create_user_and_token(client, db_session, "viewer@sentrix.ai", UserRole.VIEWER)
    op_token = _create_user_and_token(client, db_session, "op@sentrix.ai", UserRole.SECURITY_OPERATOR)
    admin_token = _create_user_and_token(client, db_session, "admin@sentrix.ai", UserRole.ADMIN)

    cam = Camera(name="Live Cam", rtsp_url=encrypt_rtsp_url("demo.avi"))
    db_session.add(cam)
    db_session.commit()

    # Unauthenticated rejected
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/ws/camera/{cam.id}"):
            pass

    # Viewer rejected (role-checked)
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/ws/camera/{cam.id}?token={viewer_token}"):
            pass

    # Operator & Admin accepted
    with client.websocket_connect(f"/ws/camera/{cam.id}?token={op_token}"):
        assert camera_stream_hub.has_subscribers(cam.id) is True
    assert camera_stream_hub.has_subscribers(cam.id) is False

    with client.websocket_connect(
        f"/ws/camera/{cam.id}",
        headers={"Authorization": f"Bearer {admin_token}"},
    ):
        assert camera_stream_hub.has_subscribers(cam.id) is True
    assert camera_stream_hub.has_subscribers(cam.id) is False


def test_camera_streaming_only_encodes_with_subscribers_and_exposes_health(
    client: TestClient,
    db_factory,
    db_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    op_token = _create_user_and_token(client, db_session, "op@sentrix.ai", UserRole.SECURITY_OPERATOR)
    video_path = _make_sample_video(tmp_path / "live_sample.avi", frames=30, fps=10.0)

    cam = Camera(
        name="Entrance Live",
        rtsp_url=encrypt_rtsp_url(video_path),
        is_enabled=True,
        inference_fps=10,
    )
    db_session.add(cam)
    db_session.flush()
    db_session.add(
        Zone(
            camera_id=cam.id,
            name="Doorway",
            polygon=[[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8]],
            severity=Severity.MEDIUM,
            dwell_seconds=5,
            is_enabled=True,
        )
    )
    db_session.commit()

    encode_calls = {"count": 0}
    from app.services import storage as storage_mod

    real_encode = storage_mod.encode_jpeg

    def spy_encode(frame, quality: int = 90) -> bytes:
        encode_calls["count"] += 1
        return real_encode(frame, quality=quality)

    monkeypatch.setattr("app.workers.camera_manager.encode_jpeg", spy_encode)
    monkeypatch.setattr(settings, "LIVE_STREAM_FPS", 8.0)
    monkeypatch.setattr(settings, "LIVE_JPEG_QUALITY", 75)

    class StubTracker:
        def track(self, _frame):
            time.sleep(0.05)
            return [TrackedPerson(track_id=4, bbox=(100.0, 50.0, 170.0, 180.0), confidence=0.9)]

    # 1. Without subscribers, CameraManager processes sample video with 0 JPEG encodes
    mgr_no_subs = CameraManager(
        session_factory=db_factory,
        tracker_factory=lambda _conf: StubTracker(),
        stream_hub=camera_stream_hub,
    )
    mgr_no_subs.start_camera(cam.id)
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if mgr_no_subs.get_camera_health(cam.id).last_frame_at is not None:
            break
        time.sleep(0.05)
    time.sleep(0.15)
    mgr_no_subs.stop_all()
    assert encode_calls["count"] == 0

    # 2. With an active WS subscriber, annotated JPEG frames are encoded, throttled, and received
    from app.api import cameras as cameras_api
    from app.workers import camera_manager as cm_mod

    monkeypatch.setattr(cm_mod, "camera_manager", mgr_no_subs)
    monkeypatch.setattr(cameras_api, "camera_manager", mgr_no_subs)

    with client.websocket_connect(f"/ws/camera/{cam.id}?token={op_token}") as ws:
        # Check health endpoint reports subscriber while connected
        health_before = client.get(
            f"/api/v1/cameras/{cam.id}/health",
            headers={"Authorization": f"Bearer {op_token}"},
        )
        assert health_before.status_code == 200
        assert health_before.json()["subscribers"] == 1

        mgr_no_subs.start_camera(cam.id)
        frame_bytes = ws.receive_bytes()
        assert frame_bytes[:2] == b"\xff\xd8"
        assert frame_bytes[-2:] == b"\xff\xd9"
        assert encode_calls["count"] >= 1

        health_live = client.get(
            f"/api/v1/cameras/{cam.id}/health",
            headers={"Authorization": f"Bearer {op_token}"},
        )
        assert health_live.status_code == 200
        payload = health_live.json()
        assert payload["status"] == "online"
        assert payload["fps"] > 0
        assert payload["last_frame_at"] is not None

        mgr_no_subs.stop_all()

    health_after = client.get(
        f"/api/v1/cameras/{cam.id}/health",
        headers={"Authorization": f"Bearer {op_token}"},
    )
    assert health_after.status_code == 200
    assert health_after.json()["status"] == "offline"
    assert health_after.json()["fps"] == 0.0
