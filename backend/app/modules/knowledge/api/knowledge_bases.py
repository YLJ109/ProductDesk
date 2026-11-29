from typing import Annotated  # 给参数附加依赖信息
from uuid import UUID  # 工作空间编号的类型

from fastapi import APIRouter, Depends, status

from app.common.web.dependencies import SessionDep, require_current_user
from app.modules.auth.schemas.auth import CurrentUserResponse  # 当前登录用户的数据格式
from app.modules.knowledge.schemas.knowledge_base import KnowledgeBaseCreate, KnowledgeBaseRead
from app.modules.knowledge.services import knowledge_base as knowledge_base_service

router = APIRouter(
    prefix="/workspaces/{workspace_id}/knowledge-bases",  # URL 使用连字符 -
    tags=["知识库"],
)


@router.post(
    "",
    response_model=KnowledgeBaseRead,
    status_code=status.HTTP_201_CREATED,
    summary="创建知识库",
    description="创建知识库",
)
def create_knowledge_base(
    workspace_id: UUID,
    data: KnowledgeBaseCreate,
    session: SessionDep,
    current_user: Annotated[CurrentUserResponse, Depends(require_current_user)],
) -> KnowledgeBaseRead:
    return knowledge_base_service.create_knowledge_base(
        session, data, workspace_id=workspace_id, user_id=current_user.id
    )


@router.get("", response_model=list[KnowledgeBaseRead], summary="查询知识库列表")
def list_knowledge_bases(
    workspace_id: UUID, session: SessionDep, current_user: Annotated[CurrentUserResponse, Depends(require_current_user)]
) -> list[KnowledgeBaseRead]:
    return knowledge_base_service.list_knowledge_bases(session, workspace_id=workspace_id, user_id=current_user.id)
