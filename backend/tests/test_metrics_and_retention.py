from collections.abc import Generator
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from fastapi.testclient import TestClient
import numpy as np
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
import yaml

from app.core.crypto import encrypt_rtsp_url
from app.core.database import Base, get_db
from app.main import app
from app.models import ActivityLog, Camera, Event, NotificationChannel, NotificationSetting, Severity, Zone
from app.services.alerts import record_intrusion_event
from app.services.notifier import AlertPayload, NotifierService
from app.services.retention import cleanup_expired_events
from app.services.storage import StorageService
from app.workers.zone_engine import IntrusionEvent


class FakeMinioRetentionClient:
    def __init__(self) -> None:
        self.buckets: set[str] = set()
        self.objects: dict[tuple[str, str], bytes] = {}
        self.removed: list[str] = []

    def bucket_exists(self, bucket_name: str) -> bool:
        return bucket_name in self.buckets

    def make_bucket(self, bucket_name: str) -> None:
        self.buckets.add(bucket_name)

    def put_object(self, bucket_name: str, object_name: str, data, length: int, content_type: str = "image/jpeg") -> None:
        self.objects[(bucket_name, object_name)] = data.read(length)

    def presigned_get_object(self, bucket_name: str, object_name: str, expires: timedelta) -> str:
        return f"https://minio.local/{bucket_name}/{object_name}"

    def remove_object(self, bucket_name: str, object_name: str) -> None:
        self.objects.pop((bucket_name, object_name), None)
        self.removed.append(object_name)


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_prometheus_metrics_endpoint_records_events_and_deliveries(
    client: TestClient, db_session: Session
) -> None:
    cam = Camera(name="Metrics Cam", rtsp_url=encrypt_rtsp_url("demo.avi"))
    db_session.add(cam)
    db_session.flush()
    zone = Zone(
        camera_id=cam.id,
        name="Metrics Zone",
        polygon=[[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]],
        severity=Severity.HIGH,
    )
    db_session.add(zone)
    db_session.flush()

    fake_storage = StorageService(client=FakeMinioRetentionClient(), bucket="sentrix")
    frame = np.zeros((32, 32, 3), dtype=np.uint8)
    record_intrusion_event(
        db_session,
        camera_id=cam.id,
        camera_name=cam.name,
        intrusion=IntrusionEvent(
            zone_id=str(zone.id),
            zone_name=zone.name,
            track_id=1,
            confidence=0.9,
            severity="high",
            detected_at=datetime.now(timezone.utc),
            bbox=(5.0, 5.0, 20.0, 25.0),
            dwell_seconds=3.0,
        ),
        raw_frame=frame,
        annotated_frame=frame,
        storage=fake_storage,
        publish_to_bus=False,
    )

    db_session.add(
        NotificationSetting(
            channel=NotificationChannel.EMAIL,
            target="ops@sentrix.ai",
            is_enabled=True,
            min_severity=Severity.LOW,
        )
    )
    db_session.commit()

    async def fail_smtp(_msg, **_kw):
        raise OSError("SMTP unavailable")

    notifier = NotifierService(max_retries=1, base_delay=0.0, smtp_sender=fail_smtp)
    await notifier.notify_for_event(
        db_session,
        AlertPayload(
            event_id="evt-m-1",
            camera_id=str(cam.id),
            camera_name=cam.name,
            zone_id=str(zone.id),
            zone_name=zone.name,
            track_id=1,
            confidence=0.9,
            severity=Severity.HIGH,
            detected_at=datetime.now(timezone.utc).isoformat(),
        ),
    )

    resp = client.get("/metrics")
    assert resp.status_code == 200
    body = resp.text
    assert "sentrix_events_created_total" in body
    assert "sentrix_alert_deliveries_total" in body
    assert "sentrix_camera_fps" in body
    assert "sentrix_camera_stream_status" in body
    assert "sentrix_inference_latency_seconds" in body


def test_retention_cleanup_deletes_old_events_and_minio_objects(db_session: Session) -> None:
    cam = Camera(name="Ret Cam", rtsp_url=encrypt_rtsp_url("demo.avi"))
    db_session.add(cam)
    db_session.flush()

    fake_minio = FakeMinioRetentionClient()
    storage = StorageService(client=fake_minio, bucket="sentrix")
    frame = np.zeros((32, 32, 3), dtype=np.uint8)
    now = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)

    old_ev, _ = record_intrusion_event(
        db_session,
        camera_id=cam.id,
        camera_name=cam.name,
        intrusion=IntrusionEvent(
            zone_id="z1",
            zone_name="Old",
            track_id=1,
            confidence=0.85,
            severity="medium",
            detected_at=now - timedelta(days=45),
            bbox=(1.0, 1.0, 10.0, 20.0),
            dwell_seconds=3.0,
        ),
        raw_frame=frame,
        annotated_frame=frame,
        storage=storage,
        publish_to_bus=False,
    )
    fresh_ev, _ = record_intrusion_event(
        db_session,
        camera_id=cam.id,
        camera_name=cam.name,
        intrusion=IntrusionEvent(
            zone_id="z1",
            zone_name="Recent",
            track_id=2,
            confidence=0.88,
            severity="high",
            detected_at=now - timedelta(days=2),
            bbox=(1.0, 1.0, 10.0, 20.0),
            dwell_seconds=3.0,
        ),
        raw_frame=frame,
        annotated_frame=frame,
        storage=storage,
        publish_to_bus=False,
    )

    deleted_count = cleanup_expired_events(db_session, storage=storage, retention_days=30, now=now)
    assert deleted_count == 1
    remaining = list(db_session.scalars(select(Event)))
    assert len(remaining) == 1
    assert remaining[0].id == fresh_ev.id
    assert old_ev.snapshot_key in fake_minio.removed
    assert old_ev.annotated_key in fake_minio.removed
    assert ("sentrix", fresh_ev.snapshot_key) in fake_minio.objects

    logs = list(db_session.scalars(select(ActivityLog).where(ActivityLog.type == "retention.cleanup")))
    assert len(logs) == 1


def test_deployment_configs_parse_cleanly() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    dc = yaml.safe_load((repo_root / "docker-compose.yml").read_text(encoding="utf-8"))
    assert {"postgres", "minio", "backend", "frontend", "nginx", "prometheus", "grafana"}.issubset(
        set(dc["services"].keys())
    )
    assert {"postgres_data", "minio_data", "prometheus_data", "grafana_data"}.issubset(
        set(dc["volumes"].keys())
    )

    prom = yaml.safe_load((repo_root / "deploy/prometheus/prometheus.yml").read_text(encoding="utf-8"))
    assert prom["scrape_configs"][0]["metrics_path"] == "/metrics"

    ds = yaml.safe_load(
        (repo_root / "deploy/grafana/provisioning/datasources/prometheus.yml").read_text(encoding="utf-8")
    )
    assert ds["datasources"][0]["type"] == "prometheus"

    dash = json.loads((repo_root / "deploy/grafana/dashboards/sentrix-ai.json").read_text(encoding="utf-8"))
    assert len(dash["panels"]) == 5
