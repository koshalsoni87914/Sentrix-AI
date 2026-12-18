from passlib.context import CryptContext
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.camera import Camera
from app.models.enums import UserRole
from app.models.user import User

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def seed_database(db: Session) -> dict[str, str]:
    """Seed initial admin user and sample local-video camera if missing."""
    summary: dict[str, str] = {}

    admin = db.scalar(select(User).where(User.email == settings.ADMIN_EMAIL))
    if admin is None:
        admin = User(
            email=settings.ADMIN_EMAIL,
            password_hash=pwd_context.hash(settings.ADMIN_PASSWORD),
            role=UserRole.ADMIN,
            is_active=True,
        )
        db.add(admin)
        summary["admin"] = f"created ({settings.ADMIN_EMAIL})"
    else:
        summary["admin"] = f"exists ({settings.ADMIN_EMAIL})"

    camera = db.scalar(select(Camera).where(Camera.name == settings.SAMPLE_CAMERA_NAME))
    if camera is None:
        camera = Camera(
            name=settings.SAMPLE_CAMERA_NAME,
            rtsp_url=settings.SAMPLE_VIDEO_PATH,
            location=settings.SAMPLE_CAMERA_LOCATION,
            is_enabled=True,
            status="offline",
            inference_fps=5,
            confidence_threshold=settings.DEFAULT_CONFIDENCE,
        )
        db.add(camera)
        summary["camera"] = f"created ({settings.SAMPLE_CAMERA_NAME} -> {settings.SAMPLE_VIDEO_PATH})"
    else:
        summary["camera"] = f"exists ({settings.SAMPLE_CAMERA_NAME})"

    db.commit()
    return summary


def main() -> None:
    """CLI entrypoint for seeding initial database records."""
    with SessionLocal() as db:
        result = seed_database(db)
        print("Seed completed:", result)


if __name__ == "__main__":
    main()
