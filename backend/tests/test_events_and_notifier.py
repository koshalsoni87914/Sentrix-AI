import asyncio
from collections.abc import Generator
import csv
from datetime import datetime, timedelta, timezone
import io
from pathlib import Path
import time

import cv2
import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.websockets import WebSocketDisconnect

from app.core.config import settings
from app.core.crypto import encrypt_rtsp_url
from app.core.database import Base, get_db
from app.core.rate_limit import login_rate_limiter
from app.core.security import hash_password
from app.main import app
from app.models import (
    ActivityLog,
    Camera,
    Event,
    EventStatus,
    NotificationChannel,
    NotificationSetting,
    Severity,
    User,
    UserRole,
    Zone,
)
from app.services.alerts import record_intrusion_event
from app.services.notifier import AlertPayload, NotifierService
from app.services.storage import StorageService
from app.workers.camera_manager import CameraManager
from app.workers.tracker import TrackedPerson
from app.workers.zone_engine import IntrusionEvent
from app.ws.hub import ws_hub


class FakeMinioClient:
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
        return f"https://minio.local/{bucket_name}/{object_name}?exp={int(expires.total_seconds())}"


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
def client(db_session: Session) -> Generator[TestClient, None, None]:
    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    login_rate_limiter.reset()
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    login_rate_limiter.reset()


