from fastapi import APIRouter

from app.core.config import get_settings
from app.modules.agent.router import router as agent_router
from app.modules.auth.api.router import router as auth_router
from app.modules.conversations.router import router as conversations_router
from app.modules.knowledge.api.documents import router as documents_router
from app.modules.knowledge.api.jobs import router as jobs_router  # 任务接口
from app.modules.knowledge.api.knowledge_bases import router as knowledge_bases_router
from app.modules.platform.router import router as platform_router
from app.modules.products.api.products import router as products_router
from app.modules.tickets.api import router as ticket_management_router
from app.modules.tickets.router import router as tickets_router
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
api_router.include_router(agent_router)
api_router.include_router(conversations_router)
api_router.include_router(tickets_router)

api_router.include_router(ticket_management_router)

api_router.include_router(platform_router)


@api_router.get("/client-config")
def client_config() -> dict[str, int]:
    """只公开前端输入约束，不返回部署地址或密钥。"""
    return {"chat_input_max_chars": get_settings().chat_input_max_chars}
