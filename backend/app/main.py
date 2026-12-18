import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.api.router import api_router
from app.core.config import settings
from app.services.alerts import run_alert_dispatcher
from app.services.event_bus import event_bus
from app.services.retention import run_retention_scheduler
from app.workers.camera_manager import camera_manager
from app.ws.hub import camera_stream_hub, ws_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize event bus, alert dispatcher, retention scheduler, and camera workers."""
    loop = asyncio.get_running_loop()
    event_bus.bind_loop(loop)
    camera_stream_hub.bind_loop(loop)
    dispatcher_task = asyncio.create_task(run_alert_dispatcher())
    retention_task = asyncio.create_task(run_retention_scheduler())
    if settings.ENABLE_STREAM_WORKERS:
        camera_manager.start_all()
    try:
        yield
    finally:
        camera_manager.stop_all()
        for task in (dispatcher_task, retention_task):
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title="Sentrix AI - AI-Based Intruder Detector",
    version="0.1.0",
    lifespan=lifespan,
)

cors_origins = [origin.strip() for origin in settings.CORS_ORIGINS.split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix="/api/v1")
app.include_router(ws_router)


@app.get("/health")
def health_check() -> dict[str, str]:
    """Return basic service health status."""
    return {"status": "ok"}


@app.get("/metrics")
def prometheus_metrics() -> Response:
    """Expose Prometheus metrics without authentication."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
