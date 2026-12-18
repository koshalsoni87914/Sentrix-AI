from fastapi import APIRouter

from app.api import auth, cameras, users, zones

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(cameras.router)
api_router.include_router(zones.router)
