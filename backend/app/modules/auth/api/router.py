from fastapi import APIRouter, Depends

from app.common.web.dependencies import require_auth_rate_limit
from app.modules.auth.api import challenge, login, password, session

router = APIRouter(prefix="/auth", tags=["认证"], dependencies=[Depends(require_auth_rate_limit)])
for module in (challenge, login, password, session):
    router.include_router(module.router)
