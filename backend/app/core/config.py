from pathlib import Path
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Application settings loaded from environment variables and root .env file."""

    # PostgreSQL
    POSTGRES_USER: str = "sentrix"
    POSTGRES_PASSWORD: str = "sentrix_password"
    POSTGRES_DB: str = "sentrix_db"
    DATABASE_URL: str = "postgresql://sentrix:sentrix_password@localhost:5432/sentrix_db"

    # JWT Authentication & Encryption
    JWT_SECRET: str = "change-this-to-a-secure-random-secret"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    FERNET_KEY: str = ""

    # MinIO Object Storage
    MINIO_ENDPOINT: str = "localhost:9000"
    MINIO_ACCESS_KEY: str = "minioadmin"
    MINIO_SECRET_KEY: str = "minioadmin"
    MINIO_BUCKET: str = "intruder-snapshots"

    # Telegram Notifications
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_CHAT_ID: str = ""

    # Email (SMTP) Notifications
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    ALERT_EMAIL_TO: str = ""

    # Detection, Live Stream & Retention Defaults
    DEFAULT_CONFIDENCE: float = 0.5
    DEFAULT_COOLDOWN_SECONDS: int = 60
    RETENTION_DAYS: int = 30
    LIVE_STREAM_FPS: float = 8.0
    LIVE_JPEG_QUALITY: int = 75
    ENABLE_STREAM_WORKERS: bool = True
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost,http://127.0.0.1:5173"

    # Seed Defaults
    ADMIN_EMAIL: str = "admin@sentrix.ai"
    ADMIN_PASSWORD: str = "ChangeMe123!"
    SAMPLE_CAMERA_NAME: str = "Sample Entrance Cam"
    SAMPLE_CAMERA_LOCATION: str = "Main Entrance"
    SAMPLE_VIDEO_PATH: str = "./sample_videos/demo.avi"

    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()


settings = get_settings()
