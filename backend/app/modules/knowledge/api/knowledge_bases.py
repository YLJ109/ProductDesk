from uuid import UUID  # 工作空间编号的类型

from fastapi import APIRouter, HTTPException, Response, status

from app.common.web.dependencies import CurrentUserDep, SessionDep
from app.modules.knowledge.schemas.knowledge_base import (
    KnowledgeBaseCreate,
    KnowledgeBaseRead,
    KnowledgeBaseSearchHit,
    KnowledgeBaseSearchRequest,
    SourceContext,
)
from app.modules.knowledge.services import knowledge_base as knowledge_base_service
from app.modules.knowledge.services import retrieval as retrieval_service
from app.modules.knowledge.services.management import manage_resource
from app.modules.workspaces.schemas.workspace import WorkspaceCreate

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
    workspace_id: UUID, data: KnowledgeBaseCreate, session: SessionDep, current_user: CurrentUserDep
) -> KnowledgeBaseRead:
    return knowledge_base_service.create_knowledge_base(
        session, data, workspace_id=workspace_id, user_id=current_user.id
    )


@router.get("", response_model=list[KnowledgeBaseRead], summary="查询知识库列表")
def list_knowledge_bases(
    workspace_id: UUID, session: SessionDep, current_user: CurrentUserDep
) -> list[KnowledgeBaseRead]:
    return knowledge_base_service.list_knowledge_bases(session, workspace_id=workspace_id, user_id=current_user.id)


@router.post("/{knowledge_base_id}/search", response_model=list[KnowledgeBaseSearchHit], summary="检索知识库")
def search_knowledge_base(
    workspace_id: UUID,
    knowledge_base_id: UUID,
    data: KnowledgeBaseSearchRequest,
    session: SessionDep,
    current_user: CurrentUserDep,
) -> list[KnowledgeBaseSearchHit]:
    parents = retrieval_service.search_parent_chunks(
        session,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        user_id=current_user.id,
        query=data.query,
        top_k=data.top_k,
        **({"product_id": data.product_id} if data.product_id else {}),
    )
    return [KnowledgeBaseSearchHit.model_validate(parent) for parent in parents]


@router.post("/{knowledge_base_id}/ask", status_code=410, deprecated=True, summary="已停用：请使用会话问答")
@router.post("/{knowledge_base_id}/ask/stream", status_code=410, deprecated=True, summary="已停用：请使用会话流式问答")
async def retired_knowledge_answer(workspace_id: UUID, knowledge_base_id: UUID, current_user: CurrentUserDep):
    """旧入口不再调用检索或模型；保留认证/CSRF和明确的迁移响应。"""
    raise HTTPException(
        status_code=410,
        detail="此问答接口已停用，请创建知识库会话并使用会话消息接口。",
        headers={"Cache-Control": "no-store"},
    )


@router.patch("/{knowledge_base_id}", response_model=KnowledgeBaseRead, summary="重命名知识库")
def rename_knowledge_base(
    workspace_id: UUID,
    knowledge_base_id: UUID,
    data: WorkspaceCreate,
    session: SessionDep,
    current_user: CurrentUserDep,
):
    """只改名称，不改变文档、版本和向量关联。"""
    return manage_resource(
        session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=current_user.id, name=data.name
    )


@router.delete("/{knowledge_base_id}", status_code=204, summary="逻辑删除知识库")
def delete_knowledge_base(
    workspace_id: UUID, knowledge_base_id: UUID, session: SessionDep, current_user: CurrentUserDep
):
    """下属文档、对话和待审批执行同时失效。"""
    manage_resource(
        session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=current_user.id, delete=True
    )
    return Response(status_code=204)


@router.get("/{knowledge_base_id}/sources/{parent_id}", response_model=SourceContext, summary="定位引用正文和相邻章节")
def read_source_context(
    workspace_id: UUID,
    knowledge_base_id: UUID,
    parent_id: UUID,
    version_id: UUID,
    session: SessionDep,
    current_user: CurrentUserDep,
    response: Response,
):
    """失效引用拒绝打开，不降级读取旧正文。"""
    response.headers["Cache-Control"] = "no-store"
    return retrieval_service.read_source_context(
        session,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        user_id=current_user.id,
        parent_id=parent_id,
        version_id=version_id,
    )
