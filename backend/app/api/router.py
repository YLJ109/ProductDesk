from fastapi import APIRouter, Depends

from app.api.auth.router import router as auth_router
from app.api.dependencies import require_current_user
from app.api.products import router as products_router

api_router = APIRouter(prefix="/api/v1")

api_router.include_router(products_router, dependencies=[Depends(require_current_user)])

api_router.include_router(auth_router)
