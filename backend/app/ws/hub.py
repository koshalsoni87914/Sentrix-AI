import asyncio
from collections import defaultdict
from threading import Lock
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_token
from app.models.camera import Camera
from app.models.enums import UserRole
from app.models.user import User

ws_router = APIRouter()


class AlertWebSocketHub:
    """Manages authenticated WebSocket clients subscribed to live intrusion alerts."""

    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections.add(websocket)

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._connections.discard(websocket)

    async def broadcast(self, message: dict[str, Any]) -> None:
        """Broadcast a JSON alert payload to all connected clients."""
        async with self._lock:
            clients = list(self._connections)

        stale: list[WebSocket] = []
        for ws in clients:
            try:
                await ws.send_json(message)
            except Exception:
                stale.append(ws)

        if stale:
            async with self._lock:
                for ws in stale:
                    self._connections.discard(ws)

    @property
    def active_count(self) -> int:
        return len(self._connections)


class CameraStreamHub:
    """Manages per-camera WebSocket subscribers for live annotated JPEG frames."""

    def __init__(self) -> None:
        self._subscribers: dict[UUID, set[WebSocket]] = defaultdict(set)
        self._lock = Lock()
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Bind the running FastAPI asyncio event loop for threadsafe frame publishing."""
        self._loop = loop

    def has_subscribers(self, camera_id: UUID) -> bool:
        """Thread-safe check used by worker threads before encoding JPEG frames."""
        with self._lock:
            return len(self._subscribers.get(camera_id, ())) > 0

    def subscriber_count(self, camera_id: UUID) -> int:
        with self._lock:
            return len(self._subscribers.get(camera_id, ()))

    async def connect(self, camera_id: UUID, websocket: WebSocket) -> None:
        await websocket.accept()
        with self._lock:
            self._subscribers[camera_id].add(websocket)

    async def disconnect(self, camera_id: UUID, websocket: WebSocket) -> None:
        with self._lock:
            subs = self._subscribers.get(camera_id)
            if subs is not None:
                subs.discard(websocket)
                if not subs:
                    self._subscribers.pop(camera_id, None)

    async def broadcast_frame(self, camera_id: UUID, jpeg_bytes: bytes) -> None:
        """Send an annotated JPEG frame as binary WebSocket message to camera subscribers."""
        with self._lock:
            clients = list(self._subscribers.get(camera_id, ()))

        if not clients:
            return

        stale: list[WebSocket] = []
        for ws in clients:
            try:
                await ws.send_bytes(jpeg_bytes)
            except Exception:
                stale.append(ws)

        if stale:
            with self._lock:
                subs = self._subscribers.get(camera_id)
                if subs is not None:
                    for ws in stale:
                        subs.discard(ws)
                    if not subs:
                        self._subscribers.pop(camera_id, None)

    def publish_frame_threadsafe(self, camera_id: UUID, jpeg_bytes: bytes) -> None:
        """Schedule frame broadcast from a synchronous StreamWorker thread."""
        if not self.has_subscribers(camera_id):
            return
        if self._loop is not None and not self._loop.is_closed():
            asyncio.run_coroutine_threadsafe(
                self.broadcast_frame(camera_id, jpeg_bytes),
                self._loop,
            )


ws_hub = AlertWebSocketHub()
camera_stream_hub = CameraStreamHub()


def _extract_ws_token(websocket: WebSocket) -> str | None:
    token = websocket.query_params.get("token")
    if token:
        return token
    auth_header = websocket.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return None


def authenticate_websocket(websocket: WebSocket, db: Session) -> User | None:
    """Validate JWT access token passed via query param or Authorization header."""
    token = _extract_ws_token(websocket)
    if not token:
        return None
    try:
        payload = decode_token(token, expected_type="access")
        user_id = UUID(str(payload["sub"]))
    except (ValueError, TypeError):
        return None

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        return None
    return user


@ws_router.websocket("/ws/alerts")
async def alerts_websocket(
    websocket: WebSocket,
    db: Session = Depends(get_db),
) -> None:
    """Authenticated WebSocket stream of real-time intrusion alerts."""
    user = authenticate_websocket(websocket, db)
    if user is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await ws_hub.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        await ws_hub.disconnect(websocket)
    except Exception:
        await ws_hub.disconnect(websocket)


@ws_router.websocket("/ws/camera/{camera_id}")
async def camera_live_websocket(
    camera_id: UUID,
    websocket: WebSocket,
    db: Session = Depends(get_db),
) -> None:
    """Authenticated, role-checked WebSocket streaming annotated JPEG frames for one camera."""
    user = authenticate_websocket(websocket, db)
    if user is None or user.role not in (UserRole.ADMIN, UserRole.SECURITY_OPERATOR):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    camera = db.get(Camera, camera_id)
    if camera is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await camera_stream_hub.connect(camera_id, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        await camera_stream_hub.disconnect(camera_id, websocket)
    except Exception:
        await camera_stream_hub.disconnect(camera_id, websocket)
