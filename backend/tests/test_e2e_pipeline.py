import asyncio
from collections.abc import Generator
import csv
from datetime import timedelta
import io
from pathlib import Path
import time

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.database import Base, get_db
from app.core.demo_setup import generate_sample_video, setup_demo_database
from app.core.rate_limit import login_rate_limiter
from app.core.security import hash_password
from app.main import app
from app.models import Camera, Event, User, UserRole, Zone
from app.services import alerts as alerts_service
from app.services import notifier as notifier_service
from app.services.event_bus import event_bus
from app.services.storage import StorageService
from app.workers.camera_manager import CameraManager
from app.workers.tracker import TrackedPerson


class InMemoryMinio:
    def __init__(self) -> None:
        self.buckets: set[str] = set()
        self.objects: dict[tuple[str, str], bytes] = {}

    def bucket_exists(self, bucket_name: str) -> bool:
        return bucket_name in self.buckets

    def make_bucket(self, bucket_name: str) -> None:
        self.buckets.add(bucket_name)

    def put_object(self, bucket_name: str, object_name: str, data, length: int, content_type: str = "image/jpeg") -> None:
        self.objects[(bucket_name, object_name)] = data.read(length)

    def presigned_get_object(self, bucket_name: str, object_name: str, expires: timedelta) -> str:
        return f"https://minio.local/{bucket_name}/{object_name}"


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


