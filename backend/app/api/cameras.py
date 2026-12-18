from datetime import datetime, timezone
from uuid import UUID

import cv2
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_role
from app.core.crypto import decrypt_rtsp_url, encrypt_rtsp_url
from app.core.database import get_db
from app.models.camera import Camera
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.camera import (
    CameraConnectionTestResponse,
    CameraCreate,
    CameraHealthResponse,
    CameraRead,
    CameraUpdate,
)
from app.services.activity import log_activity
from app.workers.camera_manager import camera_manager
from app.ws.hub import camera_stream_hub

router = APIRouter(prefix="/cameras", tags=["cameras"])


def _to_camera_read(camera: Camera) -> CameraRead:
    """Serialize a Camera ORM model while decrypting its stored stream URL."""
    health = camera_manager.get_camera_health(camera.id)
    return CameraRead(
        id=camera.id,
        name=camera.name,
        rtsp_url=decrypt_rtsp_url(camera.rtsp_url),
        location=camera.location,
        is_enabled=camera.is_enabled,
        status=camera.status,
        last_seen_at=camera.last_seen_at,
        fps=health.fps,
        last_frame_at=health.last_frame_at,
        inference_fps=camera.inference_fps,
        confidence_threshold=camera.confidence_threshold,
    )


def _get_camera_or_404(db: Session, camera_id: UUID) -> Camera:
    camera = db.get(Camera, camera_id)
    if camera is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Camera not found")
    return camera


def _capture_single_frame(stream_url: str):
    """Open a video stream/file with OpenCV and read a single frame."""
    cap = cv2.VideoCapture(stream_url)
    try:
        if not cap.isOpened():
            return False, None
        ok, frame = cap.read()
        if not ok or frame is None:
            return False, None
        return True, frame
    finally:
        cap.release()


@router.get("", response_model=list[CameraRead])
def list_cameras(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[CameraRead]:
    """List all configured cameras (all authenticated roles)."""
    cameras = db.scalars(select(Camera).order_by(Camera.name.asc()))
    return [_to_camera_read(cam) for cam in cameras]


@router.get("/{camera_id}", response_model=CameraRead)
def get_camera(
    camera_id: UUID,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> CameraRead:
    """Retrieve a single camera by ID (all authenticated roles)."""
    return _to_camera_read(_get_camera_or_404(db, camera_id))


@router.post("", response_model=CameraRead, status_code=status.HTTP_201_CREATED)
def create_camera(
    payload: CameraCreate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role(UserRole.ADMIN)),
) -> CameraRead:
    """Create a camera with its stream URL encrypted at rest (Admin only)."""
    existing = db.scalar(select(Camera).where(Camera.name == payload.name))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A camera with this name already exists",
        )

    camera = Camera(
        name=payload.name,
        rtsp_url=encrypt_rtsp_url(payload.rtsp_url),
        location=payload.location,
        is_enabled=payload.is_enabled,
        status="offline",
        inference_fps=payload.inference_fps,
        confidence_threshold=payload.confidence_threshold,
    )
    db.add(camera)
    db.flush()

    log_activity(
        db,
        action_type="camera.created",
        message=f"Admin {current_admin.email} created camera '{camera.name}'",
        actor_id=current_admin.id,
        meta={"camera_id": str(camera.id), "name": camera.name, "location": camera.location},
    )
    db.commit()
    db.refresh(camera)
    camera_manager.sync_camera(camera.id)
    return _to_camera_read(camera)


