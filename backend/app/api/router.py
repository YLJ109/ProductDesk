from fastapi import APIRouter

from app.api.routes.auth.router import router as auth_router
from app.api.routes.products import router as products_router
from app.api.routes.workspaces import router as workspaces_router
from app.api.routes.invitations import router as invitations_router

api_router = APIRouter(prefix="/api/v1")

api_router.include_router(products_router)

api_router.include_router(auth_router)
api_router.include_router(workspaces_router)

api_router.include_router(invitations_router)