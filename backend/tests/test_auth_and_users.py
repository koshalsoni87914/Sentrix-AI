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


def _create_user(db: Session, email: str, password: str, role: UserRole, is_active: bool = True) -> User:
    user = User(
        email=email,
        password_hash=hash_password(password),
        role=role,
        is_active=is_active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_login_success_and_me_endpoint(client: TestClient, db_session: Session) -> None:
    admin = _create_user(db_session, "admin@sentrix.ai", "SecretPass123!", UserRole.ADMIN)

    tokens = _login(client, "admin@sentrix.ai", "SecretPass123!")
    assert "access_token" in tokens
    assert "refresh_token" in tokens
    assert tokens["token_type"] == "bearer"

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert me.status_code == 200
    assert me.json()["email"] == admin.email
    assert me.json()["role"] == "admin"

    # Refresh token must not be accepted as an access token
    bad_me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tokens['refresh_token']}"})
    assert bad_me.status_code == 401

    logs = list(db_session.scalars(select(ActivityLog).where(ActivityLog.type == "auth.login")))
    assert len(logs) == 1
    assert logs[0].actor_id == admin.id


def test_login_failures_and_rate_limiting(client: TestClient, db_session: Session) -> None:
    _create_user(db_session, "user@sentrix.ai", "CorrectPass1!", UserRole.VIEWER)
    _create_user(db_session, "disabled@sentrix.ai", "CorrectPass1!", UserRole.VIEWER, is_active=False)

    # Inactive user rejected
    resp_inactive = client.post("/api/v1/auth/login", json={"email": "disabled@sentrix.ai", "password": "CorrectPass1!"})
    assert resp_inactive.status_code == 401

    # Wrong password attempts trigger rate limiter after 5 failures
    for _ in range(5):
        resp = client.post("/api/v1/auth/login", json={"email": "user@sentrix.ai", "password": "WrongPassword"})
        assert resp.status_code == 401

    blocked = client.post("/api/v1/auth/login", json={"email": "user@sentrix.ai", "password": "CorrectPass1!"})
    assert blocked.status_code == 429

    failed_logs = list(db_session.scalars(select(ActivityLog).where(ActivityLog.type == "auth.login_failed")))
    assert len(failed_logs) == 6


def test_token_refresh_flow(client: TestClient, db_session: Session) -> None:
    _create_user(db_session, "operator@sentrix.ai", "OpPass123!", UserRole.SECURITY_OPERATOR)
    tokens = _login(client, "operator@sentrix.ai", "OpPass123!")

    # Access token must not work on /refresh
    bad_refresh = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["access_token"]})
    assert bad_refresh.status_code == 401

    # Valid refresh token issues new tokens
    refreshed = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refreshed.status_code == 200
    new_tokens = refreshed.json()
    assert new_tokens["access_token"]

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {new_tokens['access_token']}"})
    assert me.status_code == 200
    assert me.json()["role"] == "security_operator"


def test_viewer_and_operator_rejected_from_admin_routes(client: TestClient, db_session: Session) -> None:
    _create_user(db_session, "viewer@sentrix.ai", "ViewPass123!", UserRole.VIEWER)
    _create_user(db_session, "operator@sentrix.ai", "OpPass123!", UserRole.SECURITY_OPERATOR)

    viewer_token = _login(client, "viewer@sentrix.ai", "ViewPass123!")["access_token"]
    op_token = _login(client, "operator@sentrix.ai", "OpPass123!")["access_token"]

    for token in (viewer_token, op_token):
        headers = {"Authorization": f"Bearer {token}"}
        assert client.get("/api/v1/users", headers=headers).status_code == 403
        assert (
            client.post(
                "/api/v1/users",
                headers=headers,
                json={"email": "new@sentrix.ai", "password": "Password123!", "role": "viewer"},
            ).status_code
            == 403
        )

    assert client.get("/api/v1/users").status_code == 401


def test_admin_user_crud_writes_activity_logs(client: TestClient, db_session: Session) -> None:
    admin = _create_user(db_session, "admin@sentrix.ai", "AdminPass123!", UserRole.ADMIN)
    headers = {"Authorization": f"Bearer {_login(client, 'admin@sentrix.ai', 'AdminPass123!')['access_token']}"}

    # Create user
    create_resp = client.post(
        "/api/v1/users",
        headers=headers,
        json={"email": "newop@sentrix.ai", "password": "Password123!", "role": "viewer", "is_active": True},
    )
    assert create_resp.status_code == 201, create_resp.text
    created_id = create_resp.json()["id"]

    # List users
    list_resp = client.get("/api/v1/users", headers=headers)
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 2

    # Update role & active status
    patch_resp = client.patch(
        f"/api/v1/users/{created_id}",
        headers=headers,
        json={"role": "security_operator", "is_active": False},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["role"] == "security_operator"
    assert patch_resp.json()["is_active"] is False

    # Cannot delete self
    self_del = client.delete(f"/api/v1/users/{admin.id}", headers=headers)
    assert self_del.status_code == 400

    # Delete created user
    del_resp = client.delete(f"/api/v1/users/{created_id}", headers=headers)
    assert del_resp.status_code == 204

    log_types = [
        row.type for row in db_session.scalars(select(ActivityLog).order_by(ActivityLog.created_at.asc()))
    ]
    assert "user.created" in log_types
    assert "user.updated" in log_types
    assert "user.deleted" in log_types