def _login(client: TestClient, email: str, password: str) -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def test_e2e_sample_video_to_alert_ws_notification_ack_log_and_csv(
    client: TestClient,
    db_factory,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Seed initial Admin user and verify demo setup helper
    with db_factory() as db:
        db.add(
            User(
                email="admin@sentrix.ai",
                password_hash=hash_password("AdminPass123!"),
                role=UserRole.ADMIN,
                is_active=True,
            )
        )
        db.commit()

    admin_token = _login(client, "admin@sentrix.ai", "AdminPass123!")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # Verify CORS header configured for frontend origin
    cors_resp = client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert cors_resp.status_code == 200
    assert cors_resp.headers.get("access-control-allow-origin") == "http://localhost:5173"

    # Admin creates Security Operator & Viewer users
    op_create = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={"email": "op@sentrix.ai", "password": "OperatorPass123!", "role": "security_operator"},
    )
    assert op_create.status_code == 201
    viewer_create = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={"email": "viewer@sentrix.ai", "password": "ViewerPass123!", "role": "viewer"},
    )
    assert viewer_create.status_code == 201

    op_token = _login(client, "op@sentrix.ai", "OperatorPass123!")
    viewer_token = _login(client, "viewer@sentrix.ai", "ViewerPass123!")
    op_headers = {"Authorization": f"Bearer {op_token}"}
    viewer_headers = {"Authorization": f"Bearer {viewer_token}"}

    # Configure notification settings (Telegram + Email)
    notif_resp = client.put(
        "/api/v1/settings/notifications",
        headers=admin_headers,
        json={
            "settings": [
                {"channel": "telegram", "target": "-100123", "is_enabled": True, "min_severity": "medium"},
                {"channel": "email", "target": "soc@sentrix.ai", "is_enabled": True, "min_severity": "high"},
            ]
        },
    )
    assert notif_resp.status_code == 200

    # Generate synthetic sample video and register Camera + Zone via API
    video_path = generate_sample_video(tmp_path / "e2e_demo.avi", width=320, height=240, fps=5, frames=15)
    cam_resp = client.post(
        "/api/v1/cameras",
        headers=admin_headers,
        json={"name": "E2E Gate", "rtsp_url": str(video_path), "inference_fps": 5},
    )
    assert cam_resp.status_code == 201
    cam_id = cam_resp.json()["id"]

    zone_resp = client.post(
        "/api/v1/zones",
        headers=admin_headers,
        json={
            "camera_id": cam_id,
            "name": "E2E Restricted Bay",
            "polygon": [[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8]],
            "severity": "high",
            "schedule": {"mode": "24/7"},
            "dwell_seconds": 1,
            "is_enabled": True,
        },
    )
    assert zone_resp.status_code == 201
    zone_id = zone_resp.json()["id"]

    # Mock MinIO, Telegram, SMTP, and SessionLocal for background alert dispatcher
    fake_storage = StorageService(client=InMemoryMinio(), bucket="sentrix-e2e")
    monkeypatch.setattr(alerts_service, "SessionLocal", db_factory)
    monkeypatch.setattr(settings, "TELEGRAM_BOT_TOKEN", "12345:e2e-token")
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.e2e.local")
    monkeypatch.setattr(settings, "SMTP_USER", "alerts@sentrix.ai")

    tg_sent: list[str] = []
    email_sent: list[str] = []

    def mock_tg(request: httpx.Request) -> httpx.Response:
        tg_sent.append(str(request.url))
        return httpx.Response(200, json={"ok": True})

    real_async_client = httpx.AsyncClient

    def patched_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(mock_tg)
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr("app.services.notifier.httpx.AsyncClient", patched_client)

    async def mock_smtp(msg, **_kwargs):
        email_sent.append(msg["To"])

    monkeypatch.setattr(notifier_service.notifier_service, "_smtp_sender", mock_smtp)
    monkeypatch.setattr(notifier_service.notifier_service, "base_delay", 0.0)

    class DeterministicTracker:
        def track(self, _frame):
            return [TrackedPerson(track_id=88, bbox=(120.0, 60.0, 180.0, 160.0), confidence=0.94)]

    manager = CameraManager(
        session_factory=db_factory,
        tracker_factory=lambda _conf: DeterministicTracker(),
        storage=fake_storage,
    )

    # Connect authenticated WebSocket for live alert delivery, then run sample video worker
    with client.websocket_connect(f"/ws/alerts?token={viewer_token}") as ws:
        manager.start_camera(Camera(id=cam_id).id if False else __import__("uuid").UUID(cam_id))
        ws_msg = ws.receive_json()
        assert ws_msg["type"] == "intrusion.alert"
        assert ws_msg["event"]["camera_id"] == cam_id
        assert ws_msg["event"]["zone_id"] == zone_id
        assert ws_msg["event"]["track_id"] == 88
        event_id = ws_msg["event"]["id"]

        # Wait briefly for async Telegram & SMTP tasks triggered by dispatcher
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and (not tg_sent or not email_sent):
            time.sleep(0.05)

    manager.stop_all()

    assert len(tg_sent) == 1
    assert email_sent == ["soc@sentrix.ai"]

    # Verify snapshot images were saved in MinIO
    with db_factory() as db:
        ev_row = db.get(Event, __import__("uuid").UUID(event_id))
        assert ev_row is not None
        assert ev_row.snapshot_key is not None
        assert ev_row.annotated_key is not None
        assert ("sentrix-e2e", ev_row.snapshot_key) in fake_storage.client.objects
        assert ("sentrix-e2e", ev_row.annotated_key) in fake_storage.client.objects

    # Viewer cannot acknowledge events or create cameras/zones
    assert client.patch(f"/api/v1/events/{event_id}", headers=viewer_headers, json={"status": "acknowledged"}).status_code == 403
    assert client.post("/api/v1/cameras", headers=viewer_headers, json={"name": "No", "rtsp_url": "x"}).status_code == 403

    # Security Operator acknowledges event with notes and exports CSV
    ack_resp = client.patch(
        f"/api/v1/events/{event_id}",
        headers=op_headers,
        json={"status": "acknowledged", "notes": "Verified on E2E run"},
    )
    assert ack_resp.status_code == 200
    assert ack_resp.json()["status"] == "acknowledged"

    csv_resp = client.get(f"/api/v1/events/export.csv?camera_id={cam_id}&status=acknowledged", headers=op_headers)
    assert csv_resp.status_code == 200
    rows = list(csv.DictReader(io.StringIO(csv_resp.text)))
    assert len(rows) == 1
    assert rows[0]["id"] == event_id
    assert rows[0]["notes"] == "Verified on E2E run"

    # Activity logs capture intrusion, notifications, acknowledgement, and CSV export
    logs_resp = client.get("/api/v1/logs?page_size=50", headers=viewer_headers)
    assert logs_resp.status_code == 200
    log_types = {item["type"] for item in logs_resp.json()["items"]}
    assert {
        "intrusion.detected",
        "notification.sent",
        "event.updated",
        "events.exported",
    }.issubset(log_types)


def test_demo_setup_seeds_users_camera_and_zone(db_factory) -> None:
    with db_factory() as db:
        summary = setup_demo_database(db)
        assert "admin" in summary
        assert "camera" in summary
        assert "zone" in summary
        assert db.scalar(select(Zone)) is not None