@router.patch("/{camera_id}", response_model=CameraRead)
def update_camera(
    camera_id: UUID,
    payload: CameraUpdate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role(UserRole.ADMIN)),
) -> CameraRead:
    """Update camera settings (Admin only)."""
    camera = _get_camera_or_404(db, camera_id)
    changes: dict[str, object] = {}

    if payload.name is not None and payload.name != camera.name:
        conflict = db.scalar(select(Camera).where(Camera.name == payload.name))
        if conflict is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A camera with this name already exists",
            )
        camera.name = payload.name
        changes["name"] = payload.name

    if payload.rtsp_url is not None:
        camera.rtsp_url = encrypt_rtsp_url(payload.rtsp_url)
        changes["rtsp_url_updated"] = True

    for field in ("location", "is_enabled", "status", "inference_fps", "confidence_threshold"):
        value = getattr(payload, field)
        if value is not None and value != getattr(camera, field):
            setattr(camera, field, value)
            changes[field] = value

    log_activity(
        db,
        action_type="camera.updated",
        message=f"Admin {current_admin.email} updated camera '{camera.name}'",
        actor_id=current_admin.id,
        meta={"camera_id": str(camera.id), "changes": changes},
    )
    db.commit()
    db.refresh(camera)
    camera_manager.sync_camera(camera.id)
    return _to_camera_read(camera)


@router.delete("/{camera_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_camera(
    camera_id: UUID,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role(UserRole.ADMIN)),
) -> Response:
    """Delete a camera and its zones/events (Admin only)."""
    camera = _get_camera_or_404(db, camera_id)
    cam_name = camera.name
    cam_id = str(camera.id)
    camera_manager.stop_camera(camera.id)
    db.delete(camera)

    log_activity(
        db,
        action_type="camera.deleted",
        message=f"Admin {current_admin.email} deleted camera '{cam_name}'",
        actor_id=current_admin.id,
        meta={"camera_id": cam_id, "name": cam_name},
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{camera_id}/test-connection", response_model=CameraConnectionTestResponse)
def test_camera_connection(
    camera_id: UUID,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role(UserRole.ADMIN)),
) -> CameraConnectionTestResponse:
    """Attempt to open the camera stream with OpenCV and report resolution."""
    camera = _get_camera_or_404(db, camera_id)
    stream_url = decrypt_rtsp_url(camera.rtsp_url)
    ok, frame = _capture_single_frame(stream_url)

    if ok and frame is not None:
        height, width = int(frame.shape[0]), int(frame.shape[1])
        camera.status = "online"
        camera.last_seen_at = datetime.now(timezone.utc)
        result = CameraConnectionTestResponse(
            success=True,
            width=width,
            height=height,
            detail="Stream connection succeeded",
        )
    else:
        camera.status = "offline"
        result = CameraConnectionTestResponse(
            success=False,
            detail="Unable to open stream or read frame",
        )

    log_activity(
        db,
        action_type="camera.test_connection",
        message=f"Connection test for camera '{camera.name}': {'success' if result.success else 'failed'}",
        actor_id=current_admin.id,
        meta={"camera_id": str(camera.id), "success": result.success, "width": result.width, "height": result.height},
    )
    db.commit()
    return result


@router.get("/{camera_id}/health", response_model=CameraHealthResponse)
def get_camera_health(
    camera_id: UUID,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> CameraHealthResponse:
    """Return live camera health status, measured FPS, last frame timestamp, and WS subscribers."""
    camera = _get_camera_or_404(db, camera_id)
    health = camera_manager.get_camera_health(camera.id)
    return CameraHealthResponse(
        camera_id=camera.id,
        status=camera.status,
        is_enabled=camera.is_enabled,
        fps=health.fps,
        last_frame_at=health.last_frame_at,
        last_seen_at=camera.last_seen_at,
        subscribers=camera_stream_hub.subscriber_count(camera.id),
    )


@router.get("/{camera_id}/snapshot")
def get_camera_snapshot(
    camera_id: UUID,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> Response:
    """Capture and return a single JPEG frame from the camera stream."""
    camera = _get_camera_or_404(db, camera_id)
    stream_url = decrypt_rtsp_url(camera.rtsp_url)
    ok, frame = _capture_single_frame(stream_url)

    if not ok or frame is None:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to capture snapshot from camera stream",
        )

    encoded_ok, buffer = cv2.imencode(".jpg", frame)
    if not encoded_ok:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to encode snapshot as JPEG",
        )

    return Response(content=buffer.tobytes(), media_type="image/jpeg")
