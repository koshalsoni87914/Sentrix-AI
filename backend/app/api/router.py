from fastapi import APIRouter

from app.api import auth, cameras, events, logs, settings, users, zones

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(cameras.router)
api_router.include_router(zones.router)
api_router.include_router(events.router)
api_router.include_router(logs.router)
api_router.include_router(settings.router)
