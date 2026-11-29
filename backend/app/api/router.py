from fastapi import APIRouter

from app.modules.auth.api.router import router as auth_router
from app.modules.knowledge.api.documents import router as documents_router
from app.modules.knowledge.api.jobs import router as jobs_router  # 任务接口
from app.modules.knowledge.api.knowledge_bases import router as knowledge_bases_router
from app.modules.products.api.products import router as products_router
from app.modules.workspaces.api.invitations import router as invitations_router
from app.modules.workspaces.api.workspaces import router as workspaces_router

api_router = APIRouter(prefix="/api/v1")

api_router.include_router(products_router)

api_router.include_router(auth_router)
api_router.include_router(workspaces_router)

api_router.include_router(invitations_router)

api_router.include_router(knowledge_bases_router)  # 将知识库接口加入总路由

api_router.include_router(documents_router)

api_router.include_router(jobs_router)  # 将任务接口加入总路由
