import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.router import api_router
from app.core.config import settings
from app.services.alerts import run_alert_dispatcher
from app.services.event_bus import event_bus
from app.workers.camera_manager import camera_manager
from app.ws.hub import camera_stream_hub, ws_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize event bus, alert dispatcher, and camera workers on startup."""
    loop = asyncio.get_running_loop()
    event_bus.bind_loop(loop)
    camera_stream_hub.bind_loop(loop)
    dispatcher_task = asyncio.create_task(run_alert_dispatcher())
    if settings.ENABLE_STREAM_WORKERS:
        camera_manager.start_all()
    try:
        yield
    finally:
        camera_manager.stop_all()
        dispatcher_task.cancel()
        try:
            await dispatcher_task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="Sentrix AI - AI-Based Intruder Detector",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(api_router, prefix="/api/v1")
app.include_router(ws_router)


@app.get("/health")
def health_check() -> dict[str, str]:
    """Return basic service health status."""
    return {"status": "ok"}
