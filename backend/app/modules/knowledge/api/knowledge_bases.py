from typing import Annotated  # 给参数附加依赖信息
from uuid import UUID  # 工作空间编号的类型

from fastapi import APIRouter, Depends, status

from app.common.web.dependencies import SessionDep, require_current_user
from app.modules.auth.schemas.auth import CurrentUserResponse  # 当前登录用户的数据格式
from app.modules.knowledge.services import document as document_service
from app.modules.knowledge.services import knowledge_base as knowledge_base_service
from app.modules.knowledge.schemas.knowledge_base import (
    KnowledgeBaseCreate,
    KnowledgeBaseRead,
    KnowledgeBaseSearchHit,
    KnowledgeBaseSearchRequest,
    KnowledgeBaseAnswerResponse,
)
import json
import logging
from contextlib import aclosing

from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from app.db.session import SessionLocal
from app.modules.rag.answer import stream_answer
logger = logging.getLogger(__name__)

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


@router.post("/{knowledge_base_id}/search", response_model=list[KnowledgeBaseSearchHit], summary="检索知识库")
def search_knowledge_base(
    workspace_id: UUID,
    knowledge_base_id: UUID,
    data: KnowledgeBaseSearchRequest,
    session: SessionDep,
    current_user: Annotated[CurrentUserResponse, Depends(require_current_user)],
) -> list[KnowledgeBaseSearchHit]:
    parents = document_service.search_parent_chunks(
        session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id,
        user_id=current_user.id, query=data.query, top_k=data.top_k,
    )
    return [KnowledgeBaseSearchHit.model_validate(parent) for parent in parents]


@router.post("/{knowledge_base_id}/ask", response_model=KnowledgeBaseAnswerResponse, summary="知识库问答")
def ask_knowledge_base(
    workspace_id: UUID,
    knowledge_base_id: UUID,
    data: KnowledgeBaseSearchRequest,
    session: SessionDep,
    current_user: Annotated[CurrentUserResponse, Depends(require_current_user)],
) -> KnowledgeBaseAnswerResponse:
    return document_service.answer_knowledge_base(
        session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id,
        user_id=current_user.id, query=data.query, top_k=data.top_k,
    )

def sse_event(event: str, data: object) -> str:
    """将数据编码为一个 SSE 事件。"""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

@router.post("/{knowledge_base_id}/ask/stream",summary="流式知识库问答")
def ask_knowledge_base_stream(
        workspace_id:UUID,
        knowledge_base_id: UUID,
        data:KnowledgeBaseSearchRequest,
        session:SessionDep,
        current_user:Annotated[CurrentUserResponse,Depends(require_current_user)]
)->StreamingResponse:
    sources = document_service.prepare_answer_sources(
        session,workspace_id=workspace_id,knowledge_base_id=knowledge_base_id,
        user_id=current_user.id,query=data.query,top_k=data.top_k
    )

    context = "\n\n".join(f"[{source.number}] {source.title}\n{source.content}" for source in sources)

    def check_current_sources()->None:
        with SessionLocal() as check_session:
            document_service.check_answer_sources(
                check_session,workspace_id=workspace_id,
                knowledge_base_id=knowledge_base_id,
                user_id=current_user.id,sources=sources
            )

    async def events():
        try:
            yield sse_event("sources", [source.model_dump(mode="json") for source in sources])

            async with aclosing(stream_answer(data.query, context)) as chunks:
                async for text in chunks:
                    yield sse_event("delta", {"text": text})

            await run_in_threadpool(check_current_sources)
            yield sse_event("done", {})
        except Exception:
            logger.exception("knowledge stream failed workspace_id=%s", workspace_id)
            yield sse_event("error", {"message": "回答未完成或参考资料已变化，请重新提问。"})

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )