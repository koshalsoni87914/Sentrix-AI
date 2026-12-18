from pathlib import Path
import time

from fastapi.testclient import TestClient
import pytest

from app.api import cameras as cameras_api
from app.api import events as events_api
from app.api import zones as zones_api
from app.core import database as db_mod
from app.core.config import settings
from app.core.local_demo import MotionPersonTracker, configure_local_demo
from app.main import app
from app.services import alerts as alerts_mod
from app.services import storage as storage_mod
from app.workers import camera_manager as cm_mod


def test_local_demo_runs_sample_video_saves_snapshots_and_serves_api(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Snapshot module globals so other tests remain isolated
    monkeypatch.setattr(db_mod, "SessionLocal", db_mod.SessionLocal)
    monkeypatch.setattr(alerts_mod, "SessionLocal", alerts_mod.SessionLocal)
    monkeypatch.setattr(storage_mod, "storage_service", storage_mod.storage_service)
    monkeypatch.setattr(events_api, "storage_service", events_api.storage_service)
    monkeypatch.setattr(cm_mod, "camera_manager", cm_mod.camera_manager)
    monkeypatch.setattr(cameras_api, "camera_manager", cameras_api.camera_manager)
    monkeypatch.setattr(zones_api, "camera_manager", zones_api.camera_manager)
    monkeypatch.setattr(settings, "ENABLE_STREAM_WORKERS", settings.ENABLE_STREAM_WORKERS)
    monkeypatch.setattr(settings, "DEFAULT_COOLDOWN_SECONDS", settings.DEFAULT_COOLDOWN_SECONDS)

    demo_db = tmp_path / "demo.db"
    demo_storage = tmp_path / "demo_storage"
    session_factory, _store, demo_manager = configure_local_demo(
        db_path=demo_db,
        storage_dir=demo_storage,
        cooldown_seconds=60,
    )

    try:
        with TestClient(app) as client:
            assert client.get("/health").status_code == 200

            login_resp = client.post(
                "/api/v1/auth/login",
                json={"email": "admin@sentrix.ai", "password": "ChangeMe123!"},
            )
            assert login_resp.status_code == 200
            headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

            # Wait for looping MotionPersonTracker to emit an intrusion event from demo.avi
            deadline = time.monotonic() + 10.0
            events = []
            while time.monotonic() < deadline:
                ev_resp = client.get("/api/v1/events", headers=headers)
                assert ev_resp.status_code == 200
                events = ev_resp.json()["items"]
                if events:
                    break
                time.sleep(0.2)

            assert len(events) >= 1
            snap_url = events[0]["annotated_url"]
            assert snap_url.startswith("/api/v1/demo-snapshots/")
            snap_resp = client.get(snap_url)
            assert snap_resp.status_code == 200
            assert snap_resp.content[:2] == b"\xff\xd8"
            assert session_factory is not None
            assert MotionPersonTracker is not None
    finally:
        demo_manager.stop_all()
        app.dependency_overrides.clear()
