from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.rate_limit import login_rate_limiter
from app.core.security import hash_password
from app.main import app
from app.models import ActivityLog, User, UserRole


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


def _token(client: TestClient, db: Session, email: str, role: UserRole) -> str:
    db.add(User(email=email, password_hash=hash_password("Pass12345!"), role=role, is_active=True))
    db.commit()
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": "Pass12345!"})
    assert resp.status_code == 200
    return resp.json()["access_token"]


def test_admin_notification_and_retention_settings(client: TestClient, db_session: Session) -> None:
    admin_token = _token(client, db_session, "admin@sentrix.ai", UserRole.ADMIN)
    viewer_token = _token(client, db_session, "viewer@sentrix.ai", UserRole.VIEWER)

    assert client.get("/api/v1/settings/notifications", headers={"Authorization": f"Bearer {viewer_token}"}).status_code == 403
    assert client.get("/api/v1/settings/retention", headers={"Authorization": f"Bearer {viewer_token}"}).status_code == 403

    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    put_notif = client.put(
        "/api/v1/settings/notifications",
        headers=admin_headers,
        json={
            "settings": [
                {"channel": "telegram", "target": "-1001122", "is_enabled": True, "min_severity": "medium"},
                {"channel": "email", "target": "sec@sentrix.ai", "is_enabled": True, "min_severity": "high"},
            ]
        },
    )
    assert put_notif.status_code == 200
    assert len(put_notif.json()) == 2

    get_notif = client.get("/api/v1/settings/notifications", headers=admin_headers)
    assert get_notif.status_code == 200
    assert len(get_notif.json()) == 2

    put_ret = client.put("/api/v1/settings/retention", headers=admin_headers, json={"retention_days": 45})
    assert put_ret.status_code == 200
    assert put_ret.json()["retention_days"] == 45

    log_types = {r.type for r in db_session.scalars(select(ActivityLog))}
    assert {"settings.notifications_updated", "settings.retention_updated"}.issubset(log_types)
