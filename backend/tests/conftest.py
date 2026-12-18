import pytest

from app.core.config import settings


@pytest.fixture(autouse=True)
def disable_auto_stream_workers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent FastAPI lifespan from connecting to Postgres/YOLO during unit tests."""
    monkeypatch.setattr(settings, "ENABLE_STREAM_WORKERS", False)
