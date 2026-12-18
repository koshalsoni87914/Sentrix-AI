from fastapi import FastAPI

from app.core.config import settings

app = FastAPI(
    title="Sentrix AI - AI-Based Intruder Detector",
    version="0.1.0",
)


@app.get("/health")
def health_check() -> dict[str, str]:
    """Return basic service health status."""
    return {"status": "ok"}
