import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import ROOT_DIR, settings
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.core.seed import seed_database
from app.models.camera import Camera
from app.models.enums import Severity, UserRole
from app.models.user import User
from app.models.zone import Zone


DEFAULT_DEMO_POLYGON = [
    [0.35, 0.25],
    [0.75, 0.25],
    [0.75, 0.85],
    [0.35, 0.85],
]


def generate_sample_video(output_path: Path, width: int = 640, height: int = 360, fps: int = 5, frames: int = 30) -> Path:
    """Generate a lightweight synthetic sample video with a moving silhouette entering the zone."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(
        str(output_path),
        cv2.VideoWriter_fourcc(*"MJPG"),
        float(fps),
        (width, height),
    )
    if not writer.isOpened():
        raise RuntimeError(f"Failed to open OpenCV VideoWriter for {output_path}")

    try:
        for i in range(frames):
            frame = np.full((height, width, 3), (24, 30, 42), dtype=np.uint8)
            # Subtle floor perspective grid
            cv2.line(frame, (0, 220), (width, 220), (45, 55, 72), 1)
            cv2.putText(
                frame,
                f"SENTRIX SAMPLE CAM  FRAME {i + 1:02d}/{frames}",
                (16, 28),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (148, 163, 184),
                1,
                cv2.LINE_AA,
            )

            # Person-sized figure walking from x=60 into the restricted zone (x=240..440)
            cx = int(60 + min(i, 20) * 14)
            head_center = (cx, 150)
            cv2.circle(frame, head_center, 16, (210, 215, 225), -1)
            cv2.rectangle(frame, (cx - 20, 168), (cx + 20, 255), (56, 189, 248), -1)
            cv2.rectangle(frame, (cx - 16, 255), (cx - 4, 300), (148, 163, 184), -1)
            cv2.rectangle(frame, (cx + 4, 255), (cx + 16, 300), (148, 163, 184), -1)
            writer.write(frame)
    finally:
        writer.release()

    return output_path


def generate_sample_zones_json(output_path: Path) -> Path:
    """Write a sample zones.json file compatible with python -m app.workers.run_demo."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = [
        {
            "id": "demo-restricted-bay",
            "name": "Restricted Loading Bay",
            "polygon": DEFAULT_DEMO_POLYGON,
            "severity": "high",
            "schedule": {"mode": "24/7"},
            "dwell_seconds": 2,
            "is_enabled": True,
        }
    ]
    output_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return output_path


def setup_demo_database(db: Session) -> dict[str, str]:
    """Seed admin, operator/viewer demo users, sample camera, and sample restricted zone."""
    summary = seed_database(db)

    for email, role in (
        ("operator@sentrix.ai", UserRole.SECURITY_OPERATOR),
        ("viewer@sentrix.ai", UserRole.VIEWER),
    ):
        if db.scalar(select(User).where(User.email == email)) is None:
            db.add(
                User(
                    email=email,
                    password_hash=hash_password("DemoPass123!"),
                    role=role,
                    is_active=True,
                )
            )
            summary[role.value] = f"created ({email})"

    cam = db.scalar(select(Camera).where(Camera.name == settings.SAMPLE_CAMERA_NAME))
    if cam is not None:
        existing_zone = db.scalar(select(Zone).where(Zone.camera_id == cam.id))
        if existing_zone is None:
            db.add(
                Zone(
                    camera_id=cam.id,
                    name="Restricted Loading Bay",
                    polygon=DEFAULT_DEMO_POLYGON,
                    severity=Severity.HIGH,
                    schedule={"mode": "24/7"},
                    dwell_seconds=2,
                    is_enabled=True,
                )
            )
            summary["zone"] = "created (Restricted Loading Bay)"

    db.commit()
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate Sentrix AI 5-minute demo assets and optional DB records.")
    parser.add_argument("--files-only", action="store_true", help="Only create sample video and zones.json without DB writes")
    args = parser.parse_args(argv)

    video_path = generate_sample_video(ROOT_DIR / "sample_videos" / "demo.avi")
    zones_path = generate_sample_zones_json(ROOT_DIR / "sample_videos" / "zones.json")
    print(f"Sample video ready: {video_path}")
    print(f"Sample zones JSON ready: {zones_path}")

    if not args.files_only:
        with SessionLocal() as db:
            res = setup_demo_database(db)
            print("Demo DB records:", res)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
