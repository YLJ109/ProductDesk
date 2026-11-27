from fastapi import APIRouter

from app.api.auth import challenge, login, password, session

router = APIRouter(prefix="/auth", tags=["认证"])
for module in (challenge, login, password, session):
    router.include_router(module.router)
