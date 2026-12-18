from collections.abc import Generator
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.crypto import decrypt_rtsp_url
from app.core.database import Base, get_db
from app.core.rate_limit import login_rate_limiter
from app.core.security import hash_password
from app.main import app
from app.models import ActivityLog, Camera, User, UserRole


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
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _make_sample_video(path: Path, width: int = 160, height: int = 120) -> str:
    fourcc = cv2.VideoWriter_fourcc(*"MJPG")
    writer = cv2.VideoWriter(str(path), fourcc, 5.0, (width, height))
    assert writer.isOpened(), "OpenCV VideoWriter failed to open"
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    frame[:, :] = (40, 120, 200)
    writer.write(frame)
    writer.release()
    return str(path)


def test_camera_crud_encryption_snapshot_and_permissions(
    client: TestClient, db_session: Session, tmp_path: Path
) -> None:
    admin_token = _create_user_and_token(client, db_session, "admin@sentrix.ai", UserRole.ADMIN)
    viewer_token = _create_user_and_token(client, db_session, "viewer@sentrix.ai", UserRole.VIEWER)
    op_token = _create_user_and_token(client, db_session, "op@sentrix.ai", UserRole.SECURITY_OPERATOR)

    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    viewer_headers = {"Authorization": f"Bearer {viewer_token}"}
    op_headers = {"Authorization": f"Bearer {op_token}"}

    video_path = _make_sample_video(tmp_path / "sample.avi", width=160, height=120)

    # Viewer and Operator cannot create cameras
    for headers in (viewer_headers, op_headers):
        resp = client.post(
            "/api/v1/cameras",
            headers=headers,
            json={"name": "Gate Cam", "rtsp_url": video_path},
        )
        assert resp.status_code == 403

    # Admin creates camera
    create_resp = client.post(
        "/api/v1/cameras",
        headers=admin_headers,
        json={
            "name": "Gate Cam",
            "rtsp_url": video_path,
            "location": "North Gate",
            "inference_fps": 6,
            "confidence_threshold": 0.6,
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    cam_data = create_resp.json()
    cam_id = cam_data["id"]
    assert cam_data["rtsp_url"] == video_path

    # Stored rtsp_url must be encrypted at rest in DB
    db_cam = db_session.scalar(select(Camera))
    assert db_cam is not None
    assert db_cam.rtsp_url != video_path
    assert decrypt_rtsp_url(db_cam.rtsp_url) == video_path

    # All authenticated roles can read cameras
    for headers in (viewer_headers, op_headers, admin_headers):
        assert client.get("/api/v1/cameras", headers=headers).status_code == 200
        assert client.get(f"/api/v1/cameras/{cam_id}", headers=headers).status_code == 200

    # Test connection (Admin only)
    assert client.post(f"/api/v1/cameras/{cam_id}/test-connection", headers=viewer_headers).status_code == 403
    conn_resp = client.post(f"/api/v1/cameras/{cam_id}/test-connection", headers=admin_headers)
    assert conn_resp.status_code == 200
    assert conn_resp.json()["success"] is True
    assert conn_resp.json()["width"] == 160
    assert conn_resp.json()["height"] == 120

    # Snapshot returns JPEG bytes for any authenticated role
    snap_resp = client.get(f"/api/v1/cameras/{cam_id}/snapshot", headers=viewer_headers)
    assert snap_resp.status_code == 200
    assert snap_resp.headers["content-type"] == "image/jpeg"
    assert snap_resp.content[:2] == b"\xff\xd8"

    # Update & delete camera
    assert client.patch(f"/api/v1/cameras/{cam_id}", headers=viewer_headers, json={"location": "X"}).status_code == 403
    upd_resp = client.patch(
        f"/api/v1/cameras/{cam_id}",
        headers=admin_headers,
        json={"location": "South Gate", "is_enabled": False},
    )
    assert upd_resp.status_code == 200
    assert upd_resp.json()["location"] == "South Gate"

    assert client.delete(f"/api/v1/cameras/{cam_id}", headers=viewer_headers).status_code == 403
    assert client.delete(f"/api/v1/cameras/{cam_id}", headers=admin_headers).status_code == 204

    log_types = [row.type for row in db_session.scalars(select(ActivityLog))]
    assert {"camera.created", "camera.test_connection", "camera.updated", "camera.deleted"}.issubset(set(log_types))


def test_zone_crud_polygon_validation_and_permissions(
    client: TestClient, db_session: Session
) -> None:
    admin_token = _create_user_and_token(client, db_session, "admin@sentrix.ai", UserRole.ADMIN)
    viewer_token = _create_user_and_token(client, db_session, "viewer@sentrix.ai", UserRole.VIEWER)
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    viewer_headers = {"Authorization": f"Bearer {viewer_token}"}

    cam_resp = client.post(
        "/api/v1/cameras",
        headers=admin_headers,
        json={"name": "Lobby Cam", "rtsp_url": "rtsp://example.local/stream1"},
    )
    assert cam_resp.status_code == 201
    cam_id = cam_resp.json()["id"]

    # Invalid polygons rejected (422)
    invalid_polygons = [
        [[0.1, 0.1], [0.5, 0.5]],  # fewer than 3 points
        [[0.1, 0.1], [1.2, 0.2], [0.5, 0.5]],  # coordinate > 1.0
        [[-0.1, 0.1], [0.5, 0.2], [0.5, 0.5]],  # coordinate < 0.0
        [[0.1, 0.1, 0.2], [0.5, 0.2], [0.5, 0.5]],  # point not [x, y]
    ]
    for poly in invalid_polygons:
        bad_resp = client.post(
            "/api/v1/zones",
            headers=admin_headers,
            json={"camera_id": cam_id, "name": "Bad Zone", "polygon": poly},
        )
        assert bad_resp.status_code == 422

    # Viewer cannot create zone
    valid_poly = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]
    assert (
        client.post(
            "/api/v1/zones",
            headers=viewer_headers,
            json={"camera_id": cam_id, "name": "Vault", "polygon": valid_poly},
        ).status_code
        == 403
    )

    # Admin creates valid zone
    create_resp = client.post(
        "/api/v1/zones",
        headers=admin_headers,
        json={
            "camera_id": cam_id,
            "name": "Vault",
            "polygon": valid_poly,
            "severity": "high",
            "schedule": {"start": "22:00", "end": "06:00"},
            "dwell_seconds": 3,
            "is_enabled": True,
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    zone_id = create_resp.json()["id"]

    # Viewer can list & filter by camera_id
    list_resp = client.get(f"/api/v1/zones?camera_id={cam_id}", headers=viewer_headers)
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1
    assert list_resp.json()[0]["name"] == "Vault"

    # Invalid polygon on PATCH also rejected
    assert (
        client.patch(
            f"/api/v1/zones/{zone_id}",
            headers=admin_headers,
            json={"polygon": [[0.1, 0.1], [0.2, 0.2]]},
        ).status_code
        == 422
    )

    # Viewer cannot update or delete zone
    assert client.patch(f"/api/v1/zones/{zone_id}", headers=viewer_headers, json={"name": "Hack"}).status_code == 403
    assert client.delete(f"/api/v1/zones/{zone_id}", headers=viewer_headers).status_code == 403

    # Admin updates & deletes zone
    upd_resp = client.patch(
        f"/api/v1/zones/{zone_id}",
        headers=admin_headers,
        json={"severity": "low", "dwell_seconds": 5},
    )
    assert upd_resp.status_code == 200
    assert upd_resp.json()["severity"] == "low"
    assert upd_resp.json()["dwell_seconds"] == 5

    assert client.delete(f"/api/v1/zones/{zone_id}", headers=admin_headers).status_code == 204

    log_types = {row.type for row in db_session.scalars(select(ActivityLog))}
    assert {"zone.created", "zone.updated", "zone.deleted"}.issubset(log_types)


def test_docs_and_openapi_expose_camera_and_zone_routes(client: TestClient) -> None:
    docs_resp = client.get("/docs")
    assert docs_resp.status_code == 200
    schema = client.get("/openapi.json").json()
    paths = schema["paths"]
    assert "/api/v1/cameras" in paths
    assert "/api/v1/cameras/{camera_id}/test-connection" in paths
    assert "/api/v1/cameras/{camera_id}/snapshot" in paths
    assert "/api/v1/zones" in paths