def _create_user_and_token(client: TestClient, db: Session, email: str, role: UserRole) -> tuple[User, str]:
    user = User(
        email=email,
        password_hash=hash_password("Pass12345!"),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": "Pass12345!"})
    assert resp.status_code == 200
    return user, resp.json()["access_token"]


def test_storage_service_uploads_snapshots_and_generates_presigned_urls() -> None:
    fake_minio = FakeMinioClient()
    storage = StorageService(client=fake_minio, bucket="test-bucket")

    raw = np.zeros((60, 80, 3), dtype=np.uint8)
    annotated = np.ones((60, 80, 3), dtype=np.uint8) * 255
    raw_key, ann_key = storage.upload_snapshots(
        camera_id="cam-1",
        event_id="evt-1",
        raw_frame=raw,
        annotated_frame=annotated,
    )

    assert raw_key == "events/cam-1/evt-1/raw.jpg"
    assert ann_key == "events/cam-1/evt-1/annotated.jpg"
    assert ("test-bucket", raw_key) in fake_minio.objects
    assert ("test-bucket", ann_key) in fake_minio.objects
    assert fake_minio.objects[("test-bucket", raw_key)][:2] == b"\xff\xd8"
    assert storage.get_presigned_url(ann_key).startswith("https://minio.local/test-bucket/")


def test_events_filters_pagination_state_changes_csv_and_logs(
    client: TestClient, db_session: Session
) -> None:
    _, admin_token = _create_user_and_token(client, db_session, "admin@sentrix.ai", UserRole.ADMIN)
    op_user, op_token = _create_user_and_token(client, db_session, "op@sentrix.ai", UserRole.SECURITY_OPERATOR)
    _, viewer_token = _create_user_and_token(client, db_session, "viewer@sentrix.ai", UserRole.VIEWER)

    op_headers = {"Authorization": f"Bearer {op_token}"}
    viewer_headers = {"Authorization": f"Bearer {viewer_token}"}

    cam1 = Camera(name="Cam 1", rtsp_url=encrypt_rtsp_url("demo1.mp4"))
    cam2 = Camera(name="Cam 2", rtsp_url=encrypt_rtsp_url("demo2.mp4"))
    db_session.add_all([cam1, cam2])
    db_session.flush()

    zone1 = Zone(
        camera_id=cam1.id,
        name="Zone A",
        polygon=[[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]],
        severity=Severity.HIGH,
    )
    zone2 = Zone(
        camera_id=cam2.id,
        name="Zone B",
        polygon=[[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]],
        severity=Severity.LOW,
    )
    db_session.add_all([zone1, zone2])
    db_session.flush()

    now = datetime.now(timezone.utc)
    fake_storage = StorageService(client=FakeMinioClient(), bucket="sentrix")
    frame = np.zeros((64, 64, 3), dtype=np.uint8)

    ev1, _ = record_intrusion_event(
        db_session,
        camera_id=cam1.id,
        camera_name=cam1.name,
        intrusion=IntrusionEvent(
            zone_id=str(zone1.id),
            zone_name=zone1.name,
            track_id=10,
            confidence=0.91,
            severity="high",
            detected_at=now - timedelta(hours=2),
            bbox=(10.0, 10.0, 40.0, 50.0),
            dwell_seconds=3.0,
        ),
        raw_frame=frame,
        annotated_frame=frame,
        storage=fake_storage,
        publish_to_bus=False,
    )
    ev2, _ = record_intrusion_event(
        db_session,
        camera_id=cam2.id,
        camera_name=cam2.name,
        intrusion=IntrusionEvent(
            zone_id=str(zone2.id),
            zone_name=zone2.name,
            track_id=20,
            confidence=0.75,
            severity="low",
            detected_at=now - timedelta(minutes=10),
            bbox=(10.0, 10.0, 40.0, 50.0),
            dwell_seconds=2.5,
        ),
        raw_frame=frame,
        annotated_frame=frame,
        storage=fake_storage,
        publish_to_bus=False,
    )
    assert ev1.snapshot_key is not None
    assert ev2.annotated_key is not None

    # List with filters & pagination
    all_resp = client.get("/api/v1/events?page=1&page_size=1", headers=viewer_headers)
    assert all_resp.status_code == 200
    assert all_resp.json()["total"] == 2
    assert len(all_resp.json()["items"]) == 1

    filtered = client.get(
        f"/api/v1/events?camera_id={cam1.id}&severity=high&status=new",
        headers=viewer_headers,
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["id"] == str(ev1.id)

    start_iso = (now - timedelta(minutes=30)).isoformat().replace("+00:00", "Z")
    recent = client.get(f"/api/v1/events?start_date={start_iso}", headers=viewer_headers)
    assert recent.status_code == 200
    assert recent.json()["total"] == 1
    assert recent.json()["items"][0]["id"] == str(ev2.id)

    # Viewer cannot mutate event status
    assert (
        client.patch(
            f"/api/v1/events/{ev1.id}",
            headers=viewer_headers,
            json={"status": "acknowledged"},
        ).status_code
        == 403
    )

    # Security Operator can acknowledge, mark false_positive, resolve, and add notes
    ack = client.patch(
        f"/api/v1/events/{ev1.id}",
        headers=op_headers,
        json={"status": "acknowledged", "notes": "Guard dispatched"},
    )
    assert ack.status_code == 200
    assert ack.json()["status"] == "acknowledged"
    assert ack.json()["acknowledged_by"] == str(op_user.id)
    assert ack.json()["notes"] == "Guard dispatched"

    fp = client.patch(
        f"/api/v1/events/{ev2.id}",
        headers=op_headers,
        json={"status": "false_positive", "notes": "Shadow"},
    )
    assert fp.status_code == 200
    assert fp.json()["status"] == "false_positive"

    # CSV export
    csv_resp = client.get(
        f"/api/v1/events/export.csv?camera_id={cam1.id}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    rows = list(csv.DictReader(io.StringIO(csv_resp.text)))
    assert len(rows) == 1
    assert rows[0]["id"] == str(ev1.id)
    assert rows[0]["status"] == "acknowledged"

    # Activity logs endpoint with filters
    logs_resp = client.get("/api/v1/logs?type=event.updated", headers=viewer_headers)
    assert logs_resp.status_code == 200
    assert logs_resp.json()["total"] == 2

    search_resp = client.get("/api/v1/logs?search=Zone%20A", headers=viewer_headers)
    assert search_resp.status_code == 200
    assert search_resp.json()["total"] >= 1


def test_websocket_alerts_auth_and_broadcast(client: TestClient, db_session: Session) -> None:
    _, viewer_token = _create_user_and_token(client, db_session, "wsviewer@sentrix.ai", UserRole.VIEWER)

    # Unauthenticated WS rejected
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/alerts"):
            pass

    # Authenticated WS receives broadcasted alert
    with client.websocket_connect(f"/ws/alerts?token={viewer_token}") as ws:
        client.portal.call(
            ws_hub.broadcast,
            {"type": "intrusion.alert", "event": {"id": "evt-ws-1", "severity": "high"}},
        )
        msg = ws.receive_json()
        assert msg["type"] == "intrusion.alert"
        assert msg["event"]["id"] == "evt-ws-1"


@pytest.mark.asyncio
async def test_notifier_respects_settings_retries_and_mocks_telegram_and_smtp(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "TELEGRAM_BOT_TOKEN", "12345:fake-bot-token")
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.test.local")
    monkeypatch.setattr(settings, "SMTP_PORT", 587)
    monkeypatch.setattr(settings, "SMTP_USER", "alerts@sentrix.ai")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "secret")

    # Configure notification rules:
    # 1. Enabled Telegram for medium+
    # 2. Enabled Email for high only
    # 3. Disabled Telegram channel (must be skipped)
    db_session.add_all(
        [
            NotificationSetting(
                channel=NotificationChannel.TELEGRAM,
                target="-10012345",
                is_enabled=True,
                min_severity=Severity.MEDIUM,
            ),
            NotificationSetting(
                channel=NotificationChannel.EMAIL,
                target="soc@sentrix.ai",
                is_enabled=True,
                min_severity=Severity.HIGH,
            ),
            NotificationSetting(
                channel=NotificationChannel.TELEGRAM,
                target="-10099999",
                is_enabled=False,
                min_severity=Severity.LOW,
            ),
        ]
    )
    db_session.commit()

    telegram_calls: list[dict] = []
    smtp_calls: list[dict] = []
    attempts = {"tg": 0}

    def mock_transport_handler(request: httpx.Request) -> httpx.Response:
        attempts["tg"] += 1
        telegram_calls.append({"url": str(request.url), "attempt": attempts["tg"]})
        if attempts["tg"] == 1:
            return httpx.Response(502, json={"ok": False})
        return httpx.Response(200, json={"ok": True})

    real_async_client = httpx.AsyncClient

    def patched_async_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(mock_transport_handler)
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr("app.services.notifier.httpx.AsyncClient", patched_async_client)

    async def mock_smtp_send(message, **kwargs):
        smtp_calls.append({"to": message["To"], "attachments": len(list(message.iter_attachments())), **kwargs})

    notifier = NotifierService(max_retries=3, base_delay=0.0, smtp_sender=mock_smtp_send)

    # Low-severity event matches none of the enabled channels
    low_alert = AlertPayload(
        event_id="evt-low",
        camera_id="cam-1",
        camera_name="Lobby",
        zone_id="z-1",
        zone_name="Door",
        track_id=1,
        confidence=0.8,
        severity=Severity.LOW,
        detected_at="2026-12-18T12:00:00Z",
        annotated_jpeg=b"\xff\xd8\xff\xd9",
    )
    low_res = await notifier.notify_for_event(db_session, low_alert)
    assert low_res == []
    assert len(telegram_calls) == 0
    assert len(smtp_calls) == 0

    # High-severity event triggers Telegram (succeeds on retry #2) and Email (with attachment)
    high_alert = AlertPayload(
        event_id="evt-high",
        camera_id="cam-1",
        camera_name="Lobby",
        zone_id="z-1",
        zone_name="Vault",
        track_id=2,
        confidence=0.95,
        severity=Severity.HIGH,
        detected_at="2026-12-18T12:05:00Z",
        annotated_jpeg=b"\xff\xd8\xff\xd9",
    )
    high_res = await notifier.notify_for_event(db_session, high_alert)
    assert len(high_res) == 2
    assert all(r["success"] is True for r in high_res)
    assert len(telegram_calls) == 2  # 1 failed + 1 retry succeeded
    assert len(smtp_calls) == 1
    assert smtp_calls[0]["to"] == "soc@sentrix.ai"
    assert smtp_calls[0]["attachments"] == 1

    sent_logs = list(db_session.scalars(select(ActivityLog).where(ActivityLog.type == "notification.sent")))
    assert len(sent_logs) == 2

    # Failing SMTP never raises out of notify_for_event and logs notification.failed
    async def failing_smtp(_message, **_kwargs):
        raise OSError("SMTP down")

    fail_notifier = NotifierService(max_retries=2, base_delay=0.0, smtp_sender=failing_smtp)
    fail_res = await fail_notifier.notify_for_event(db_session, high_alert)
    assert any(r["channel"] == "email" and r["success"] is False for r in fail_res)
    failed_logs = list(db_session.scalars(select(ActivityLog).where(ActivityLog.type == "notification.failed")))
    assert len(failed_logs) == 1


def test_camera_manager_runs_worker_and_persists_events(
    db_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "DEFAULT_COOLDOWN_SECONDS", 60)

    video_path = tmp_path / "mgr_demo.avi"
    writer = cv2.VideoWriter(str(video_path), cv2.VideoWriter_fourcc(*"MJPG"), 2.0, (320, 240))
    assert writer.isOpened()
    for _ in range(8):
        writer.write(np.zeros((240, 320, 3), dtype=np.uint8))
    writer.release()

    with db_factory() as db:
        cam_enabled = Camera(
            name="Enabled Cam",
            rtsp_url=encrypt_rtsp_url(str(video_path)),
            is_enabled=True,
            inference_fps=2,
        )
        cam_disabled = Camera(
            name="Disabled Cam",
            rtsp_url=encrypt_rtsp_url(str(video_path)),
            is_enabled=False,
        )
        db.add_all([cam_enabled, cam_disabled])
        db.flush()
        db.add(
            Zone(
                camera_id=cam_enabled.id,
                name="Restricted Box",
                polygon=[[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]],
                severity=Severity.HIGH,
                dwell_seconds=1,
                is_enabled=True,
            )
        )
        db.commit()
        enabled_id = cam_enabled.id

    class StubTracker:
        def track(self, _frame):
            return [TrackedPerson(track_id=55, bbox=(100.0, 60.0, 160.0, 180.0), confidence=0.93)]

    fake_storage = StorageService(client=FakeMinioClient(), bucket="sentrix")
    manager = CameraManager(
        session_factory=db_factory,
        tracker_factory=lambda _conf: StubTracker(),
        storage=fake_storage,
    )
    manager.start_all()
    assert enabled_id in manager.active_camera_ids
    assert len(manager.active_camera_ids) == 1

    # Wait briefly for the 8-frame synthetic video to finish processing
    deadline = time.monotonic() + 5.0
    events = []
    while time.monotonic() < deadline:
        with db_factory() as db:
            events = list(db.scalars(select(Event)))
            if events:
                break
        time.sleep(0.1)

    manager.stop_all()
    assert len(events) == 1
    assert events[0].track_id == 55
    assert events[0].snapshot_key is not None
