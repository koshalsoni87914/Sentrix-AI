import asyncio
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_token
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


ws_hub = AlertWebSocketHub()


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
            # Keep connection open and ignore/ack client heartbeats
            await websocket.receive_text()
    except WebSocketDisconnect:
        await ws_hub.disconnect(websocket)
    except Exception:
        await ws_hub.disconnect(websocket)
